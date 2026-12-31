#include "controller_server.h"
#include <cerrno>
#include <cstring>
#include <cstdio>
#include <fcntl.h>
#include <filesystem>
#include <iostream>
#include <stdexcept>
#include <sys/file.h>
#include <sys/socket.h>
#include <system_error>
#include <unistd.h>
#include <utility>

namespace {
using Clock = std::chrono::steady_clock;
constexpr size_t maxRequest = 4096;
constexpr auto timeout = std::chrono::seconds(1);

int checked(int result, const char *operation)
{
    if (result < 0)
        throw std::system_error(errno, std::generic_category(), operation);
    return result;
}

bool retryable()
{
    return errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR;
}

bool sameSocket(const std::string &path, const struct stat &original)
{
    struct stat current{};
    return lstat(path.c_str(), &current) == 0 && S_ISSOCK(current.st_mode)
        && current.st_dev == original.st_dev && current.st_ino == original.st_ino;
}
} // namespace

void ControllerServer::Fd::reset(int next) noexcept
{
    if (value >= 0)
        close(value);
    value = next;
}

ControllerServer::ControllerServer(std::string socket_path, Handler handler)
    : socket_path_(std::move(socket_path)), handler_(std::move(handler)) {}

ControllerServer::~ControllerServer() { stop(); }

bool ControllerServer::start()
{
    if (bound_)
        return true;
    try {
        openSocket();
        return true;
    } catch (const std::exception &e) {
        std::cerr << "Controller server startup failed: " << e.what() << '\n';
        closeSocket();
        return false;
    }
}

void ControllerServer::prepareSocketPath(const sockaddr_un &address)
{
    auto parent = std::filesystem::path(socket_path_).parent_path();
    struct stat meta{};
    checked(lstat(parent.c_str(), &meta), "socket directory");
    if (!S_ISDIR(meta.st_mode) || meta.st_uid != geteuid() || (meta.st_mode & 077))
        throw std::runtime_error("Use a private 0700 socket directory");

    // Keep this lock until cleanup so two simulators cannot claim the same path.
    lock_fd_.reset(checked(open((socket_path_ + ".lock").c_str(),
                                O_CREAT | O_RDWR | O_NOFOLLOW, 0600), "lock"));
    checked(flock(lock_fd_.value, LOCK_EX | LOCK_NB), "simulator already running");
    if (lstat(socket_path_.c_str(), &meta) < 0) {
        if (errno == ENOENT)
            return;
        throw std::system_error(errno, std::generic_category(), "socket path");
    }
    if (!S_ISSOCK(meta.st_mode) || meta.st_uid != geteuid())
        throw std::runtime_error("Refusing to replace existing path");

    // A crashed process may leave a socket behind. Only remove a refused endpoint.
    Fd probe;
    probe.reset(checked(socket(AF_UNIX, SOCK_STREAM, 0), "probe"));
    checked(fcntl(probe.value, F_SETFL, O_NONBLOCK), "nonblocking probe");
    if (connect(probe.value, reinterpret_cast<const sockaddr *>(&address),
                sizeof(address)) == 0 || errno != ECONNREFUSED)
        throw std::runtime_error("Socket in use");
    if (!sameSocket(socket_path_, meta))
        throw std::runtime_error("Socket path changed during startup");
    checked(unlink(socket_path_.c_str()), "stale socket");
}

void ControllerServer::openSocket()
{
    sockaddr_un addr{};
    addr.sun_family = AF_UNIX;
    if (socket_path_.size() >= sizeof(addr.sun_path))
        throw std::runtime_error("Socket path too long");
    std::memcpy(addr.sun_path, socket_path_.c_str(), socket_path_.size() + 1);
    prepareSocketPath(addr);

    server_fd_.reset(checked(socket(AF_UNIX, SOCK_STREAM, 0), "socket"));
    checked(fcntl(server_fd_.value, F_SETFL, O_NONBLOCK), "nonblocking listener");
    checked(bind(server_fd_.value, reinterpret_cast<sockaddr *>(&addr), sizeof(addr)), "bind");
    checked(lstat(socket_path_.c_str(), &bound_socket_), "bound socket");
    bound_ = true;
    checked(listen(server_fd_.value, maxClients), "listen");
}

