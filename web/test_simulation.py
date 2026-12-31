"""Dashboard integration tests with a local simulator and controlled IPC replies."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "linux/tests"))
import test_ipc


class Integration(test_ipc.SimulatorCase):
    def http(self, path, body=None, expected=200, headers=None):
        data = json.dumps(body).encode() if body is not None and not isinstance(body, bytes) else body
        req = urllib.request.Request(self.url+path,
            data=data,
            headers={"Content-Type":"application/json", **(headers or {})})
        try:
            response = urllib.request.urlopen(req, timeout=5)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            payload = response.read()
            self.assertEqual(response.status, expected, payload)
            return json.loads(payload)

    def start_api(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
            self.url = f"http://127.0.0.1:{port}"
            api = subprocess.Popen([sys.executable, "-B", "-m", "uvicorn", "main:app",
                                    "--fd", str(listener.fileno()), "--log-level", "error"],
                cwd=ROOT/"web/api", pass_fds=(listener.fileno(),),
                env=dict(os.environ, ROBOT_CONTROLLER_SOCKET=self.path, USE_MOCK_TELEMETRY="false"))
            self.addCleanup(self.stop, api)
            for _ in range(500):
                try:
                    self.assertTrue(self.http("/health")["success"])
                    break
                except urllib.error.URLError:
                    if api.poll() is not None:
                        self.fail("API exited")
                    time.sleep(.05)
            else:
                self.fail("API startup timeout")

    def test_invalid_pace_json(self):
        self.start_api()
        for raw in [b'{"pace_kmh":5,"pace_kmh":17}', br'{"pace_kmh":5,"pace\u005fkmh":17}',
                    b'{"pace_kmh":1e309}', b'{"pace_kmh":NaN}', b'{"pace_kmh":-Infinity}']:
            with self.subTest(raw=raw):
                self.http("/api/pace/set", raw, 422)
                self.assertEqual(self.http("/api/telemetry")["state"], "idle")

    def test_invalid_simulator_replies(self):
        self.start_api()
        sample = self.http("/api/telemetry")
        self.stop(self.sim)
        # Record what the API sends after the simulator socket is replaced.
        with socket.socket(socket.AF_UNIX) as listener, ThreadPoolExecutor(1) as pool:
            listener.bind(self.path)
            listener.listen()
            listener.settimeout(3)

            def exchange(path, body, status, result):
                response = pool.submit(self.http, path, body, status)
                conn, _ = listener.accept()
                with conn, conn.makefile("rb") as stream:
                    conn.settimeout(3)
                    request = json.loads(stream.readline())
                    conn.sendall((json.dumps({"ok": True, "result": result}) + "\n").encode())
                response.result(timeout=5)
                return request["method"]

            for path, body in [("pace/set", {"pace_kmh": 12}), ("control/start", {}),
                               ("control/stop", {}), ("control/estop", {})]:
                with self.subTest(path=path):
                    method = exchange("/api/" + path, body, 503, {"mode": "other"})
                    self.assertEqual(method, "health")
            for fields in [dict(current_speed=True), dict(current_speed=31),
                           dict(target_speed=-2), dict(target_speed=0.5),
                           dict(target_speed=31), dict(timestamp_ms="1"),
                           dict(distance_m=None), dict(elapsed_s=-1)]:
                with self.subTest(fields=fields):
                    method = exchange("/api/telemetry", None, 502, {**sample, **fields})
                    self.assertEqual(method, "get_telemetry")

    def test_socket_replaced_after_health(self):
        self.start_api()
        sample = self.http("/api/telemetry")
        self.stop(self.sim)
        with socket.socket(socket.AF_UNIX) as first, socket.socket(socket.AF_UNIX) as second, \
                ThreadPoolExecutor(1) as pool:
            first.bind(self.path)
            first.listen()
            first.settimeout(3)
            response = pool.submit(self.http, "/api/control/start", {}, 503)
            conn, _ = first.accept()
            with conn, conn.makefile("rb") as stream:
                conn.settimeout(3)
                self.assertEqual(json.loads(stream.readline())["method"], "health")
                os.rename(self.path, self.path + ".old")
                second.bind(self.path)
                second.listen()
                second.settimeout(3)
                conn.sendall((json.dumps({"ok": True, "result": sample}) + "\n").encode())
            conn, _ = second.accept()
            with conn:
                conn.settimeout(3)
                self.assertEqual(conn.recv(1), b"")
            response.result(timeout=5)

    def test_web(self):
        self.start_api()
        with urllib.request.urlopen(self.url+"/",timeout=5) as page:
            self.assertIn(b'id="root"',page.read())
        telemetry = "/api/telemetry"
        set_pace = "/api/pace/set"
        start, stop, estop = ["/api/control/"+name for name in ("start","stop","estop")]
        initial = self.http(telemetry)
        self.assertEqual((initial["mode"],initial["state"]), ("simulation","idle"))
        self.http(start, {}, 409)
        for bad in [0, -1, 31, True, "12"]:
            self.http(set_pace, {"pace_kmh":bad}, 422)
        self.http(set_pace, {"pace_kmh":12}, 403, {"Origin":"http://other.invalid"})
        self.http(set_pace, {"pace_kmh":12})
        self.assertEqual(self.http(telemetry)["state"], "ready")
        self.http(start,{})
        time.sleep(.15)
        data = self.http(telemetry)
        self.assertEqual(data["current_speed"],12)
        self.assertGreater(data["elapsed_s"],.1)
        self.assertAlmostEqual(data["distance_m"],data["elapsed_s"]*12/3.6)
        self.http(set_pace, {"pace_kmh":10})
        self.assertEqual(self.http(telemetry)["current_speed"],10)
        self.http(stop,{})
        frozen = self.http(telemetry)
        self.http(stop,{})
        self.assertEqual(self.http(telemetry)["distance_m"], frozen["distance_m"])
        self.http(start,{})
        self.http(estop,{})
        self.http(stop,{})
        self.http(start,{},409)
        self.http(set_pace, {"pace_kmh":12},409)
        self.assertEqual(self.http(telemetry)["state"], "emergency_stop")
        self.stop(self.sim)
        for path in (telemetry, "/health"):
            self.http(path, expected=503)
        self.http(start,{},503)
        self.start_sim()
        self.assertEqual(self.http(telemetry)["state"], "idle")


if __name__ == "__main__":
    unittest.main(verbosity=2)
