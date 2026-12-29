# Offline controller simulator

From the repository root with CMake, C++17 and nlohmann/json installed:

    cmake -S linux/simulation -B build/simulation -DCMAKE_BUILD_TYPE=Release
    cmake --build build/simulation --parallel 1
    python3 linux/tests/test_ipc.py

Pass a new Unix socket path inside a private directory as the only argument to
build/simulation/pacerbot_sim. One newline-delimited JSON request per connection.
The simulator has no UART or hardware linkage. Restart it to clear a simulated
emergency stop. This process provides no physical safety function.
