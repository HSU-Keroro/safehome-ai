"""Mac에서 공식 Qwen3.5-2B의 텍스트 응답을 확인하는 수동 시험 도구."""

import torch
from transformers import AutoModelForImageTextToText, AutoTokenizer


MODEL_ID = "Qwen/Qwen3.5-2B"
REVISION = "15852e8c16360a2fea060d615a32b45270f8a8fc"


def main():
    if not torch.backends.mps.is_available():
        raise SystemExit("맥 GPU(MPS)를 사용할 수 없습니다. PyTorch 설치를 확인하세요.")

    print(f"모델: {MODEL_ID}\n최초 실행 시 모델 파일을 다운로드합니다.", flush=True)
    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, revision=REVISION)
    model = AutoModelForImageTextToText.from_pretrained(
        MODEL_ID,
        revision=REVISION,
        dtype=torch.bfloat16,
        attn_implementation="eager",
    ).to("mps").eval()
    print("준비 완료. 문장을 입력하세요. 종료: /quit (매번 새로운 대화입니다.)", flush=True)

    while True:
        try:
            text = input("\n입력> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text == "/quit":
            break
        if not text:
            continue

        messages = [
            {"role": "system", "content": "한국어로 짧고 명확하게 답하세요."},
            {"role": "user", "content": text},
        ]
        inputs = tokenizer.apply_chat_template(
            messages,
            tokenize=True,
            add_generation_prompt=True,
            enable_thinking=False,
            return_dict=True,
            return_tensors="pt",
        ).to("mps")
        with torch.inference_mode():
            outputs = model.generate(
                **inputs,
                max_new_tokens=256,
                do_sample=False,
                pad_token_id=tokenizer.eos_token_id,
            )
        generated = outputs[0, inputs["input_ids"].shape[-1]:]
        print("응답>", tokenizer.decode(generated, skip_special_tokens=True))


if __name__ == "__main__":
    main()
