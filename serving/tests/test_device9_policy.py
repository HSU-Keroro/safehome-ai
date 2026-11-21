"""Serving contracts only: no model weights or inference accuracy assumptions."""
import unittest
from fastapi.testclient import TestClient
from serving.api import create_app
from serving.policy import DEVICES

BODY = {'request_id': 'policy-test', 'text': '기기 요청', 'context': {
    'last_system_message': None, 'pending_confirmation': False}}


class DevicePolicyTest(unittest.TestCase):
    def call(self, device, action, kind='device_control'):
        class Engine:
            def predict(self, *args):
                return {'intent': kind, 'needs_confirm': False, 'targets': [device],
                        'action': action, 'response': '요청을 해석했어요.'}
        with TestClient(create_app(Engine)) as client:
            return client.post('/internal/v1/interpret', json=BODY)

    def test_every_allowed_control_and_status_uses_internal_envelope(self):
        for device, spec in DEVICES.items():
            for action in spec['actions']:
                with self.subTest(device=device, action=action):
                    response = self.call(device, action)
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertEqual(response.json()['intent_json']['action'], action)
                    self.assertEqual(response.json()['request_id'], BODY['request_id'])
            self.assertEqual(self.call(device, None, 'device_status').status_code, 200)

    def test_risky_or_invalid_outputs_do_not_escape_serving(self):
        for device, action in [('gas', 'open'), ('heater', 'turn_on'), ('door', 'unlock'),
                               ('curtain', 'turn_on'), ('robot_vacuum', 'open')]:
            with self.subTest(device=device, action=action):
                self.assertEqual(self.call(device, action).status_code, 502)
