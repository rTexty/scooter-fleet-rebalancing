"""Both launcher modes must pair their own HTML with the correct scenario catalog."""
import json
import os
from pathlib import Path
import socket
import subprocess
import time
import unittest
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[2]


class LauncherTest(unittest.TestCase):
    def test_map_is_default_and_classic_is_explicit(self):
        for args, base, scenario in [
            ([], '/map-demo/', 'manhattan_downtown'),
            (['--classic'], '/classic/', 'medium_canal_bend_daytime'),
        ]:
            with self.subTest(args=args):
                with socket.socket() as sock:
                    sock.bind(('127.0.0.1', 0))
                    port = sock.getsockname()[1]
                origin = f'http://127.0.0.1:{port}'
                run = subprocess.Popen([str(ROOT / 'start.sh'), *args], cwd=ROOT,
                                       env={**os.environ, 'PORT': str(port)},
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
                    for path in ('/', '/index.html'):
                        with urlopen(origin + path, timeout=5) as response:
                            self.assertIn(f'<base href="{base}">'.encode(), response.read())
                    with urlopen(origin + '/api/state', timeout=5) as response:
                        self.assertEqual(json.load(response)['scenario']['id'], scenario)
                finally:
                    run.terminate()
                    run.communicate(timeout=5)
