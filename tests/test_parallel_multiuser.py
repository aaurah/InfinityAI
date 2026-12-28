"""Parallel multi-user replies: both users stream together, not queued.

Run: python3 -m unittest tests.test_parallel_multiuser -v
"""
import io, json, os, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'termux-live/orahai-accounts'))
sys.path.insert(0, str(ROOT / 'termux-live/orahai-auto/pwa-v4'))
os.environ.setdefault('ORAHAI_PRINCIPAL_KEY_FILE', str(
    Path(tempfile.mkdtemp()) / 'principal.key'))
import background_chat, guard  # noqa: E402
from tests.test_background_queue import call  # noqa: E402


class InterleavingUpstream:
    """Slow stream: delta, wait, delta. Records global event order."""
    def __init__(self):
        self.events = []
        self.lock = threading.Lock()
        self.release = threading.Event()

    def urlopen(self, req, timeout=None):
        payload = json.loads(req.data)
        who = payload['message']
        outer = self

        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def close(self): pass
            def __iter__(self):
                for part in ('one-', 'two'):
                    with outer.lock:
                        outer.events.append((who, part))
                    yield json.dumps({'delta': who + part}).encode() + b'\n'
                    time.sleep(0.25)
                yield json.dumps({'done': True}).encode() + b'\n'
        return Resp()


class ParallelTest(unittest.TestCase):
    def setUp(self):
        background_chat.jobs.clear()

    def test_gate_two_guests_plus_owner(self):
        gate = guard.InferenceGate()  # default capacity
        self.assertEqual(gate.total, 3)
        self.assertTrue(gate.acquire(owner=False, timeout_s=0))
        self.assertTrue(gate.acquire(owner=False, timeout_s=0))  # 2nd guest parallel
        self.assertFalse(gate.acquire(owner=False, timeout_s=0))  # 3rd guest queues
        self.assertTrue(gate.acquire(owner=True, timeout_s=0))   # owner reserve
        for _ in range(3):
            gate.release()

    def test_both_users_receive_deltas_concurrently(self):
        up = InterleavingUpstream()
        with mock.patch.object(background_chat.urllib.request, 'urlopen', up.urlopen):
            ka, kb = 'a' * 64, 'b' * 64
            ra = call('start', ka, 'A', {'message': 'A'})
            rb = call('start', kb, 'B', {'message': 'B'})
            self.assertEqual(ra[1]['state'], 'running')
            self.assertEqual(rb[1]['state'], 'running')  # not queued
            for _ in range(250):
                if background_chat.jobs[ka]['done'] and background_chat.jobs[kb]['done']:
                    break
                time.sleep(0.02)
            self.assertTrue(background_chat.jobs[ka]['done'])
            self.assertTrue(background_chat.jobs[kb]['done'])
        # Interleaved: B's first delta arrived before A's stream finished,
        # and neither user's text leaked into the other's job.
        order = [who for who, _ in up.events]
        self.assertLess(order.index('B'), len(order) - 1)
        self.assertIn('A', order[order.index('B'):])
        for key, who in ((ka, 'A'), (kb, 'B')):
            text = ''.join(e.get('delta', '') for e in background_chat.jobs[key]['events'])
            self.assertEqual(text, who + 'one-' + who + 'two')

    def test_cancel_one_other_continues_and_cap_queues(self):
        up = InterleavingUpstream()
        with mock.patch.object(background_chat.urllib.request, 'urlopen', up.urlopen):
            keys = [f'{i + 41:064x}' for i in range(4)]
            results = [call('start', k, g, {'message': g})
                       for k, g in zip(keys, 'ABCD')]
            states = [r[1]['state'] for r in results]
            self.assertEqual(states.count('running'), 3)
            self.assertEqual(states.count('queued'), 1)
            self.assertGreaterEqual(results[3][1]['queue_position'], 1)
            call('stop', keys[0], 'A')
            for _ in range(300):
                if all(background_chat.jobs[k]['done'] for k in keys):
                    break
                time.sleep(0.02)
            self.assertTrue(all(background_chat.jobs[k]['done'] for k in keys))
            text_b = ''.join(e.get('delta', '') for e in background_chat.jobs[keys[1]]['events'])
            self.assertEqual(text_b, 'Bone-Btwo')  # unaffected by A's cancel


if __name__ == '__main__':
    unittest.main()
