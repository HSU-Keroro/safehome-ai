"""Voice dialogue over the shared team backend (same request/confirmation/result flow as the app).

No model inference, policy decision or device execution happens here:
  text -> POST /api/v1/requests (or the confirmation endpoint for an explicit 응/아니)
       -> poll GET /api/v1/requests/{id} -> speech built only from the backend's verified result.
Standard library only, so the same file runs on the board and in local tests.
"""
import json
import os
import time
import urllib.error
import urllib.request
import uuid

from dialogue_policy import confirmation
from direct_commands import parse_direct
from speech_summary import summarize_results

BUSY = {'accepted', 'interpreting', 'checking', 'executing'}
GOOD = {'applied', 'observed', 'already_satisfied'}
OBJ = {'light': '조명을', 'gas': '가스 밸브를', 'heater': '전열기구를', 'door': '도어락을',
       'air_conditioner': '에어컨을', 'tv': 'TV를', 'air_purifier': '공기청정기를', 'curtain': '커튼을',
       'robot_vacuum': '로봇청소기를'}
TOPIC = {'light': '조명은', 'gas': '가스 밸브는', 'heater': '전열기구는', 'door': '도어락은',
         'air_conditioner': '에어컨은', 'tv': 'TV는', 'air_purifier': '공기청정기는', 'curtain': '커튼은',
         'robot_vacuum': '로봇청소기는'}
SUBJ = {'light': '조명', 'gas': '가스 밸브', 'heater': '전열기구', 'door': '도어락', 'air_conditioner': '에어컨',
        'tv': 'TV', 'air_purifier': '공기청정기', 'curtain': '커튼', 'robot_vacuum': '로봇청소기'}
FIELD = {'light': 'power', 'gas': 'position', 'heater': 'power', 'door': 'lock', 'air_conditioner': 'power',
         'tv': 'power', 'air_purifier': 'power', 'curtain': 'position', 'robot_vacuum': 'mode'}
# Applied result -> what was done. The backend only reports "applied" after the goal state is observed.
DONE = {('power', 'on'): '켰어요.', ('power', 'off'): '껐어요.', ('position', 'open'): '열었어요.',
        ('position', 'closed'): '닫았어요.', ('lock', 'locked'): '잠갔어요.'}
VACUUM_DONE = {'cleaning': '로봇청소기 청소를 시작했어요.', 'paused': '로봇청소기를 일시정지했어요.',
               'stopped': '로봇청소기를 현재 위치에 멈췄어요.', 'off': '로봇청소기 전원을 껐어요.',
               'returning': '로봇청소기를 충전대로 보내고 있어요.', 'docked': '로봇청소기가 충전대에 있어요.'}
LABEL = {('power', 'on'): '켜져 있어요.', ('power', 'off'): '꺼져 있어요.', ('position', 'open'): '열려 있어요.',
         ('position', 'closed'): '닫혀 있어요.', ('lock', 'locked'): '잠겨 있어요.',
         ('lock', 'unlocked'): '잠금 해제 상태예요.', ('mode', 'cleaning'): '청소 중이에요.',
         ('mode', 'paused'): '잠시 멈춰 있어요.', ('mode', 'stopped'): '현재 위치에 멈춰 있어요.',
         ('mode', 'off'): '꺼져 있어요.', ('mode', 'returning'): '충전대로 돌아가고 있어요.',
         ('mode', 'docked'): '충전대에서 대기 중이에요.'}
NOT_UNDERSTOOD = '지금은 말씀을 확인하지 못했어요. 잠시 후 다시 말씀해 주세요.'


class Api:
    def __init__(self, base=None, session=None, timeout=10):
        self.base = (base or os.getenv('SAFEHOME_API_URL', 'http://127.0.0.1:18000')).rstrip('/')
        self.session = session or os.getenv('SAFEHOME_SESSION')  # None = same default scope as the app
        self.timeout = timeout

    def call(self, method, path, body=None, key=None):
        headers = {'Content-Type': 'application/json'}
        if self.session:
            headers['X-Safehome-Session'] = self.session
        if key:
            headers['Idempotency-Key'] = key
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode()
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.load(e)
            except ValueError:
                return e.code, {}

    def get(self, request_id):
        return self.call('GET', '/api/v1/requests/' + request_id)[1]


