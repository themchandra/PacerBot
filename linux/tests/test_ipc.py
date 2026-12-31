"""End-to-end simulator tests. No hardware executable or Python mock."""
import concurrent.futures
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "build/simulation/pacerbot_sim"


class SimulatorCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(folder.cleanup)
        self.path = str(Path(folder.name) / "test.sock")
        self.start_sim()

    def start_sim(self):
        self.sim = subprocess.Popen([SIM, self.path])
        self.addCleanup(self.stop, self.sim)
        for _ in range(200):
            if self.sim.poll() is not None:
                self.fail("Simulator exited")
            if Path(self.path).is_socket():
                try:
                    if self.rpc(b'{"method":"health","params":{}}\n')["ok"]:
                        return
                except OSError:
                    pass
            time.sleep(.02)
        self.fail("Simulator startup failed")

    @staticmethod
    def stop(proc):
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)

    def connect(self):
        sock = socket.socket(socket.AF_UNIX)
        sock.settimeout(3)
        try:
            sock.connect(self.path)
        except OSError:
            sock.close()
            raise
        return sock

    def rpc(self, raw):
        with self.connect() as client:
            client.sendall(raw)
            with client.makefile("rb") as stream:
                return json.loads(stream.readline())

    def test_protocol(self):
        for raw in [b'{', b'x'*4097, b'{"method":"missing","params":{}}',
                    b'{"method":"set_pace","params":{"pace_kmh":true}}',
                    b'{"method":"set_pace","params":{"pace_kmh":31}}',
                    b'{"method":"set_pace","params":{"pace_kmh":0}}',
                    b'{"method":"stop","params":{"foo":3}}']:
            self.assertFalse(self.rpc(raw+b'\n')["ok"])
        with self.connect() as slow, self.connect() as split:
            slow.sendall(b'{')
            split.sendall(b'{"method":"get_')
            time.sleep(.03)
            split.sendall(b'telemetry","params":{}}\n')
            with split.makefile("rb") as stream:
                self.assertTrue(json.loads(stream.readline())["ok"])
            with concurrent.futures.ThreadPoolExecutor(6) as pool:
                for reply in pool.map(self.rpc, [b'{"method":"health","params":{}}\n']*20):
                    self.assertTrue(reply["ok"])
            self.assertEqual(slow.recv(1), b'')
        self.assertNotEqual(subprocess.run([SIM, self.path], capture_output=True).returncode, 0)
        self.assertTrue(self.rpc(b'{"method":"health","params":{}}\n')["ok"])
        self.sim.kill()
        self.sim.wait()
        self.start_sim()  # stale socket
        self.stop(self.sim)
        self.assertFalse(Path(self.path).exists())
        Path(self.path).write_text("keep")
        self.assertNotEqual(subprocess.run([SIM, self.path], capture_output=True).returncode, 0)
        self.assertEqual(Path(self.path).read_text(), "keep")

    def test_shutdown_with_incomplete_request(self):
        with self.connect() as slow:
            slow.sendall(b'{"method":')
            self.assertTrue(self.rpc(b'{"method":"health","params":{}}\n')["ok"])
            self.stop(self.sim)
            self.assertEqual(self.sim.returncode, 0)
            self.assertFalse(Path(self.path).exists())
        self.start_sim()  # the lock and socket must be available immediately

    def test_shutdown_preserves_replacement_file(self):
        path = Path(self.path)
        path.unlink()
        path.write_text("keep")
        self.stop(self.sim)
        self.assertEqual(path.read_text(), "keep")

    def test_shutdown_preserves_replacement_socket(self):
        path = Path(self.path)
        # Keep the original inode alive to verify identity rather than type alone.
        path.rename(path.with_suffix(".old"))
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as replacement:
            replacement.bind(self.path)
            replacement.listen(1)
            self.stop(self.sim)
            self.assertTrue(path.is_socket())

    def test_frame_boundary(self):
        request = b'{"method":"health","params":{}}'
        self.assertTrue(self.rpc(request.ljust(4096) + b'\n')["ok"])
        self.assertFalse(self.rpc(request.ljust(4097) + b'\n')["ok"])

    def test_rejects_malformed_commands_without_changing_state(self):
        initial = self.rpc(b'{"method":"set_pace","params":{"pace_kmh":12}}\n')["result"]
        # Use raw bytes because a Python dict cannot preserve duplicate keys.
        for raw in [
            b'{"method":"start","params":{}}\x00ignored',
            b'{"method":"health","method":"estop","params":{}}',
            b'{"method":"start","params":{},"params":{}}',
            b'{"method":"set_pace","params":{"pace_kmh":5,"pace_kmh":17}}',
            br'{"method":"set_pace","params":{"pace_kmh":5,"pace\u005fkmh":17}}',
        ]:
            with self.subTest(raw=raw):
                reply = self.rpc(raw + b'\n')
                self.assertFalse(reply["ok"])
                self.assertEqual(reply["code"], "invalid_request")
                current = self.rpc(b'{"method":"get_telemetry","params":{}}\n')["result"]
                for field in ("state", "target_speed", "current_speed", "elapsed_s", "distance_m"):
                    self.assertEqual(current[field], initial[field])

    def test_transitions(self):
        def command(method, **params):
            data = json.dumps(dict(method=method, params=params)) + "\n"
            return self.rpc(data.encode())
        self.assertFalse(command("start")["ok"])
        self.assertTrue(command("set_pace", pace_kmh=10)["ok"])
        self.assertTrue(command("start")["ok"])
        self.assertEqual(command("get_telemetry")["result"]["state"], "running")
        self.assertTrue(command("stop")["ok"])
        self.assertTrue(command("estop")["ok"])
        self.assertFalse(command("start")["ok"])
        self.assertEqual(command("get_telemetry")["result"]["state"], "emergency_stop")


if __name__ == "__main__":
    unittest.main(verbosity=2)
