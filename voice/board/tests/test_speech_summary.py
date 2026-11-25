"""Safety and scope checks for concise verified-result speech."""
import unittest

from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from speech_summary import summarize_results
from voice_backend import speech as spoken_text


def record():
    states = {'gas': {'position': 'closed', 'flame': 'off'},
              'door': {'lock': 'locked', 'door_open': 'closed'},
              **{d: {'power': 'off'} for d in ('light', 'heater', 'air_conditioner', 'tv', 'air_purifier')},
              'curtain': {'position': 'closed'}, 'robot_vacuum': {'mode': 'off'}}
    return dict(status='succeeded', message='기존 화면 안내',
                results=[dict(device_id=d, state=s, status='observed', error=None) for d, s in states.items()])


class SpeechSummaryTest(unittest.TestCase):
    def test_overview_covers_nine_without_robot_off_repetition(self):
        data = record(); text = spoken_text(data)
        for name in ['가스 밸브', '현관문', '조명', '전열기구', '에어컨', 'TV', '공기청정기', '커튼', '로봇청소기']:
            self.assertIn(name, text)
        self.assertEqual(text.count('꺼져 있어요.'), 1)
        self.assertIn('현관문은 닫혀 있고 잠겨 있어요.', text)

    def test_flame_and_open_door_warn_first_and_robot_progress_survives(self):
        data = record()
        data['results'][0]['state'] = {'position': 'closed', 'flame': 'on'}
        data['results'][1]['state'] = {'lock': 'unlocked', 'door_open': 'open'}
        data['results'][-1]['state'] = {'mode': 'returning'}
        text = spoken_text(data)
        self.assertTrue(text.startswith('가스 불이 켜져 있어요. 현관문이 열려 있어요.'))
        self.assertIn('잠금 해제', text)
        self.assertIn('충전대로 돌아가고 있어요.', text)
        self.assertNotIn('로봇청소기는 꺼져', text)

    def test_unknown_or_failed_state_is_not_announced_as_off(self):
        data = record()
        device = next(r for r in data['results'] if r['device_id'] == 'air_conditioner')
        device.update(status='failed', error={'code': 'DEVICE_TIMEOUT'})
        data['status'] = 'partial_success'
        text = spoken_text(data)
        self.assertIn('에어컨 상태를 확인하지 못했어요.', text)
        self.assertNotIn('에어컨,', text)
        self.assertIn('로봇청소기', text)

    def test_multi_control_success_is_short_but_one_action_stays_specific(self):
        data = record()
        for r in data['results']:
            if r['device_id'] in {'gas', 'door', 'light', 'heater', 'tv', 'robot_vacuum'}:
                r['status'] = 'applied'
        self.assertEqual(spoken_text(data), '요청하신 기기를 모두 정리했어요.')
        for r in data['results']:
            r['status'] = 'applied' if r['device_id'] == 'tv' else 'observed'
        self.assertEqual(spoken_text(data), 'TV를 껐어요.')

    def test_partial_failure_leads_and_later_stopped_actions_are_not_success(self):
        data = record(); data['status'] = 'partial_success'
        for r in data['results']:
            if r['device_id'] in {'gas', 'heater', 'light'}:
                r['status'] = 'applied'
            elif r['device_id'] == 'door':
                r.update(status='failed', error={'code': 'DEVICE_TIMEOUT'})
            elif r['device_id'] in {'tv', 'robot_vacuum'}:
                r.update(status='not_executed', error={'code': 'PREVIOUS_DEVICE_FAILED'})
        text = spoken_text(data)
        self.assertTrue(text.startswith('도어락 상태를 확인하지 못했어요.'))
        self.assertIn('전열기구', text)
        self.assertIn('조명', text)
        self.assertEqual(text.count('껐어요.'), 1)
        self.assertIn('나머지 작업은 중단했어요.', text)
        self.assertNotIn('모두 정리', text)

    def test_partial_failure_preserves_in_progress_robot_action(self):
        data = dict(status='partial_success', message='x', results=[
            dict(device_id='robot_vacuum', status='applied', state={'mode': 'returning'}, error=None),
            dict(device_id='door', status='failed', state={}, error={'code': 'DEVICE_TIMEOUT'})])
        text = spoken_text(data)
        self.assertTrue(text.startswith('도어락 상태를 확인하지 못했어요.'))
        self.assertIn('충전대로 보내고 있어요.', text)
        self.assertNotIn('모두 정리', text)

    def test_confirmation_is_unchanged_and_expiry_explicitly_does_not_execute(self):
        question = dict(status='awaiting_confirmation', message='가스 밸브 닫기, 조명 끄기 작업을 진행할까요?', results=[])
        self.assertEqual(spoken_text(question), question['message'])
        self.assertEqual(spoken_text(dict(status='expired', message='x', results=[])), '확인 시간이 지나 실행하지 않았어요.')

    def test_turning_on_or_robot_returning_does_not_claim_tidy_up_completed(self):
        data = record()
        for r in data['results']:
            if r['device_id'] in {'light', 'tv'}:
                r['status'] = 'applied'; r['state']['power'] = 'on'
        self.assertIsNone(summarize_results(data['status'], data['results']))
        data['results'][-1].update(status='applied', state={'mode': 'returning'})
        self.assertNotIn('모두 정리', spoken_text(data))


if __name__ == '__main__':
    unittest.main()