def _state_phrase(result):
    device, state = result['device_id'], result.get('state') or {}
    value = state.get(FIELD[device], 'unknown')
    parts = []
    if device == 'door' and state.get('door_open') == 'open':
        parts.append('현관문이 열려 있어요.')
    parts.append(TOPIC[device] + ' ' + LABEL.get((FIELD[device], value), '상태를 확인하지 못했어요.'))
    if device == 'gas' and state.get('flame') == 'on':
        parts.append('가스 불이 켜져 있어요.')
    return ' '.join(parts)


def _problem(result):
    error = result.get('error') or {}
    if error.get('code') == 'DOOR_OPEN':
        return '현관문이 열려 있어요. 먼저 문을 닫아 주세요.'
    if result['status'] == 'not_executed' and error.get('code') == 'PREVIOUS_DEVICE_FAILED':
        return None
    return SUBJ[result['device_id']] + ' 상태를 확인하지 못했어요.'


def _done(result):
    device, state = result['device_id'], result.get('state') or {}
    value = state.get(FIELD[device])
    if device == 'robot_vacuum':
        return VACUUM_DONE.get(value)
    tail = DONE.get((FIELD[device], value))
    return OBJ[device] + ' ' + tail if tail else None


def clean(message):
    """Backend wording meant for the app screen ("기기별 결과를 확인해 주세요") is not read aloud."""
    for part in ('시뮬레이터에서 ', '기기 보고 기준으로 ', ' 기기별 결과를 확인해 주세요.', '기기별 결과를 확인해 주세요.'):
        message = message.replace(part, '')
    return message.strip()


ASK_AGAIN = '진행하려면 네, 취소하려면 아니라고 말씀해 주세요.'


def speech(record):
    """Speech from the verified backend result only. Never from the model's own response."""
    status, results = record['status'], record.get('results') or []
    if record.get('message', '').startswith('최근 점검 기록'):
        return clean(record['message'])
    if status == 'awaiting_confirmation':
        return record['message']
    if status == 'expired':
        return '확인 시간이 지나 실행하지 않았어요.'
    if status == 'cancelled':
        return '취소했어요. 기기 상태는 그대로예요.'
    if status in {'needs_clarification', 'rejected'}:
        return record['message']
    if not results:
        if status == 'failed':
            code = (record.get('error') or {}).get('code', '')
            return NOT_UNDERSTOOD if code.startswith('MODEL_') else record['message']
        return record['message']
    summary = summarize_results(status, results)
    if summary is not None:
        return summary
    applied = [_done(r) for r in results if r['status'] == 'applied']
    problems = [p for p in (_problem(r) for r in results if r['status'] not in GOOD) if p]
    if len(results) == 1 and not problems:
        r = results[0]
        if r['status'] == 'applied':
            return applied[0] or _state_phrase(r)
        prefix = '이미 ' if r['status'] == 'already_satisfied' else ''
        phrase = _state_phrase(r)
        return phrase.replace(TOPIC[r['device_id']] + ' ', TOPIC[r['device_id']] + ' ' + prefix, 1)
    parts = [p for p in applied if p]
    if not applied and not problems:
        parts.append('지금 바꿀 기기는 없어요.')
    return ' '.join(parts + problems) or record['message']


