"""Portable virtual-home routine planner. No model, network, GPIO, or implicit execution.

Copied with device-policy.json into the Pi/3D bridge package, so both runtimes
read the same inspection inventory and action goals as the app backend.
"""
import json
from pathlib import Path

POLICY = json.loads(Path(__file__).with_name('device-policy.json').read_text())
DEVICES = POLICY['devices']
KEYS = POLICY['inspection_devices']


def state_key(state):
    return {'devices': {key: state['devices'][key] for key in KEYS},
            'gas_flame': state['gas_flame'], 'door_open': state['door_open']}


def describe(state):
    labels = {'on': '켜짐', 'off': '꺼짐', 'open': '열림', 'closed': '닫힘',
              'locked': '잠김', 'unlocked': '잠금 해제', 'cleaning': '청소 중',
              'paused': '일시정지', 'stopped': '현재 위치 정지', 'returning': '충전대 복귀 중',
              'docked': '충전대 대기'}
    return ', '.join(DEVICES[key]['label'] + ' ' + labels.get(state['devices'][key], '확인 안 됨')
                     for key in KEYS) + '.'


def plan(state, routine):
    if routine not in POLICY['routines']:
        raise ValueError('지원하지 않는 루틴')
    actions, verbs = [], []
    warning = '현관문이 열려 있어요. 먼저 닫아 주세요.' if state['door_open'] == 'open' else ''
    for key, action in POLICY['routines'][routine].items():
        goal = DEVICES[key]['actions'][action]
        needed = state['devices'][key] != goal or (key == 'gas' and state['gas_flame'] == 'on')
        if not needed or (key == 'door' and state['door_open'] != 'closed'):
            continue
        actions.append({'target': key, 'action': action})
        verbs.append(DEVICES[key]['label'] + ' ' + {'turn_off': '끄기', 'close': '닫기', 'lock': '잠그기'}[action])
    preserved = [DEVICES[key]['label'] for key in KEYS if key not in POLICY['routines'][routine]]
    keep = ', '.join(preserved) + '은 그대로 둘게요.'
    question = ' '.join(filter(None, [warning, keep,
        ', '.join(verbs) + ' 작업을 진행할까요?' if actions else '현재 정책에서 변경할 항목은 없어요.',
        '현재 상태: ' + describe(state)]))
    return {'kind': 'routine_cleanup', 'routine': routine, 'actions': actions,
            'expected': state_key(state), 'question': question, 'warning': warning}


def apply(state, proposal):
    if state_key(state) != proposal['expected']:
        raise ValueError('점검 후 상태가 바뀌었습니다. 다시 점검해 주세요.')
    if proposal['actions'] != plan(state, proposal['routine'])['actions']:
        raise ValueError('정리 계획이 현재 정책과 다릅니다.')
    result = state_key(state)
    changed = []
    for item in proposal['actions']:
        key, action = item['target'], item['action']
        result['devices'][key] = DEVICES[key]['actions'][action]
        if key == 'gas':
            result['gas_flame'] = 'off'
        changed.append(DEVICES[key]['label'])
    message = (', '.join(changed) + ' 작업 결과를 확인했어요. ' if changed else '') + describe(result)
    return result, message + proposal.get('warning', '')
