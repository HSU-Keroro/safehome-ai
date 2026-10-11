"""팀원별 Llama 모델을 한 번 로드해 테스트한다. 재학습·기기 실행 없음."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hello_sini_local import HelloSiniLocal

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--text', help='한 문장만 테스트하고 종료')
    p.add_argument('--model', type=Path, required=True, help='로컬 전체 모델 폴더, 또는 LoRA에 연결할 원본 폴더')
    p.add_argument('--adapter', type=Path, help='선택: 학습한 LoRA 어댑터 폴더')
    p.add_argument('--tokenizer', type=Path, help='선택: 학습 때 사용한 토크나이저 폴더')
    p.add_argument('--prompt-file', type=Path, help='학습 때 사용한 system 프롬프트 UTF-8 텍스트. 생략하면 v7 기본값')
    p.add_argument('--input-mode', choices=['json', 'text'], default='json', help='학습 때 user 입력 형식 (기본 json)')
    p.add_argument('--date-string', default='2026-10-07', help='학습 때 chat template 날짜')
    p.add_argument('--max-new-tokens', type=int, default=256)
    p.add_argument('--max-length', type=int, default=4096)
    p.add_argument('--device', choices=['auto','cpu','cuda','mps'], default='auto')
    p.add_argument('--question', default=None)
    p.add_argument('--pending', action='store_true')
    args = p.parse_args()
    engine = HelloSiniLocal(args.model, args.device, adapter_path=args.adapter,
        tokenizer_path=args.tokenizer, prompt_file=args.prompt_file, input_mode=args.input_mode,
        date_string=args.date_string, max_new_tokens=args.max_new_tokens, max_length=args.max_length)
    def respond(text, question, pending):
        result = engine.predict(text, question, pending)
        print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
        return result
    if args.text is not None:
        return 2 if 'error' in respond(args.text, args.question, args.pending) else 0
    question, pending = args.question, args.pending
    print('준비 완료. 문장을 입력하세요. 종료 /quit', flush=True)
    print('문맥 설정: /question 질문 · /pending on 또는 off · /clear (초기화) · /context (현재 문맥)', flush=True)
    print('각 문장은 독립 테스트입니다. 직전 모델 응답을 다음 질문으로 자동 연결하지 않습니다.', flush=True)
    while True:
        try:
            text = input('\n입력> ').strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text == '/quit': break
        if text == '/clear':
            question, pending = None, False
            print('문맥 초기화'); continue
        if text == '/context':
            print(json.dumps({'last_system_message':question,'pending_confirmation':pending},ensure_ascii=False)); continue
        if text.startswith('/question '):
            question = text[len('/question '):].strip() or None
            print('질문 설정. 확인 대기는 /pending on으로 별도 설정하세요.'); continue
        if text.startswith('/pending '):
            setting = text[len('/pending '):].strip()
            if setting not in {'on','off'}: print('/pending on 또는 /pending off를 입력하세요.'); continue
            pending = setting == 'on'
            print(f'확인 대기: {pending}'); continue
        if text.startswith('/'):
            print('알 수 없는 명령입니다.'); continue
        if text:
            try: respond(text, question, pending)
            except ValueError as e: print(f'입력 오류: {e}')
    return 0

if __name__ == '__main__': sys.exit(main())
