# Offline controller simulator

From the repository root with CMake, C++17 and nlohmann/json installed:

    cmake -S linux/simulation -B build/simulation -DCMAKE_BUILD_TYPE=Release
    cmake --build build/simulation --parallel 1
    python3 linux/tests/test_ipc.py

Pass a new Unix socket path inside a private directory as the only argument to
build/simulation/pacerbot_sim. One newline-delimited JSON request per connection.
The simulator has no UART or hardware linkage. Restart it to clear a simulated
emergency stop. This process provides no physical safety function.

## Server lifecycle

The simulator constructs ControllerServer with a socket path and a callback
to Simulation::handle. On the same thread, start() opens the listener,
run(stopping) polls for requests, and stop() releases clients, the socket
and the lock. SIGINT and SIGTERM only set the shutdown flag. The destructor
also calls stop() if the loop exits through an exception.

Each connection carries one JSON request and one reply, both terminated by
a newline. Up to 32 clients can be assembling requests concurrently. The
server processes complete requests one at a time. Keep callbacks short
because the event loop waits for each callback to return. Requests are
limited to 4096 bytes before the newline and accepted clients have a
one-second deadline.
