"""팀원별 Llama 병합 모델 또는 원본+LoRA의 PC 텍스트 테스트. 실제 기기는 실행하지 않는다."""
import os
os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', USE_TF='0', TOKENIZERS_PARALLELISM='false')
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'configs'))
from hello_sini_v7 import SYSTEM_PROMPT, CHAT_TEMPLATE_DATE

def validate_output(output):
    if not isinstance(output, dict) or set(output) != {'intent','needs_confirm','targets','action','response'}:
        raise ValueError('정확히 5필드 JSON이 필요합니다.')
    intent, targets, action = output['intent'], output['targets'], output['action']
    if not isinstance(intent, (str, type(None))) or intent not in {'device_control','device_status','confirm','leave_home','sleep','routine_result','out_of_scope','small_talk',None}:
        raise ValueError('허용되지 않는 intent')
    if type(output['needs_confirm']) is not bool or not isinstance(output['response'], str):
        raise ValueError('필드 타입 오류')
    if not isinstance(targets, list) or any(not isinstance(t,str) or t not in {'light','gas','heater','door'} for t in targets) or len(set(targets)) != len(targets):
        raise ValueError('기기 목록 오류')
    if not isinstance(action, (str, type(None))):
        raise ValueError('action 타입 오류')
    if intent == 'device_control':
        if len(targets) != 1 or (targets[0],action) not in {('light','turn_on'),('light','turn_off'),('gas','close'),('heater','turn_off'),('door','lock')}:
            raise ValueError('허용되지 않는 기기·동작 조합')
    elif intent == 'device_status':
        if len(targets) != 1 or action is not None or output['needs_confirm']:
            raise ValueError('조회 형식 오류')
    elif intent == 'confirm':
        if targets or action not in {'approve','cancel'} or output['needs_confirm']:
            raise ValueError('승인·취소 형식 오류')
    elif intent in {'leave_home','sleep'}:
        if set(targets) != {'gas','heater','light','door'} or action is not None:
            raise ValueError('점검 형식 오류')
    elif intent == 'routine_result':
        if targets or action not in {None,'leave_home','sleep'} or output['needs_confirm']:
            raise ValueError('점검 결과 형식 오류')
    elif targets or action is not None or output['needs_confirm']:
        raise ValueError('비제어 형식 오류')
    return output

def build_messages(text, question=None, pending=False, system_prompt=SYSTEM_PROMPT, input_mode='json'):
    if not isinstance(text, str) or not text.strip():
        raise ValueError('비어 있지 않은 사용자 문장이 필요합니다.')
    if type(pending) is not bool or (question is not None and not isinstance(question, str)):
        raise ValueError('질문은 문자열 또는 null, 확인 대기는 boolean이어야 합니다.')
    if input_mode == 'json':
        content = json.dumps({'text': text, 'context': {
            'last_system_message': question, 'pending_confirmation': pending
        }}, ensure_ascii=False)
    elif input_mode == 'text':
        if question is not None or pending:
            raise ValueError('text 입력 모드는 확인 문맥을 전달하지 않습니다. json 모드를 사용하세요.')
        content = text
    else:
        raise ValueError('input_mode는 json 또는 text여야 합니다.')
    messages = []
    if system_prompt:
        messages.append({'role': 'system', 'content': system_prompt})
    messages.append({'role': 'user', 'content': content})
    return messages


def local_directory(value, label):
    path = Path(value).expanduser().resolve()
    if not path.is_dir():
        raise FileNotFoundError(f'{label} 로컬 폴더가 없습니다: {path}')
    return path


