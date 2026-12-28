"""Multi-user background queue tests (2026-12-28 Background HTTP 404).

Two phones asking at once must queue fairly, never 404/429; a job is
bound to its owner session; stopping a queued job frees its place.

Run: python3 -m unittest tests.test_background_queue -v  (from repo root)
"""
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'termux-live/orahai-accounts'))
os.environ.setdefault('ORAHAI_PRINCIPAL_KEY_FILE', str(
    Path(tempfile.mkdtemp()) / 'principal.key'))

import background_chat  # noqa: E402


class FakeHandler:
    def __init__(self, body, guest='A'):
        raw = json.dumps(body).encode()
        self.headers = {
            'Origin': 'https://ai.orahdex.site',
            'Content-Length': str(len(raw)),
            'Cookie': '__Host-orah_att=' + guest * 43,
        }
        self.rfile = io.BytesIO(raw)
        self.result = None
        self._pending_cookie = None

    def err(self, status, msg):
        self.result = (status, {'error': msg})
        return self.result

    def response(self, status, body):
        self.result = (status, body)
        return self.result

    def device_bearer(self):
        return ''

    def session(self):
        return None, None


def call(action, key, guest, payload=None):
    body = {'key': key, 'offset': 0}
    if payload is not None:
        body['payload'] = payload
    h = FakeHandler(body, guest)
    background_chat.handle(h, '/account/background-' + action)
    return h.result


class BlockingUpstream:
    """Fake chat-stream that blocks until released; tracks concurrency."""

    def __init__(self):
        self.release = threading.Event()
        self.entered = 0
        self.concurrent = 0
        self.max_concurrent = 0
        self.lock = threading.Lock()

    def urlopen(self, req, timeout=None):
        outer = self

        class Resp:
            def __enter__(self):
                with outer.lock:
                    outer.entered += 1
                    outer.concurrent += 1
                    outer.max_concurrent = max(outer.max_concurrent,
                                               outer.concurrent)
                return self

            def __exit__(self, *a):
                with outer.lock:
                    outer.concurrent -= 1
                return False

            def __iter__(self):
                outer.release.wait(10)
                yield json.dumps({'delta': 'story'}).encode() + b'\n'
                yield json.dumps({'done': True}).encode() + b'\n'

            def close(self):
                pass

        return Resp()


class BackgroundQueueTest(unittest.TestCase):
    def setUp(self):
        background_chat.jobs.clear()
        self.up = BlockingUpstream()
        patcher = mock.patch.object(background_chat.urllib.request,
                                    'urlopen', self.up.urlopen)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.up.release.set)

    def wait_done(self, keys):
        for _ in range(250):
            if all(background_chat.jobs[k]['done'] for k in keys):
                return
            time.sleep(0.02)
        self.fail('jobs did not finish')

    def test_four_guests_queue_no_404(self):
        guests = ['A', 'B', 'C', 'D']  # Motorola + iPhone + two more
        keys = [f'{i + 1:064x}' for i in range(4)]
        results = [call('start', k, g, {'message': 'Tell me story'})
                   for k, g in zip(keys, guests)]
        # Nobody is rejected: three run in parallel, one queues.
        self.assertEqual([r[0] for r in results], [200] * 4)
        states = [r[1]['state'] for r in results]
        self.assertEqual(states.count('running'), 3)
        self.assertEqual(states.count('queued'), 1)
        for r in results:
            if r[1]['state'] == 'queued':
                self.assertGreaterEqual(r[1]['queue_position'], 1)
        # Polling another guest's job leaks nothing (404), own poll works.
        self.assertEqual(call('poll', keys[0], 'B')[0], 404)
        self.assertEqual(call('poll', keys[0], 'A')[0], 200)
        self.up.release.set()
        self.wait_done(keys)
        self.assertLessEqual(self.up.max_concurrent, 3)
        self.assertGreaterEqual(self.up.max_concurrent, 2)  # truly parallel
        for k, g in zip(keys, guests):
            status, body = call('poll', k, g)
            self.assertEqual(status, 200)
            self.assertTrue(body['finished'])
            deltas = ''.join(e.get('delta', '') for e in body['events'])
            self.assertEqual(deltas, 'story')

    def test_per_owner_cap_does_not_starve_others(self):
        keys = [f'{i + 11:064x}' for i in range(5)]
        for k in keys[:4]:
            self.assertEqual(
                call('start', k, 'A', {'message': 'x'})[0], 200)
        # Fifth job from the same guest hits the fairness cap...
        self.assertEqual(call('start', keys[4], 'A', {'message': 'x'})[0],
                         429)
        # ...but a different guest still queues fine.
        self.assertEqual(
            call('start', 'f' * 64, 'B', {'message': 'x'})[0], 200)
        self.up.release.set()
        self.wait_done(keys[:4] + ['f' * 64])

    def test_stop_queued_job_never_runs(self):
        keys = [f'{i + 21:064x}' for i in range(4)]
        for k, g in zip(keys, 'ABCD'):
            call('start', k, g, {'message': 'x'})
        status, body = call('stop', keys[3], 'D')
        self.assertEqual(status, 200)
        self.assertTrue(body['finished'])
        self.up.release.set()
        self.wait_done(keys)
        self.assertEqual(self.up.entered, 3)  # stopped job never ran

    def test_unknown_job_404_frontend_restarts(self):
        # Server restart wipes in-memory jobs: poll is 404 and the
        # frontend must re-start the same key instead of erroring.
        self.assertEqual(call('poll', 'e' * 64, 'A')[0], 404)
        js = (ROOT / 'account.js').read_text()
        self.assertIn('HTTP 404', js)
        self.assertIn('resuming generation', js)
        self.assertIn('queued, waiting your turn', js)


if __name__ == '__main__':
    unittest.main()