class Dialogue:
    def __init__(self, api, poll=0.5, limit=45):
        self.api, self.poll, self.limit = api, poll, limit
        self.pending = None  # request_id of this speaker's live confirmation question

    def follow(self, request_id, trace):
        deadline = time.monotonic() + self.limit
        for _ in range(3):  # follow at most two backend hand-offs (confirm relay / re-asked child)
            while True:
                record = self.api.get(request_id)
                if record.get('status') not in BUSY or time.monotonic() > deadline:
                    break
                time.sleep(self.poll)
            trace.append({k: record.get(k) for k in ('request_id', 'status', 'message', 'related_request_id', 'error')})
            related = record.get('related_request_id')
            relay = record.get('status') == 'succeeded' and not record.get('results') and related
            reasked = record.get('status') == 'cancelled' and related and '새 확인 질문' in record.get('message', '')
            if not (relay or reasked):
                return record
            request_id = related
        return record

    def poll_pending(self):
        """Read app decisions for this speaker's question, without submitting a new request."""
        if not self.pending:
            return None
        request_id = self.pending
        try:
            record = self.api.get(request_id)
            status = record.get('status')
            if status == 'awaiting_confirmation' or status in BUSY:
                return None
            if status not in {'succeeded', 'partial_success', 'failed', 'cancelled', 'expired',
                              'rejected', 'needs_clarification'}:
                return None
            trace = [{k: record.get(k) for k in ('request_id', 'status', 'message', 'related_request_id', 'error')}]
            related = record.get('related_request_id')
            if status == 'cancelled' and related and '새 확인 질문' in record.get('message', ''):
                record = self.follow(related, trace)
            self.pending = record['request_id'] if record.get('status') == 'awaiting_confirmation' else None
            return speech(record), dict(route='app_confirmation_update', trace=trace, final=record)
        except (OSError, ValueError, KeyError):
            # Retry later on a temporary connection problem; never announce a guessed outcome.
            return None

    def handle(self, text):
        """Returns (spoken_text, log_record)."""
        trace, log = [], {'text': text}
        try:
            if self.pending:
                current = self.api.get(self.pending)
                if current.get('status') != 'awaiting_confirmation':
                    self.pending = None
            decision = confirmation(text, None) if self.pending else None
            if decision:
                log['route'] = 'confirmation_' + decision
                code, body = self.api.call('POST', f'/api/v1/requests/{self.pending}/confirmation',
                                           {'decision': decision})
                log['confirmation_http'] = code
                request_id, self.pending = self.pending, None
                if code not in (200, 202):  # cancel answers 200, approve 202
                    return (body.get('error') or {}).get('message', NOT_UNDERSTOOD), dict(log, trace=trace)
            else:
                direct = parse_direct(text)
                if direct:
                    log['route'] = 'direct_device_request'
                    action = 'get_state' if direct['intent'] == 'device_status' else direct['action']
                    body = {'input': {'type': 'device', 'device_id': direct['targets'][0], 'action': action}}
                else:
                    log['route'] = 'text_request'
                    body = {'input': {'type': 'text', 'text': text}}
                    if self.pending:
                        body['reply_to_request_id'] = self.pending
                code, accepted = self.api.call('POST', '/api/v1/requests', body, key=str(uuid.uuid4()))
                if code == 409 and body.get('reply_to_request_id'):
                    body.pop('reply_to_request_id')
                    code, accepted = self.api.call('POST', '/api/v1/requests', body, key=str(uuid.uuid4()))
                log.update(request=body, accept_http=code)
                if code != 202:
                    return (accepted.get('error') or {}).get('message', NOT_UNDERSTOOD), dict(log, trace=trace)
                request_id = accepted['request_id']
            parent = self.pending if log['route'] == 'text_request' else None
            self.pending = None
            record = self.follow(request_id, trace)
            say = speech(record)
            if record.get('status') == 'awaiting_confirmation':
                self.pending = record['request_id']
            elif parent and self.api.get(parent).get('status') == 'awaiting_confirmation':
                # The reply was not a clear answer and the question is still open: keep it and ask again.
                self.pending = parent
                if record.get('status') == 'needs_clarification':
                    say = ASK_AGAIN
            return say, dict(log, trace=trace, final=record)
        except (OSError, ValueError, KeyError) as exc:
            log['error'] = f'{type(exc).__name__}: {exc}'
            return '요청을 처리하지 못했어요. 잠시 후 다시 말씀해 주세요.', dict(log, trace=trace)
