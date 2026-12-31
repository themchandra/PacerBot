#pragma once
#include <array>
#include <chrono>
#include <csignal>
#include <functional>
#include <poll.h>
#include <string>
#include <sys/stat.h>
#include <sys/un.h>

// One newline-delimited request per connection. All handlers run serially.
class ControllerServer {
public:
    using Handler = std::function<std::string(const std::string &)>;

    ControllerServer(std::string socket_path, Handler handler);
    ~ControllerServer();

    bool start();
    void run(const volatile std::sig_atomic_t &stopping);
    void stop() noexcept;

private:
    struct Fd {
        int value = -1;
        Fd() = default;
        Fd(const Fd &) = delete;
        Fd &operator=(const Fd &) = delete;
        ~Fd() { reset(); }
        void reset(int next = -1) noexcept;
    };

    struct Client {
        Fd socket;
        std::chrono::steady_clock::time_point deadline;
        std::string input, output;
        // Return false when the connection can be closed.
        bool readRequest(const Handler &handle);
        bool writeResponse();
    };

    void prepareSocketPath(const sockaddr_un &address);
    void openSocket();
    void closeSocket() noexcept;
    bool waitForEvents();
    void processClients();
    void acceptClient();

    std::string socket_path_;
    Handler handler_;
    Fd lock_fd_, server_fd_;
    struct stat bound_socket_{};
    bool bound_ = false;

    static constexpr int maxClients = 32;
    std::array<Client, maxClients> clients_;
    std::array<pollfd, maxClients + 1> events_{};
    int free_slot_ = -1;
};
