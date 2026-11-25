"""Concise speech from verified device results; standard library, no model calls.

Keep the board copy in safehome-ai/voice/board/speech_summary.py identical.
"""
NAMES = {'gas': '가스 밸브', 'door': '도어락', 'light': '조명', 'heater': '전열기구',
         'air_conditioner': '에어컨', 'tv': 'TV', 'air_purifier': '공기청정기',
         'curtain': '커튼', 'robot_vacuum': '로봇청소기'}
POWER = ('light', 'heater', 'air_conditioner', 'tv', 'air_purifier')
GOOD = {'applied', 'observed', 'already_satisfied'}
ROBOT = {'cleaning': '청소 중이에요.', 'paused': '잠시 멈춰 있어요.',
         'stopped': '현재 위치에 멈춰 있어요.', 'returning': '충전대로 돌아가고 있어요.',
         'docked': '충전대에서 대기 중이에요.', 'off': '꺼져 있어요.'}
ROBOT_DONE = {'cleaning': '로봇청소기 청소를 시작했어요.', 'paused': '로봇청소기를 일시정지했어요.',
              'stopped': '로봇청소기를 현재 위치에 멈췄어요.', 'returning': '로봇청소기를 충전대로 보내고 있어요.',
              'docked': '로봇청소기가 충전대에 있어요.'}


def batchim(word):
    return '가' <= word[-1] <= '힣' and (ord(word[-1]) - 0xAC00) % 28 != 0


def joined(names):
    if len(names) == 1:
        return names[0]
    return ', '.join(names[:-1]) + ('과 ' if batchim(names[-2]) else '와 ') + names[-1]


def phrase(names, ending, particle='topic'):
    last = names[-1]
    suffix = ('은' if batchim(last) else '는') if particle == 'topic' else ('을' if batchim(last) else '를')
    return joined(names) + suffix + ' ' + ending


def overview(results):
    """Report all nine devices, retaining gas flame, door position and robot mode."""
    by = {r['device_id']: (r.get('state') or {}) if r['status'] == 'observed' else {} for r in results}
    gas, door = by['gas'], by['door']
    parts = []
    # Hazards come before the ordinary state list. Never infer flame from valve position.
    if gas.get('flame') == 'on':
        parts.append('가스 불이 켜져 있어요.')
    if door.get('door_open') == 'open':
        parts.append('현관문이 열려 있어요.')
    position = {'closed': '닫혀', 'open': '열려'}.get(gas.get('position'))
    lock = {'locked': '잠겨 있어요.', 'unlocked': '잠금 해제 상태예요.'}.get(door.get('lock'))
    parts.append(f'가스 밸브는 {position} 있어요.' if position else '가스 밸브 상태를 확인하지 못했어요.')
    if door.get('door_open') == 'closed' and lock:
        parts.append('현관문은 닫혀 있고 ' + lock)
    else:
        parts.append('도어락은 ' + lock if lock else '도어락 상태를 확인하지 못했어요.')
    if gas.get('flame') not in {'on', 'off'}:
        parts.append('가스 불 상태는 확인하지 못했어요.')
    # Position and locking are separate observations, including a closed but unlocked door.
    if door.get('door_open') == 'closed' and not lock:
        parts.append('현관문은 닫혀 있어요.')
    elif door.get('door_open') not in {'open', 'closed'}:
        parts.append('현관문이 닫혔는지는 확인하지 못했어요.')
    for value, ending in [('on', '켜져 있어요.'), ('off', '꺼져 있어요.')]:
        names = [NAMES[d] for d in POWER if by[d].get('power') == value]
        if value == 'off' and by['robot_vacuum'].get('mode') == 'off':
            names.append(NAMES['robot_vacuum'])
        if names:
            parts.append(phrase(names, ending))
    for d in POWER:
        if by[d].get('power') not in {'on', 'off'}:
            parts.append(NAMES[d] + ' 상태를 확인하지 못했어요.')
    curtain = {'open': '열려 있어요.', 'closed': '닫혀 있어요.'}.get(by['curtain'].get('position'))
    parts.append('커튼은 ' + curtain if curtain else '커튼 상태를 확인하지 못했어요.')
    mode = by['robot_vacuum'].get('mode')
    if mode != 'off':
        parts.append('로봇청소기는 ' + ROBOT[mode] if mode in ROBOT else '로봇청소기 상태를 확인하지 못했어요.')
    return ' '.join(parts)


