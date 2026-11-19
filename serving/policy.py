"""Runtime policy only; historical training prompts and evaluation remain unchanged."""
import json
from pathlib import Path

POLICY = json.loads(Path(__file__).with_name("device-policy.json").read_text())
DEVICES = POLICY["devices"]
ROUTINE_TARGETS = set(POLICY["model_routine_targets"])

def validate_output(output):
    if not isinstance(output, dict) or set(output) != {"intent", "needs_confirm", "targets", "action", "response"}:
        raise ValueError("정확히 5필드 JSON이 필요합니다.")
    kind, targets, action = output["intent"], output["targets"], output["action"]
    if type(output["needs_confirm"]) is not bool or not isinstance(output["response"], str) or not output["response"].strip() or len(output["response"]) > 4000:
        raise ValueError("필드 타입 오류")
    if not isinstance(targets, list) or any(not isinstance(d, str) or d not in DEVICES for d in targets) or len(set(targets)) != len(targets):
        raise ValueError("기기 목록 오류")
    if not isinstance(action, (str, type(None))) or not isinstance(kind, (str, type(None))):
        raise ValueError("intent/action 타입 오류")
    if kind == "device_control":
        valid = len(targets) == 1 and action in DEVICES[targets[0]]["actions"]
    elif kind == "device_status":
        valid = len(targets) == 1 and action is None and not output["needs_confirm"]
    elif kind in {"leave_home", "sleep"}:
        valid = set(targets) == ROUTINE_TARGETS and action is None
    elif kind == "confirm":
        valid = not targets and action in {"approve", "cancel"} and not output["needs_confirm"]
    elif kind == "routine_result":
        valid = not targets and action in {None, "leave_home", "sleep"} and not output["needs_confirm"]
    elif kind in {None, "out_of_scope", "small_talk"}:
        valid = not targets and action is None and not output["needs_confirm"]
    else:
        valid = False
    if not valid:
        raise ValueError("허용되지 않는 기기·동작 또는 의도 조합")
    return output

# Based on the existing nine-device prompt, with only the approved safety restrictions changed.
RUNTIME_PROMPT = Path(__file__).with_name("runtime-system-prompt.txt").read_text()
