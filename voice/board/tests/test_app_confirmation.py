"""App decisions must be spoken even when the microphone receives no new utterance."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from voice_backend import Dialogue

class AppDecisionAPI:
    def __init__(self, status='awaiting_confirmation'):
        self.status = status
        self.reads = []
        self.offline = False
    def get(self, request_id):
        self.reads.append(request_id)
        if self.offline:
            raise OSError('temporary disconnect')
        results = [] if self.status != 'succeeded' else [dict(device_id='light', status='applied',
            state={'power': 'off'}, evidence='simulated', error=None)]
        return dict(request_id=request_id, status=self.status, message='조명을 끌까요?', results=results)
    def call(self, *args, **kwargs):
        raise AssertionError('Watching an app decision must never create or approve a request')

class AppConfirmationTest(unittest.TestCase):
    def make(self, status):
        api = AppDecisionAPI(status)
        dialogue = Dialogue(api, poll=0)
        dialogue.pending = 'voice-request'
        return api, dialogue
    def test_app_cancel_is_announced_once_without_new_speech(self):
        api, d = self.make('cancelled')
        say, log = d.poll_pending()
        self.assertIn('취소', say)
        self.assertEqual(log['final']['request_id'], 'voice-request')
        self.assertIsNone(d.pending)
        self.assertIsNone(d.poll_pending())
        self.assertEqual(api.reads, ['voice-request'])
    def test_app_approval_waits_for_execution_then_announces(self):
        api, d = self.make('executing')
        self.assertIsNone(d.poll_pending())
        self.assertEqual(d.pending, 'voice-request')
        api.status = 'succeeded'
        say, log = d.poll_pending()
        self.assertEqual(say, '조명을 껐어요.')
        self.assertEqual(log['final']['status'], 'succeeded')
        self.assertIsNone(d.poll_pending())
    def test_waiting_does_not_repeat_question(self):
        _, d = self.make('awaiting_confirmation')
        self.assertIsNone(d.poll_pending())
        self.assertEqual(d.pending, 'voice-request')
    def test_expiration_is_not_announced_as_success(self):
        _, d = self.make('expired')
        say, log = d.poll_pending()
        self.assertIn('실행하지', say)
        self.assertEqual(log['final']['status'], 'expired')
    def test_connection_error_keeps_question_for_retry(self):
        api, d = self.make('cancelled')
        api.offline = True
        self.assertIsNone(d.poll_pending())
        self.assertEqual(d.pending, 'voice-request')
        api.offline = False
        self.assertIn('취소', d.poll_pending()[0])
    def test_without_own_question_does_not_read_other_requests(self):
        api = AppDecisionAPI('cancelled'); d = Dialogue(api)
        self.assertIsNone(d.poll_pending())
        self.assertEqual(api.reads, [])

if __name__ == '__main__':
    unittest.main()
