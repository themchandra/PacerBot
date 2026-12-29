#pragma once
#include <csignal>
#include <functional>
#include <string>

// One newline-delimited request per connection. Dispatches serially, even
// when multiple peers are assembling requests, so state has one owner.
class ControllerServer {
public:
  using Handler = std::function<std::string(const std::string &)>;
  void run(const std::string &path, const Handler &handle,
           const volatile std::sig_atomic_t &stopping);
};
