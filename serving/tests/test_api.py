import threading
import time
import unittest

from fastapi.testclient import TestClient
from serving.api import create_app
from serving.engine import InputTooLong

BODY = {'request_id': 'req-test', 'text': '조명 꺼 줘', 'context': {
    'last_system_message': None, 'pending_confirmation': False}}
OUTPUT = {'intent': 'device_control', 'needs_confirm': False, 'targets': ['light'],
          'action': 'turn_off', 'response': '조명 끄기 요청을 확인했어요.'}


class Engine:
    def predict(self, *args):
        self.args = args
        return OUTPUT.copy()


class APITest(unittest.TestCase):
    def test_envelope_context_and_single_load(self):
        engine, loads = Engine(), []
        def factory():
            loads.append(1)
            return engine
        with TestClient(create_app(factory)) as client:
            self.assertEqual(client.post('/internal/v1/interpret', json=BODY).json(),
                             {'request_id': 'req-test', 'intent_json': OUTPUT})
            followup = {**BODY, 'text': '응', 'context': {
                'last_system_message': '조명을 끌까요?', 'pending_confirmation': True}}
            client.post('/internal/v1/interpret', json=followup)
            self.assertEqual(engine.args, ('응', '조명을 끌까요?', True))
            self.assertEqual(loads, [1])

    def test_invalid_input(self):
        with TestClient(create_app(Engine)) as client:
            for body in ({**BODY, 'text': '  '}, {**BODY, 'extra': 1},
                         {**BODY, 'context': {'last_system_message': None,
                                             'pending_confirmation': 'false'}}):
                self.assertEqual(client.post('/internal/v1/interpret', json=body).status_code, 422)
            self.assertEqual(client.post('/internal/v1/interpret', content='{',
                                         headers={'Content-Type': 'application/json'}).status_code, 400)

    def test_invalid_output_is_not_exposed(self):
        class Bad(Engine):
            def predict(self, *args):
                return {**OUTPUT, 'targets': ['gas'], 'action': 'turn_on'}
        with TestClient(create_app(Bad)) as client:
            response = client.post('/internal/v1/interpret', json=BODY)
            self.assertEqual(response.status_code, 502)
            self.assertNotIn('raw_output', response.text)

    def test_confirmation_without_pending_is_rejected(self):
        class Confirm(Engine):
            def predict(self, *args):
                return {**OUTPUT, 'intent': 'confirm', 'targets': [], 'action': 'approve'}
        with TestClient(create_app(Confirm)) as client:
            self.assertEqual(client.post('/internal/v1/interpret', json=BODY).status_code, 502)

    def test_model_failure_and_token_limit(self):
        for error, status in ((InputTooLong('private input'), 422),
                              (RuntimeError('private model path'), 503)):
            class Broken(Engine):
                def predict(self, *args):
                    raise error
            with TestClient(create_app(Broken)) as client:
                result = client.post('/internal/v1/interpret', json=BODY)
                self.assertEqual(result.status_code, status)
                self.assertNotIn('private', result.text)

    def test_timeout_keeps_model_busy_until_generation_finishes(self):
        release = threading.Event()
        class Slow(Engine):
            def predict(self, *args):
                release.wait(2)
                return OUTPUT.copy()
        with TestClient(create_app(Slow, timeout=.02)) as client:
            try:
                self.assertEqual(client.post('/internal/v1/interpret', json=BODY).status_code, 504)
                self.assertEqual(client.post('/internal/v1/interpret', json=BODY).status_code, 503)
            finally:
                release.set()
            for _ in range(100):
                if not client.get('/health').json()['busy']:
                    break
                time.sleep(.01)
            self.assertFalse(client.get('/health').json()['busy'])


if __name__ == '__main__':
    unittest.main()
