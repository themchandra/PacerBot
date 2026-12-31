#include "controller_server.h"
#include "simulation.h"
#include <iostream>
#include <sys/stat.h>

static volatile std::sig_atomic_t stopping = 0;
static void stop(int) { stopping = 1; }

int main(int argc, char **argv) {
  if (argc != 2) {
    std::cerr << "Usage: pacerbot_sim /private/directory/sim.sock\n";
    return 2;
  }
  umask(0077);
  std::signal(SIGINT, stop);
  std::signal(SIGTERM, stop);
  std::signal(SIGPIPE, SIG_IGN);
  try {
    Simulation sim;
    ControllerServer server(argv[1], [&sim](const std::string &input) {
      try {
        return sim.handle(input);
      } catch (const std::exception &) {
        return std::string(R"({"ok":false,"error":"Invalid request"})");
      }
    });

    if (!server.start())
      return 1;
    server.run(stopping);
    server.stop();
  } catch (const std::exception &e) {
    std::cerr << e.what() << '\n';
    return 1;
  }
}
