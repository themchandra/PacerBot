"""End-to-end simulator tests. No hardware executable or Python mock."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "linux/tests"))
import test_ipc


class Integration(test_ipc.SimulatorCase):
    def http(self, path, body=None, expected=200, headers=None):
        req = urllib.request.Request(self.url+path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type":"application/json", **(headers or {})})
        try:
            response = urllib.request.urlopen(req, timeout=5)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            payload = response.read()
            self.assertEqual(response.status, expected, payload)
            return json.loads(payload)

    def test_web(self):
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