def applied_phrases(results):
    """Group only actions whose resulting state was reported as applied."""
    phrases, power = [], {'on': [], 'off': []}
    for r in results:
        device, state = r['device_id'], r.get('state') or {}
        if device in POWER and state.get('power') in power:
            power[state['power']].append(NAMES[device])
        elif device == 'robot_vacuum' and state.get('mode') == 'off':
            power['off'].append(NAMES[device])
        elif device == 'gas' and state.get('position') == 'closed':
            phrases.append('가스 밸브를 닫았어요.')
        elif device == 'door' and state.get('lock') == 'locked':
            phrases.append('도어락을 잠갔어요.')
        elif device == 'robot_vacuum' and state.get('mode') in ROBOT_DONE:
            phrases.append(ROBOT_DONE[state['mode']])
        elif device == 'curtain' and state.get('position') in {'open', 'closed'}:
            phrases.append('커튼을 ' + ('열었어요.' if state['position'] == 'open' else '닫았어요.'))
        else:
            return None
    for value, names in power.items():
        if names:
            phrases.append(phrase(names, '켰어요.' if value == 'on' else '껐어요.', 'object'))
    return phrases


def settled(result):
    device, state = result['device_id'], result.get('state') or {}
    if device in POWER:
        return state.get('power') == 'off'
    if device == 'gas':
        return state.get('position') == 'closed' and state.get('flame', 'off') == 'off'
    if device == 'door':
        return state.get('lock') == 'locked' and state.get('door_open', 'closed') == 'closed'
    if device == 'curtain':
        return state.get('position') == 'closed'
    return device == 'robot_vacuum' and state.get('mode') == 'off'


def summarize_results(status, results):
    """Return None when existing detailed wording should be retained."""
    if len(results) < 2 or any(r['device_id'] not in NAMES for r in results):
        return None
    if (status in {'succeeded', 'partial_success', 'failed'} and len(results) == 9
            and {r['device_id'] for r in results} == set(NAMES)
            and all(r['status'] != 'applied' for r in results)
            and any(r['status'] == 'observed' for r in results)
            and all(r['status'] in {'observed', 'failed', 'not_executed'} for r in results)):
        return overview(results)
    applied = [r for r in results if r['status'] == 'applied']
    failures = [r for r in results if r['status'] not in GOOD]
    descriptions = applied_phrases(applied)
    alerts = []
    for r in results:
        if r['status'] not in GOOD:
            continue
        state = r.get('state') or {}
        if r['device_id'] == 'gas' and state.get('flame') == 'on':
            alerts.append('가스 불이 켜져 있어요.')
        if r['device_id'] == 'door' and state.get('door_open') == 'open':
            alerts.append('현관문이 열려 있어요.')
    if status == 'succeeded' and alerts and descriptions:
        return ' '.join(dict.fromkeys(alerts + descriptions))
    if (status == 'succeeded' and len(applied) >= 2 and not failures
            and not alerts and descriptions and all(settled(r) for r in applied)):
        return '요청하신 기기를 모두 정리했어요.'
    if status not in {'failed', 'partial_success'} or not failures or descriptions is None:
        return None
    problems, stopped = [], False
    for r in failures:
        code = (r.get('error') or {}).get('code')
        if r['status'] == 'not_executed' and code == 'PREVIOUS_DEVICE_FAILED':
            stopped = True
        elif code == 'DOOR_OPEN':
            problems.insert(0, '현관문이 열려 있어요. 먼저 문을 닫아 주세요.')
        else:
            problems.append(NAMES[r['device_id']] + ' 상태를 확인하지 못했어요.')
    if stopped:
        descriptions = descriptions + ['나머지 작업은 중단했어요.']
    return ' '.join(dict.fromkeys(alerts + problems + descriptions))
