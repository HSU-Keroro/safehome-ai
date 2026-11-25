"""다운로드한 Llama 원본을 Mac에서 시험한다. 학습 및 기기 제어는 하지 않는다."""

import argparse
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

MODEL_ID = "meta-llama/Llama-3.2-1B-Instruct"
REVISION = "9213176726f574b556790deb65791e0c5aa438b6"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt", help="한 문장만 시험하고 종료")
    parser.add_argument("--device", choices=("auto", "mps", "cpu"), default="auto")
    args = parser.parse_args()
    device = args.device
    if device == "auto":
        device = "mps" if torch.backends.mps.is_available() else "cpu"
    if device == "mps" and not torch.backends.mps.is_available():
        raise SystemExit("맥 GPU(MPS)가 감지되지 않습니다.")
    print(f"모델: {MODEL_ID}\n실행 장치: {device}", flush=True)
    tokenizer = AutoTokenizer.from_pretrained(
        MODEL_ID, revision=REVISION, local_files_only=True
    )
    model = AutoModelForCausalLM.from_pretrained(
        MODEL_ID, revision=REVISION, local_files_only=True,
        dtype=torch.float16 if device == "mps" else torch.float32,
        attn_implementation="eager",
    ).to(device).eval()

    def respond(text):
        messages = [
            {"role": "system", "content": "한국어로 짧고 명확하게 답하세요. 실제 기기를 제어할 수 없으며, 실행했다고 주장하지 마세요."},
            {"role": "user", "content": text},
        ]
        inputs = tokenizer.apply_chat_template(
            messages, tokenize=True, add_generation_prompt=True,
            return_dict=True, return_tensors="pt",
        ).to(device)
        with torch.inference_mode():
            output = model.generate(
                **inputs, max_new_tokens=128, do_sample=False,
                pad_token_id=tokenizer.eos_token_id,
            )
        print("응답>", tokenizer.decode(
            output[0, inputs["input_ids"].shape[-1]:], skip_special_tokens=True
        ), flush=True)

    if args.prompt:
        respond(args.prompt)
        return
    print("준비 완료. 문장을 입력하세요. 종료: /quit (매번 새로운 대화입니다.)", flush=True)
    while True:
        try:
            text = input("\n입력> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text == "/quit":
            break
        if text:
            respond(text)


if __name__ == "__main__":
    main()
