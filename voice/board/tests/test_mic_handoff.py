"""Capture must stop before acknowledging phone ownership; failures pause input."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mic_handoff import MicHandoff
from dialogue_policy import confirmation
from voice_backend import Dialogue


class HandoffTest(unittest.TestCase):
    def test_ack_only_after_caller_stops_capture_and_expiry_resumes(self):
        now = [0.0]
        state = dict(active=True, owner='phone-one', acknowledged=False)
        calls = []
        def transport(path, body):
            calls.append((path, body))
            if path == '/ack':
                state['acknowledged'] = True
            return dict(state)
        gate = MicHandoff('http://unused', clock=lambda: now[0], transport=transport)
        self.assertTrue(gate.should_pause())
        self.assertEqual([p for p, _ in calls], ['?board=true'])
        gate.acknowledge_stopped()  # caller closes capture before invoking this
        self.assertEqual(calls[-1], ('/ack', {'owner': 'phone-one'}))
        gate.acknowledge_stopped()
        self.assertEqual(len(calls), 2)
        now[0] = 0.3
        state.update(active=False, owner=None, acknowledged=False)
        self.assertFalse(gate.should_pause())

    def test_network_loss_pauses_until_status_recovers(self):
        now = [0.0]
        failed = [True]
        def transport(path, body):
            if failed[0]: raise OSError('disconnected')
            return dict(active=False, owner=None, acknowledged=False)
        gate = MicHandoff('http://unused', clock=lambda: now[0], transport=transport)
        self.assertTrue(gate.should_pause())
        gate.acknowledge_stopped()
        failed[0] = False
        now[0] = 0.3
        self.assertFalse(gate.should_pause())

    def test_eum_correction_is_exact_and_only_used_with_pending_question(self):
        for text in ('음.', '嗯.', '응', '네.'):
            self.assertEqual(confirmation(text), 'approve')
        for text in ('음?', '음 잠깐', '嗯?', '불 켜줘'):
            self.assertIsNone(confirmation(text))
        class API:
            def __init__(self): self.calls = []
            def call(self, method, path, body, key=None):
                self.calls.append((path, body))
                return 202, {'request_id': 'ordinary'}
            def get(self, ident):
                return dict(request_id=ident, status='succeeded', message='확인', results=[])
        api = API()
        Dialogue(api, poll=0).handle('음.')
        self.assertEqual(api.calls[0][0], '/api/v1/requests')


if __name__ == '__main__': unittest.main()
