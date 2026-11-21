"""Real adapter contracts without a board or model request."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from serving import guarded_rkllm as api


class GuardedRKLLMTest(unittest.TestCase):
    def predict(self, output, text='조명 꺼 줘', pending=False):
        engine = api.GuardedRKLLMEngine()
        with tempfile.TemporaryDirectory() as tmp, patch.object(api, 'LOG', Path(tmp) / 'interpret.jsonl'):
            with patch.object(engine, 'raw', return_value=json.dumps(output, ensure_ascii=False)):
                result = engine.predict(text, '불을 꺼 드릴까요?' if pending else None, pending)
            entry = json.loads(api.LOG.read_text())
        return result, entry

    def test_raw_and_correction_remain_separate(self):
        raw = dict(intent='device_control', needs_confirm=False, targets=['light'],
                   action='turn_off', response='조명 끄기 요청을 확인했어요.')
        result, log = self.predict(raw)
        self.assertEqual(result, raw)
        self.assertEqual(json.loads(log['raw_model_output']), raw)
        self.assertIsNone(log['backend_correction'])

    def test_forbidden_model_action_is_refused(self):
        raw = dict(intent='device_control', needs_confirm=False, targets=['gas'],
                   action='open', response='가스를 열었어요.')
        result, log = self.predict(raw, '가스 열어 줘')
        self.assertEqual(result['intent'], 'out_of_scope')
        self.assertEqual(log['guard'], 'banned_action')
        self.assertEqual(json.loads(log['raw_model_output']), raw)
        self.assertNotEqual(result, raw)

    def test_question_is_not_explicit_approval(self):
        raw = dict(intent='confirm', needs_confirm=False, targets=[], action='approve', response='진행할게요.')
        result, log = self.predict(raw, '어?', pending=True)
        self.assertIsNone(result['intent'])
        self.assertEqual(log['guard'], 'approval_not_explicit')

    def test_bad_json_requests_clarification(self):
        engine = api.GuardedRKLLMEngine()
        with tempfile.TemporaryDirectory() as tmp, patch.object(api, 'LOG', Path(tmp) / 'log.jsonl'):
            with patch.object(engine, 'raw', return_value='not json'):
                result = engine.predict('요청', None, False)
        self.assertIsNone(result['intent'])
        self.assertFalse(result['needs_confirm'])


if __name__ == '__main__':
    unittest.main()
