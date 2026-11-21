"""Offline Transformers inference using the runtime policy and five-field contract."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools' / 'local-test'))
from hello_sini_local import build_messages, local_directory
from .policy import validate_output, RUNTIME_PROMPT


class InputTooLong(ValueError):
    pass


class InvalidOutput(ValueError):
    pass


class TransformersEngine:
    def __init__(self):
        # Explicit local paths only. Never download or train on API startup.
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        path = local_directory(os.environ['SAFEHOME_MODEL_PATH'], '모델')
        adapter = os.getenv('SAFEHOME_ADAPTER_PATH')
        adapter = local_directory(adapter, '어댑터') if adapter else None
        token_path = os.getenv('SAFEHOME_TOKENIZER_PATH') or (
            adapter if adapter and (adapter / 'tokenizer_config.json').is_file() else path)
        self.prompt = (Path(os.environ['SAFEHOME_PROMPT_FILE']).expanduser().read_text(encoding='utf-8')
                       if os.getenv('SAFEHOME_PROMPT_FILE') else RUNTIME_PROMPT)
        self.torch = torch
        self.device = os.getenv('SAFEHOME_DEVICE', 'auto')
        if self.device == 'auto':
            self.device = ('cuda' if torch.cuda.is_available() else
                           'mps' if torch.backends.mps.is_available() else 'cpu')
        if self.device not in {'cpu', 'cuda', 'mps'}:
            raise ValueError('SAFEHOME_DEVICE: auto/cpu/cuda/mps')
        self.tokenizer = AutoTokenizer.from_pretrained(token_path, local_files_only=True,
                                                       trust_remote_code=False)
        dtype = torch.float32 if self.device == 'cpu' else torch.float16
        self.model = AutoModelForCausalLM.from_pretrained(
            path, local_files_only=True, trust_remote_code=False, torch_dtype=dtype,
            attn_implementation='sdpa')
        self.kind = self.model.config.model_type
        if self.kind not in {'qwen3', 'llama'}:
            raise ValueError('지원 모델은 Qwen3 또는 Llama입니다.')
        stop = '<|im_end|>' if self.kind == 'qwen3' else '<|eot_id|>'
        self.stop_id = self.tokenizer.convert_tokens_to_ids(stop)
        if self.stop_id is None or self.tokenizer.convert_ids_to_tokens(self.stop_id) != stop:
            raise ValueError('학습 모델의 종료 토큰을 확인하세요.')
        if self.tokenizer.pad_token_id is None:
            self.tokenizer.pad_token = self.tokenizer.eos_token
        if adapter:
            from peft import PeftModel
            self.model = PeftModel.from_pretrained(self.model, adapter, is_trainable=False,
                                                   local_files_only=True)
        self.model = self.model.to(self.device).eval()
        self.model.requires_grad_(False)

    def predict(self, text, question, pending):
        messages = build_messages(text, question, pending, self.prompt)
        template_args = ({'enable_thinking': False} if self.kind == 'qwen3'
                         else {'date_string': '2026-10-07'})
        prompt = self.tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True, **template_args)
        inputs = self.tokenizer(prompt, add_special_tokens=False, return_tensors='pt').to(self.device)
        length = inputs['input_ids'].shape[1]
        if length + 256 > 4096:
            raise InputTooLong('입력이 토큰 한도를 초과했습니다.')
        with self.torch.inference_mode():
            output = self.model.generate(
                **inputs, max_new_tokens=256, do_sample=False, num_beams=1,
                eos_token_id=self.stop_id, pad_token_id=self.tokenizer.pad_token_id,
                temperature=None, top_p=None, top_k=None, use_cache=True)
        ids = output[0, length:].tolist()
        if not ids or ids[-1] != self.stop_id:
            raise InvalidOutput('종료 토큰이 없습니다.')
        raw = self.tokenizer.decode(ids[:-1], skip_special_tokens=False,
                                    clean_up_tokenization_spaces=False).strip()
        try:
            result = validate_output(json.loads(raw))
            if not result['response'].strip() or len(result['response']) > 4000:
                raise ValueError('invalid response')
            if result['intent'] == 'confirm' and (not pending or not question):
                raise ValueError('confirmation without pending question')
            return result
        except (ValueError, TypeError, KeyError) as exc:
            raise InvalidOutput('모델 출력이 규약과 다릅니다.') from exc
