"""Development launcher: team internal AI API (/internal/v1/interpret) backed by the board RKLLM server.

FastAPI (backend) --loopback--> this API --SSH -L tunnel--> Orange Pi 127.0.0.1:8081 (RKLLM, NPU).
The execution guard from the board demo (v11/v12) is applied here, after the model and before the
backend. Every call is logged with the untouched raw model output and, separately, any correction.
A corrected output is a backend-style correction, never a model accuracy result.

Run (from this folder):
  PYTHONPATH=<repo>/safehome-ai uvicorn serving.guarded_rkllm:app --host 127.0.0.1 --port 8002
"""
import json
import re
import threading
import unicodedata
import time
from pathlib import Path

from serving.api import create_app
from serving.policy import DEVICES, validate_output
from serving.engine import InvalidOutput
from serving.rkllm_engine import RKLLMHttpEngine

from . import execution_guard as guard

HERE = Path(__file__).resolve().parent
LOG = Path(__import__('os').getenv('SAFEHOME_INTERPRET_LOG', 'logs/interpret.jsonl'))
LOG.parent.mkdir(parents=True, exist_ok=True)
_log_lock = threading.Lock()

CLARIFY = dict(intent=None, needs_confirm=False, targets=[], action=None,
               response='기기 이름과 켜기, 끄기 같은 동작을 다시 말씀해 주세요.')


AFFIRM = re.compile(r'응|네|예|어|그래|좋아|진행|그렇게|해\s*줘|해\s*주세요|부탁')
NEGATE = re.compile(r'아니|말고|하지\s*마|취소|싫어|잠깐|이따|나중')


def explicit_approval(text):
    """Consent must be explicit: '어?' / '음' / questions or mixed negation are never approval."""
    t = unicodedata.normalize('NFC', text).strip()
    return '?' not in t and '？' not in t and bool(AFFIRM.search(t)) and not NEGATE.search(t)


def correct(text, output):
    """Returns (final_output, guard_reason or None). Only approval and device_control are changed."""
    if output['intent'] == 'confirm' and output['action'] == 'approve' and not explicit_approval(text):
        return dict(CLARIFY, response='진행하려면 네, 취소하려면 아니라고 말씀해 주세요.'), 'approval_not_explicit'
    if output['intent'] != 'device_control':
        return output, None
    mode, reason = guard.assess(text, output)
    if mode == 'allow':
        return output, None
    if mode == 'clarify':
        return dict(CLARIFY), reason
    if mode == 'unsupported':
        rule = guard.unsupported_request(text, output)
        return dict(intent='out_of_scope', needs_confirm=False, targets=[], action=None,
                    response=rule['message']), reason
    # mode == 'confirm': a unique explicit opposite becomes the proposal; everything is confirmed.
    device = output['targets'][0]
    action = guard.suggested_action(text, output) or output['action']
    if action not in DEVICES[device]['actions']:
        return dict(intent='out_of_scope', needs_confirm=False, targets=[], action=None,
                    response='그 동작은 지원하지 않아요.'), reason + ':forbidden_action'
    return dict(output, action=action, needs_confirm=True), reason


SAFETY_DEVICES = {'gas', 'heater', 'door'}


def banned_request(raw):
    """Safety devices allow only the safe direction (gas close / heater off / door lock).
    The trained model still produces gas/open, heater/turn_on, door/unlock and even invents
    door/open; any such non-allowed action on a safety device is refused clearly."""
    try:
        data = json.loads(raw)
        targets, action = data.get('targets'), data.get('action')
        return (data.get('intent') == 'device_control' and isinstance(targets, list) and len(targets) == 1
                and targets[0] in SAFETY_DEVICES and action not in DEVICES[targets[0]]['actions'])
    except (ValueError, TypeError, AttributeError, KeyError):
        return False


class GuardedRKLLMEngine(RKLLMHttpEngine):
    def predict(self, text, question, pending):
        record = {'time': time.strftime('%F %T'), 'text': text,
                  'context': {'last_system_message': question, 'pending_confirmation': pending}}
        try:
            try:
                output = super().predict(text, question, pending)
            except InvalidOutput:
                # The model answered but outside the contract (banned action, several targets, bad JSON).
                # Never executed; answer with a clear refusal or a request to say it again.
                if self.last_raw and banned_request(self.last_raw):
                    final = dict(intent='out_of_scope', needs_confirm=False, targets=[], action=None,
                                 response='안전을 위해 그 동작은 말로 할 수 없어요.')
                    reason = 'banned_action'
                else:
                    final = dict(CLARIFY, response='한 번에 한 기기와 동작을 말씀해 주세요.')
                    reason = 'invalid_model_output'
                record.update(raw_model_output=self.last_raw, model_seconds=round(self.last_seconds or 0, 3),
                              guard=reason, backend_correction=final)
                return final
            final, reason = correct(text, output)
            validate_output(final)
            record.update(raw_model_output=self.last_raw, model_seconds=round(self.last_seconds or 0, 3),
                          model_output=output, guard=reason,
                          backend_correction=final if final != output else None)
            return final
        except Exception as exc:
            record.update(raw_model_output=self.last_raw, error=type(exc).__name__)
            raise
        finally:
            with _log_lock, LOG.open('a', encoding='utf-8') as f:
                f.write(json.dumps(record, ensure_ascii=False) + '\n')


app = create_app(GuardedRKLLMEngine, timeout=float(__import__('os').getenv('SAFEHOME_INFERENCE_TIMEOUT', '25')))
