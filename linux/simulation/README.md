# Offline controller simulator

Use `pacerbot_sim` to exercise the dashboard’s commands and telemetry over a
private Unix socket on Linux or macOS. The simulator tracks speed, elapsed
time and distance in memory. It has no HAL, UART or STM32 connection. Its
emergency stop affects only the simulation and cannot stop a physical robot.

## Build and test

From the repository root, use CMake 3.18+, a C++17 compiler, Python 3 and
the nlohmann/json headers. If CMake cannot find `nlohmann/json.hpp`, add
`-DJSON_INCLUDE=/path/to/include` to the first command.

```sh
cmake -S linux/simulation -B build/simulation -DCMAKE_BUILD_TYPE=Release
cmake --build build/simulation --parallel 2
python3 linux/tests/test_ipc.py
```

The tests start their own simulator instances. They check invalid messages,
state changes, concurrent clients, shutdown and recovery from stale sockets.

## Try a simulated run

In **terminal 1**, create a private directory and start the server. Copy
the printed socket path into terminal 2. Keep the server running.

```sh
dir=$(mktemp -d /tmp/pacerbot.XXXXXX)
echo "$dir/controller.sock"
build/simulation/pacerbot_sim "$dir/controller.sock"
```

In **terminal 2**, replace the example path below with the printed path.
This Python example uses only the standard library. Each call opens a new
connection, sends one command and prints the reply.

```sh
export ROBOT_CONTROLLER_SOCKET=/tmp/pacerbot.XXXXXX/controller.sock
python3 - <<'PYTHON'
import json, os, socket, time

def call(method, **params):
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(2)
        client.connect(os.environ["ROBOT_CONTROLLER_SOCKET"])
        request = {"method": method, "params": params}
        client.sendall((json.dumps(request) + "\n").encode())
        with client.makefile("rb") as stream:
            print(method, json.loads(stream.readline()))

call("health")
call("set_pace", pace_kmh=12)
call("start")
time.sleep(1)
call("get_telemetry")
call("stop")
PYTHON
```

On a fresh simulator, expect `idle → ready → running → stopped`. At 12 km/h
the distance increases by about 3.33 metres in one second. After stopping,
current speed is zero and the counters stay fixed. Run the example again
to resume with the same counters. Press **Ctrl+C** in terminal 1 to exit.
Restart the process to reset all state, including a latched emergency stop.

## Command reference

Each request has exactly two fields, `method` and `params`. Use an empty
object for `params` except when setting pace.

| Method | Effect |
| --- | --- |
| `health`, `get_telemetry` | Return the current snapshot without changing the operating state. |
| `set_pace` | Accept a numeric `pace_kmh` from 1 to 30 inclusive. Enter `ready` or update speed immediately while running. |
| `start` | Run at the selected pace. Starting without a target returns a conflict. |
| `stop` | Move from `ready` or `running` to `stopped`. Keep the target and counters. |
| `estop` | Latch `emergency_stop`. Both `start` and `set_pace` return a conflict until restart. |

A successful reply has `ok=true` and a `result` object. Speeds are in km/h,
`speed_error` is current speed minus target speed, and `timestamp_ms` is Unix
time in milliseconds. Only time spent running contributes to `elapsed_s` and
`distance_m`. The simulation assumes instant speed changes.

For example, sending `{"method":"start","params":{}}` before setting a pace returns

```json
{"ok":false,"code":"conflict","error":"Set a target pace first."}
```

Errors include `ok=false` and an `error` message. Raw NUL bytes and duplicate
JSON keys, including repeated names inside `params`, return `invalid_request`
without executing the command.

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
