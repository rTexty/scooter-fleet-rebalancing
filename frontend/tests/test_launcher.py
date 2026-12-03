"""Public launch commands serve the Manhattan dispatcher and its road graph."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[2]


class LauncherTest(unittest.TestCase):
    def test_removed_mode_is_rejected(self):
        result = subprocess.run([ROOT / 'start.sh', '--classic'], cwd=ROOT, timeout=3,
                                env={**os.environ, 'PORT': 'invalid'}, capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stderr.strip(), b'Usage: ./start.sh')

    def test_public_launchers_serve_manhattan(self):
        for command in ([ROOT / 'start.sh'], [sys.executable, ROOT / 'backend/server.py']):
            with self.subTest(command=command):
                with socket.socket() as sock:
                    sock.bind(('127.0.0.1', 0))
                    port = sock.getsockname()[1]
                origin = f'http://127.0.0.1:{port}'
                run = subprocess.Popen(command, cwd=ROOT, env={**os.environ, 'PORT': str(port)},
                                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                try:
                    deadline = time.monotonic() + 12
                    while run.poll() is None:
                        try:
                            with urlopen(origin + '/health', timeout=1) as response:
                                self.assertEqual(response.status, 200)
                            break
                        except OSError:
                            if time.monotonic() >= deadline:
                                self.fail('Launcher failed to serve /health within 12 seconds')
                            time.sleep(.05)
                    self.assertIsNone(run.poll(), 'Launcher exited before serving its UI')
                    for path in ('/', '/index.html', '/map-demo/'):
                        with urlopen(origin + path, timeout=5) as response:
                            self.assertIn(b'<base href="/map-demo/">', response.read())
                    with urlopen(origin + '/api/state', timeout=5) as response:
                        self.assertEqual(json.load(response)['scenario']['id'], 'manhattan_downtown')
                    with self.assertRaises(HTTPError) as error:
                        urlopen(origin + '/classic/index.html', timeout=5)
                    with error.exception as response:
                        self.assertEqual(response.code, 404)
                finally:
                    run.terminate()
                    run.communicate(timeout=5)
