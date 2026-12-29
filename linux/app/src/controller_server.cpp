#include "controller_server.h"
#include <array>
#include <cerrno>
#include <chrono>
#include <cstring>
#include <fcntl.h>
#include <filesystem>
#include <poll.h>
#include <stdexcept>
#include <sys/file.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <system_error>
#include <unistd.h>

namespace {
using Clock = std::chrono::steady_clock;
constexpr size_t maxRequest = 4096;
constexpr int maxClients = 32;
constexpr auto timeout = std::chrono::seconds(1);

int checked(int result, const char *operation) {
  if (result < 0)
    throw std::system_error(errno, std::generic_category(), operation);
  return result;
}

struct Fd {
  int value = -1;
  Fd() = default;
  Fd(const Fd &) = delete;
  ~Fd() { reset(); }
  void reset(int next = -1) {
    if (value >= 0)
      close(value);
    value = next;
  }
};

struct Client {
  Fd socket;
  Clock::time_point deadline;
  std::string input, output;

  bool advance(const ControllerServer::Handler &handle) {
    if (!output.empty()) {
      auto n = send(socket.value, output.data(), output.size(), 0);
      if (n < 0)
        return errno == EAGAIN || errno == EINTR || errno == EWOULDBLOCK;
      output.erase(0, n);
      return n && !output.empty();
    }
    char buf[1024];
    auto n = recv(socket.value, buf, sizeof(buf), 0);
    if (n < 0)
      return errno == EAGAIN || errno == EINTR || errno == EWOULDBLOCK;
    if (!n)
      return false;
    input.append(buf, n);
    auto end = input.find('\n');
    if (end == std::string::npos && input.size() <= maxRequest)
      return true;
    output = end > maxRequest ? R"({"ok":false,"error":"Request too large"})"
                              : handle(input.substr(0, end));
    output += '\n';
    return true;
  }
};
} // namespace

void ControllerServer::run(const std::string &path, const Handler &handle,
                           const volatile std::sig_atomic_t &stopping) {
  sockaddr_un addr{};
  addr.sun_family = AF_UNIX;
  if (path.size() >= sizeof(addr.sun_path))
    throw std::runtime_error("Socket path too long");
  std::memcpy(addr.sun_path, path.c_str(), path.size() + 1);
  auto parent = std::filesystem::path(path).parent_path();
  struct stat meta{};
  checked(lstat(parent.c_str(), &meta), "socket directory");
  if (!S_ISDIR(meta.st_mode) || meta.st_uid != geteuid() ||
      (meta.st_mode & 077))
    throw std::runtime_error("Use a private 0700 socket directory");

  // Hold the lock through unlink at shutdown. Refuse non-sockets and live
  // peers.
  Fd lock, listener;
  lock.reset(checked(
      open((path + ".lock").c_str(), O_CREAT | O_RDWR | O_NOFOLLOW, 0600),
      "lock"));
  checked(flock(lock.value, LOCK_EX | LOCK_NB), "simulator already running");
  if (lstat(path.c_str(), &meta) == 0) {
    if (!S_ISSOCK(meta.st_mode) || meta.st_uid != geteuid())
      throw std::runtime_error("Refusing to replace existing path");
    Fd probe;
    probe.reset(checked(socket(AF_UNIX, SOCK_STREAM, 0), "probe"));
    checked(fcntl(probe.value, F_SETFL, O_NONBLOCK), "nonblocking probe");
    if (connect(probe.value, reinterpret_cast<sockaddr *>(&addr),
                sizeof(addr)) == 0 ||
        errno != ECONNREFUSED)
      throw std::runtime_error("Socket in use");
    checked(unlink(path.c_str()), "stale socket");
  }
  listener.reset(checked(socket(AF_UNIX, SOCK_STREAM, 0), "socket"));
  checked(fcntl(listener.value, F_SETFL, O_NONBLOCK), "nonblocking listener");
  checked(
      bind(listener.value, reinterpret_cast<sockaddr *>(&addr), sizeof(addr)),
      "bind");
  struct Cleanup {
    const std::string &path;
    ~Cleanup() { unlink(path.c_str()); }
  } cleanup{path};
  checked(listen(listener.value, maxClients), "listen");
  std::array<Client, maxClients> clients;
  std::array<pollfd, maxClients + 1> events{};
  while (!stopping) {
    int freeSlot = -1;
    for (int i = 0; i < maxClients; ++i) {
      auto &c = clients[i];
      if (c.socket.value < 0)
        freeSlot = i;
      events[i] = {c.socket.value, short(c.output.empty() ? POLLIN : POLLOUT),
                   0};
    }
    events.back() = {freeSlot < 0 ? -1 : listener.value, POLLIN, 0};
    int rc = poll(events.data(), events.size(), 100);
    if (rc < 0 && errno == EINTR)
      continue;
    checked(rc, "poll");
    for (int i = 0; i < maxClients; ++i) {
      auto &c = clients[i];
      if (c.socket.value >= 0 && (Clock::now() >= c.deadline ||
                                  (events[i].revents && !c.advance(handle))))
        c.socket.reset();
    }
    if (freeSlot >= 0 && events.back().revents & POLLIN) {
      int fd = accept(listener.value, nullptr, nullptr);
      if (fd < 0)
        continue;
      auto &c = clients[freeSlot];
      c.socket.reset(fd);
      checked(fcntl(fd, F_SETFL, O_NONBLOCK), "nonblocking client");
      c.input.clear();
      c.output.clear();
      c.deadline = Clock::now() + timeout;
    }
  }
}