void ControllerServer::run(const volatile std::sig_atomic_t &stopping)
{
    if (!bound_)
        throw std::logic_error("Call start() before run()");
    while (!stopping) {
        if (!waitForEvents() || stopping)
            continue;
        processClients();
        acceptClient();
    }
}

bool ControllerServer::waitForEvents()
{
    // Monitor incomplete requests for reads and pending replies for writes.
    // poll ignores negative descriptors, including a listener with no free slots.
    free_slot_ = -1;
    for (int i = 0; i < maxClients; ++i) {
        const auto &client = clients_[i];
        if (client.socket.value < 0)
            free_slot_ = i;
        short interest = client.output.empty() ? POLLIN : POLLOUT;
        events_[i] = {client.socket.value, interest, 0};
    }
    events_.back() = {free_slot_ < 0 ? -1 : server_fd_.value, POLLIN, 0};

    // Wake periodically even without traffic to check deadlines and shutdown.
    int rc = poll(events_.data(), events_.size(), 100);
    if (rc < 0 && errno == EINTR)
        return false;
    checked(rc, "poll");
    return true;
}

void ControllerServer::processClients()
{
    for (int i = 0; i < maxClients; ++i) {
        auto &client = clients_[i];
        if (client.socket.value < 0)
            continue;
        if (Clock::now() >= client.deadline) {
            client.socket.reset();
            continue;
        }
        if (!events_[i].revents)
            continue;
        bool keep = client.output.empty() ? client.readRequest(handler_)
                                          : client.writeResponse();
        if (!keep)
            client.socket.reset();
    }
}

void ControllerServer::acceptClient()
{
    if (free_slot_ < 0 || !(events_.back().revents & POLLIN))
        return;
    int fd = accept(server_fd_.value, nullptr, nullptr);
    if (fd < 0) {
        if (!retryable() && errno != ECONNABORTED)
            std::perror("accept");
        return;
    }
    auto &client = clients_[free_slot_];
    client.socket.reset(fd);
    if (fcntl(fd, F_SETFL, O_NONBLOCK) < 0) {
        client.socket.reset();
        return;
    }
    client.input.clear();
    client.output.clear();
    client.deadline = Clock::now() + timeout;
}

bool ControllerServer::Client::readRequest(const Handler &handle)
{
    char buf[1024];
    auto n = recv(socket.value, buf, sizeof(buf), 0);
    if (n < 0)
        return retryable();
    if (n == 0)
        return false;

    // One JSON line may span several recv calls.
    input.append(buf, n);
    auto end = input.find('\n');
    if (end == std::string::npos && input.size() <= maxRequest)
        return true;
    output = end > maxRequest ? R"({"ok":false,"error":"Request too large"})"
                              : handle(input.substr(0, end));
    output += '\n';
    return true;
}

bool ControllerServer::Client::writeResponse()
{
    // Keep unsent bytes for the next writable event.
    auto n = send(socket.value, output.data(), output.size(), 0);
    if (n < 0)
        return retryable();
    output.erase(0, n);
    return n > 0 && !output.empty();
}

void ControllerServer::stop() noexcept
{
    for (auto &client : clients_)
        client.socket.reset();
    closeSocket();
}

void ControllerServer::closeSocket() noexcept
{
    // Preserve a file or a different socket placed here after we bound ours.
    if (bound_ && sameSocket(socket_path_, bound_socket_))
        unlink(socket_path_.c_str());
    bound_ = false;
    server_fd_.reset();
    lock_fd_.reset();
}
