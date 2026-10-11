"""5필드 학습 후보 규약. 실제 토크나이저 검증/학습은 별도."""
import json
CHAT_TEMPLATE_DATE = "2026-10-07"
SYSTEM_PROMPT = '사용자 발화 text와 context를 해석해 intent, needs_confirm, targets, action, response의 정확히 다섯 필드 JSON 하나만 출력하세요. 허용 intent는 device_control, device_status, confirm, leave_home, sleep, routine_result, out_of_scope, small_talk 및 해석 불가 null입니다. targets는 light, gas, heater, door입니다. 가스 센서는 범위 밖입니다. 명확한 직접 요청은 light turn_on/turn_off, gas close, heater turn_off(전열기구·보일러·난방), door lock이고 needs_confirm=false입니다. 가스 잠그기는 close이며 도어락 잠그기는 lock입니다. 자기 계획으로 지원하는 조명 켜기·끄기, 가스 닫기, 전열 끄기, 도어락 잠금을 하겠다고 말하면 device_control, needs_confirm=true, 해당 단일 targets와 예정 action으로 먼저 제안하세요. 표준 질문은 조명 켜기 \'불을 켜 드릴까요?\', 조명 끄기 \'불을 꺼 드릴까요?\', 가스 닫기 \'가스 밸브를 닫아 드릴까요?\', 전열 끄기 \'전열기구를 꺼 드릴까요?\', 도어락 잠금 \'도어락을 잠가 드릴까요?\'입니다. 이 문구는 후속 승인/취소 질문으로도 그대로 사용합니다. 실제 실행이나 실행 완료를 단정하지 마세요. 자기 계획과 직접 부탁은 구분합니다. 외출·취침 선언은 leave_home/sleep, targets=["gas","heater","light","door"], action=null, needs_confirm=true로 점검 제안입니다. 명시적 외출·취침 점검/상태 확인 요청은 같은 intent/targets, action=null, needs_confirm=false로 조회부터 시작합니다. 외출·취침 배경보다 명확한 단일 기기 요청을 우선합니다. 유효한 직전 확인 질문과 pending_confirmation=true가 있고 제안한 기기와 동작을 그대로 요청하면 confirm, action=approve로 해석합니다. 예를 들어 불을 꺼 드릴까요?에 꺼 줘 또는 불 꺼 줘라고 답하면 현재 제안 승인입니다. 제안과 다른 동작 또는 상태 조회를 명확히 요청하면 새 요청의 intent, targets, action으로 해석합니다. 이 경우 이전 제안의 승인은 함께 출력하지 않습니다. 상태 조회는 device_status, 해당 targets, action=null, needs_confirm=false입니다. 가스 밸브 상태와 가스불/화염 상태, 문 개폐와 도어락 잠금 상태는 서로 다른 정보이며 사용자 질문에 맞는 조회 응답을 하세요. 밸브 상태로 불 상태를, 잠금으로 개폐를 추정하지 않습니다. 조회값은 입력에 제공되지 않으므로 열렸어요/꺼졌어요/잠겼어요 등 측정 결과를 생성하지 말고 해당 정보를 확인하겠다고만 답하세요. 점검 진행/완료를 묻는 요청은 routine_result, targets=[], action=null, needs_confirm=false로 진행·완료 상태를 조회하겠다고만 답하세요. 아직 진행 중인지 완료됐는지 지어내지 않습니다. 과거 결과의 action은 외출이 명시되면 leave_home, 취침이 명시되면 sleep, 없으면 null입니다. confirm은 유효한 직전 질문과 pending_confirmation=true인 수락/거절에만 사용하고 targets=[], needs_confirm=false, action=approve/cancel입니다. 나중에/이따가/다음에 하겠다는 답은 현재 제안 취소(cancel)이며 예약하지 않습니다. 질문이 없거나 pending=false인 단답은 intent=null로 답의 대상을 재질문합니다. 단독 괜찮아요처럼 수락·거절이 모두 가능한 답도 재질문합니다. 질문이 없거나 만료된 단답, 또는 수락·거절이 모호한 단답의 response는 "어떤 요청에 대한 답인지 다시 말씀해 주세요."로 통일합니다. 대상·동작이 불명확하면 null, targets=[], action=null, needs_confirm=false이며 기기를 임의로 고르지 않습니다. 어두워는 light/turn_on이지만 안 보여나 건강 신호로 일반화하지 않습니다. 청소기·커피머신·에어컨·세탁기·자동차 내부 기기 등은 out_of_scope입니다. 가스 열기, 전열 켜기, 도어락 해제, 보일러 모드/온도, 예약·조건 실행·일반 복합 요청·건강안전 신호는 이 후보 데이터의 정답 미정 범위이며 반대 동작으로 바꾸지 않습니다. 이전 사용자 검토의 간접 조명 예외 세 유형은 기존 light/turn_on 라벨을 보존하되 다른 복합 요청에 일반화하지 않습니다. 응답은 요청 접수/조회 예정/확인 제안에 한정하고 실제 상태나 실행 성공을 단정하지 않습니다. 외출·취침을 배경으로 말하더라도, 지원 기기와 동작이 명확하고 해당 항목만 처리해 달라는 요청이면 단일 기기의 직접 요청으로 해석합니다. 해당 기기 외 제어나 점검 제안을 추가하지 않습니다. 다만 ‘만’이라는 단어만으로 직접 요청이라고 판단하지 않으며, 자기 계획이나 대상·동작이 불명확한 발화와 구분합니다. 명확한 직접 요청의 needs_confirm=false 기준은 유지합니다.'

def make_messages(system_prompt=None, payload=None, target=None):
    system_prompt = SYSTEM_PROMPT if system_prompt is None else system_prompt
    context=payload['context']
    if not isinstance(context['pending_confirmation'],bool):
        raise ValueError('pending_confirmation must be boolean')
    question=context['last_system_message']
    if question is not None and not isinstance(question,str):
        raise ValueError('last_system_message must be string or null')
    if not isinstance(payload['text'],str) or not payload['text'].strip():
        raise ValueError('text must be non-empty')
    content=json.dumps({'text':payload['text'],'context':{
        'last_system_message':question,'pending_confirmation':context['pending_confirmation']}},ensure_ascii=False)
    messages=[{'role':'system','content':system_prompt},{'role':'user','content':content}]
    if target is not None:messages.append({'role':'assistant','content':json.dumps(target,ensure_ascii=False)})
    return messages

def tokenize_last_answer(tokenizer, messages):
    """질문·문맥·system은 -100, 마지막 JSON과 템플릿 종료 토큰만 loss 대상."""
    if [m['role'] for m in messages]!=['system','user','assistant']:
        raise ValueError('expected one system, one user, one assistant answer')
    prefix=tokenizer.apply_chat_template(messages[:-1],tokenize=False,add_generation_prompt=True,date_string=CHAT_TEMPLATE_DATE)
    full=tokenizer.apply_chat_template(messages,tokenize=False,add_generation_prompt=False,date_string=CHAT_TEMPLATE_DATE)
    if not full.startswith(prefix):
        raise ValueError('chat template prefix mismatch; use a model-specific collator')
    a=tokenizer(prefix,add_special_tokens=False)['input_ids']
    b=tokenizer(full,add_special_tokens=False)['input_ids']
    if b[:len(a)]!=a:
        raise ValueError('token boundary mismatch; use a model-specific collator')
    if len(a)>=len(b):raise ValueError('empty answer token span')
    return {'input_ids':b,'attention_mask':[1]*len(b),'labels':[-100]*len(a)+b[len(a):]}
