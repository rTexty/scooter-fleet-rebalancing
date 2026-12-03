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
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[2]


class LauncherTest(unittest.TestCase):
    def test_removed_mode_is_rejected(self):
        result = subprocess.run([ROOT / 'start.sh', '--classic'], cwd=ROOT, timeout=3,
                                env={**os.environ, 'PORT': 'invalid'}, capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stderr.strip(), b'Usage: ./start.sh')

    def test_public_launchers_serve_manhattan(self):
        launchers = (
            ([ROOT / 'start.sh'], ''),
            ([sys.executable, '-u', ROOT / 'backend/server.py'], ''),
            ([ROOT / 'start.sh'], 'switchyard.up.railway.app'),
        )
        for command, domain in launchers:
            with self.subTest(command=command, domain=domain):
                with socket.socket() as sock:
                    sock.bind(('127.0.0.1', 0))
                    port = sock.getsockname()[1]
                origin = f'http://127.0.0.1:{port}'
                env = {**os.environ, 'PORT': str(port), 'RAILWAY_PUBLIC_DOMAIN': domain}
                run = subprocess.Popen(command, cwd=ROOT, env=env,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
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
                    if domain:
                        self.check_railway_writes(origin, domain)
                finally:
                    run.terminate()
                    stdout, _ = run.communicate(timeout=5)
                bind_host = '0.0.0.0' if domain else '127.0.0.1'
                self.assertIn(f'http://{bind_host}:{port}/'.encode(), stdout)

    def check_railway_writes(self, origin, domain):
        for minute, headers in enumerate((
            {'Host': domain},
            {'Host': 'internal', 'X-Forwarded-Host': domain},
        ), start=1):
            request = Request(origin + '/api/step', data=b'{"minutes":1}', headers={
                **headers, 'Content-Type': 'application/json', 'Origin': f'https://{domain}',
            })
            with urlopen(request, timeout=5) as response:
                self.assertEqual(json.load(response)['minute'], minute)

        for headers in (
            {'Host': domain, 'Origin': 'https://other.example'},
            {'Host': 'other.example', 'Origin': f'https://{domain}'},
            {'Host': domain, 'Origin': f'http://{domain}'},
            {'Host': domain},
        ):
            with self.subTest(headers=headers):
                request = Request(origin + '/api/step', data=b'{"minutes":1}',
                                  headers={**headers, 'Content-Type': 'application/json'})
                with self.assertRaises(HTTPError) as error:
                    urlopen(request, timeout=5)
                with error.exception as response:
                    self.assertEqual(response.code, 403)
