"""Board confirmation routing without audio models or backend requests."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from voice_backend import Dialogue
from speech_text import tts_text


class API:
    def __init__(self):
        self.calls = []
        self.status = 'awaiting_confirmation'

    def get(self, ident):
        return dict(request_id=ident, status=self.status, message='조명을 끌까요?', results=[])

    def call(self, method, path, body, key=None):
        self.calls.append((path, body))
        if path.endswith('/confirmation'):
            self.status = 'cancelled' if body['decision'] == 'cancel' else 'succeeded'
            return 200 if self.status == 'cancelled' else 202, {}
        return 202, {'request_id': 'new-request'}


class DialogueTest(unittest.TestCase):
    def test_cancel_only_targets_the_live_question(self):
        api = API(); dialogue = Dialogue(api, poll=0); dialogue.pending = 'asked-request'
        text, record = dialogue.handle('아니.')
        self.assertEqual(api.calls, [('/api/v1/requests/asked-request/confirmation', {'decision': 'cancel'})])
        self.assertEqual(record['final']['status'], 'cancelled')
        self.assertIn('그대로', text)

    def test_expired_question_cannot_be_approved(self):
        api = API(); api.status = 'expired'
        dialogue = Dialogue(api, poll=0); dialogue.pending = 'old-request'
        dialogue.handle('응.')
        self.assertTrue(api.calls)
        self.assertFalse(any(path.endswith('/confirmation') for path, _ in api.calls))

    def test_pronunciation_changes_only_spoken_words(self):
        self.assertEqual(tts_text('TV를 껐어요.'), '텔레비전을 껐어요.')


if __name__ == '__main__':
    unittest.main()