class HelloSiniLocal:
    def __init__(self, model_path, device='auto', adapter_path=None, tokenizer_path=None,
                 prompt_file=None, input_mode='json', date_string=CHAT_TEMPLATE_DATE,
                 max_new_tokens=256, max_length=4096):
        path = local_directory(model_path, '모델')
        if not (path / 'config.json').is_file():
            raise FileNotFoundError(f'모델 config.json이 없습니다: {path}')
        adapter = local_directory(adapter_path, 'LoRA 어댑터') if adapter_path else None
        if adapter and not (adapter / 'adapter_config.json').is_file():
            raise FileNotFoundError(f'어댑터 adapter_config.json이 없습니다: {adapter}')
        if max_new_tokens < 1 or max_length <= max_new_tokens:
            raise ValueError('최대 토큰 수 설정이 잘못되었습니다.')
        self.system_prompt = SYSTEM_PROMPT
        prompt_source = 'configs/hello_sini_v7.py (v7 기본 프롬프트)'
        if prompt_file:
            prompt_path = Path(prompt_file).expanduser().resolve()
            self.system_prompt = prompt_path.read_text(encoding='utf-8')
            prompt_source = str(prompt_path)
        self.input_mode, self.date_string = input_mode, date_string
        self.max_new_tokens, self.max_length = max_new_tokens, max_length
        # Prefer the tokenizer saved with the adapter; otherwise use the base/merged model.
        token_path = local_directory(tokenizer_path, '토크나이저') if tokenizer_path else (
            adapter if adapter and (adapter / 'tokenizer_config.json').is_file() else path
        )
        import torch
        from transformers import AutoTokenizer, AutoModelForCausalLM
        self.torch = torch
        if device == 'auto':
            device = 'cuda' if torch.cuda.is_available() else 'mps' if torch.backends.mps.is_available() else 'cpu'
        if device == 'cuda' and not torch.cuda.is_available():
            raise ValueError('CUDA GPU가 없습니다. --device cpu로 실행하세요.')
        if device == 'mps' and not torch.backends.mps.is_available():
            raise ValueError('MPS를 사용할 수 없습니다. --device cpu로 실행하세요.')
        self.device = device
        dtype = torch.float32 if device == 'cpu' else torch.float16
        print(f'모델: {path}\n어댑터: {adapter or "없음 (전체 모델)"}\n'
              f'토크나이저: {token_path}\n프롬프트: {prompt_source}\n'
              f'입력: {input_mode} · 템플릿 날짜: {date_string}\n'
              f'장치: {device} · 자료형: {dtype} · 추가 학습 없음',
              file=sys.stderr, flush=True)
        self.tokenizer = AutoTokenizer.from_pretrained(token_path, local_files_only=True, trust_remote_code=False)
        eot = self.tokenizer.convert_tokens_to_ids('<|eot_id|>')
        if eot is None or eot == self.tokenizer.unk_token_id or self.tokenizer.convert_ids_to_tokens(eot) != '<|eot_id|>':
            raise ValueError('Llama 3.2 채팅 종료 토큰 <|eot_id|>이 없습니다. 토크나이저를 확인하세요.')
        self.stop_id = eot
        if self.tokenizer.pad_token_id is None:
            self.tokenizer.pad_token = self.tokenizer.eos_token
        self.model = AutoModelForCausalLM.from_pretrained(path, torch_dtype=dtype,
            local_files_only=True, trust_remote_code=False, attn_implementation='sdpa')
        if getattr(self.model.config, 'model_type', None) != 'llama':
            raise ValueError('이 도구는 Llama 계열용입니다. 선택한 모델을 확인하세요.')
        if adapter:
            from peft import PeftModel
            self.model = PeftModel.from_pretrained(self.model, adapter, is_trainable=False,
                                                   local_files_only=True)
        self.model = self.model.to(device).eval()
        self.model.requires_grad_(False)

    def predict(self, text, question=None, pending=False):
        messages = build_messages(text, question, pending, self.system_prompt, self.input_mode)
        prompt = self.tokenizer.apply_chat_template(messages, tokenize=False,
            add_generation_prompt=True, date_string=self.date_string)
        inputs = self.tokenizer(prompt, add_special_tokens=False, return_tensors='pt').to(self.device)
        if inputs['input_ids'].shape[1] + self.max_new_tokens > self.max_length:
            raise ValueError('입력이 너무 깁니다. 잘라서 실행하지 않습니다.')
        with self.torch.inference_mode():
            tokens = self.model.generate(**inputs, max_new_tokens=self.max_new_tokens,
                do_sample=False, num_beams=1, eos_token_id=[self.stop_id],
                pad_token_id=self.tokenizer.pad_token_id, temperature=None, top_p=None, top_k=None)
        raw = self.tokenizer.decode(tokens[0, inputs['input_ids'].shape[1]:], skip_special_tokens=True).strip()
        try:
            output = validate_output(json.loads(raw))
            if output['intent'] == 'confirm' and (not pending or not question):
                raise ValueError('유효한 확인 대기 문맥이 없는 승인·취소')
        except (ValueError, TypeError) as e:
            return {'error': str(e), 'raw_output': raw, 'execution_allowed': False}
        return output
