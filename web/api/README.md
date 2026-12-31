# Simulator IPC and HTTP

[Start the full simulator](../README.md). For separate processes create a
private directory with mktemp -d, export ROBOT_CONTROLLER_SOCKET pointing
to a new socket inside it, then run build/simulation/pacerbot_sim with that
path as its sole argument. Start the API in the same environment using
web/api/venv/bin/python web/api/main.py. The standalone API defaults to
~/.pacerbot-sim/controller.sock. USE_MOCK_TELEMETRY=true explicitly selects
the older Python mock for UI development. The combined launcher always
uses the C++ simulator.

Before sending each command, the API asks the configured endpoint for
`health` and requires `mode=simulation`. The command uses a second connection
because the simulator accepts one request per connection. The client checks
that the socket file still has the same device and inode before writing.
This guards against accidental misconfiguration. It does not authenticate
a service. Keep the socket in a private directory.

| HTTP | IPC method | Params |
|---|---|---|
| GET /health | health | {} |
| GET /api/telemetry | get_telemetry | {} |
| POST /api/pace/set | set_pace | {"pace_kmh":12} |
| POST /api/control/start | start | {} |
| POST /api/control/stop | stop | {} |
| POST /api/control/estop | estop | {} |

Each Unix stream connection carries one UTF-8 JSON line in each direction.
The server bounds requests to 4096 bytes excluding newline, 32 simultaneous
clients and a one-second connection lifetime. State changes execute serially.
The default Python timeout is 1.5 seconds per I/O operation.

```json
{"method":"set_pace","params":{"pace_kmh":12}}
{"ok":true,"result":{"mode":"simulation","state":"ready","timestamp_ms":1234567890000,"current_speed":0,"target_speed":12,"speed_error":-12,"elapsed_s":0,"distance_m":0}}
```

Commands return a snapshot over IPC. HTTP commands acknowledge success
and the dashboard polls telemetry for confirmed state. Speeds are km/h,
speed_error is current minus target, timestamp_ms is Unix milliseconds.
The simulator accepts 1–30 km/h (60:00–2:00 min/km). A refused transition
returns {"ok":false,"code":"conflict","error":"Set a target pace first."}
and HTTP 409. HTTP validation failures return 422. Lost connectivity
returns 503. Invalid telemetry fields return 502. No automatic mock fallback.

Pace requests reject duplicate keys, non-finite numbers and values outside
1–30 km/h. Telemetry requires numeric values without string or boolean
coercion. Simulator replies must include nonnegative elapsed time and
distance. The optional Python mock omits these counters.
