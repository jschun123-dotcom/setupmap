"""국산 공개 작은 모델로 다듬기 묶음 후보에 점수 (#216). 서버(my-server, Apple 실리콘)에서만 돌림.

fogmap 의 다른 모듈을 부르지 않아 이 파일 하나만 서버에 옮겨 돌릴 수 있다. 무거운 라이브러리(mlx-lm)는 main 안에서만 부름.
  uv run --with mlx-lm python kor_judge.py devset.jsonl out.jsonl --model K-intelligence/Midm-2.0-Mini-Instruct
점수: 후보마다 '예/아니오' 물음에 대한 다음 낱말 로짓에서 log P(예) − log P(아니오)(점별 판정).
"""
import argparse
import json
import sys
import time

QUESTION = "이 후보가 위 목적을 이루려는 사람이 실제로 쓸 만한 것인가? '예' 또는 '아니오'로만 답하라."
YES, NO = ("예", "네"), ("아니오", "아니요", "아니")


def entry_key(entry):
    """다듬기 저장소 한 곳의 입력 열쇠(fogmap/judge_compare.py 의 같은 함수와 같은 값). 점수 파일에 남겨 대조에 씀"""
    import hashlib
    body = json.dumps([entry["purpose"], [[c["id"], c["text"]] for c in entry["candidates"]]], ensure_ascii=False)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def kor_prompt(purpose, text):
    return f"목적:\n{purpose}\n\n후보: {text}\n\n{QUESTION}"


def first_ids(encode, words):
    """낱말마다 첫 토큰 번호(겹치면 한 번). encode(글) → 번호 목록(특수 토큰 없이)"""
    out = []
    for w in words:
        ids = encode(w)
        if ids and ids[0] not in out:
            out.append(ids[0])
    return out


def yes_no_score(logprob, yes_ids, no_ids):
    """logprob: 번호 → 로그 확률을 돌려주는 함수. 예 쪽 확률 합과 아니오 쪽 확률 합의 로그 차"""
    import math

    def lse(ids):
        xs = [logprob(i) for i in ids]
        m = max(xs)
        return m + math.log(sum(math.exp(x - m) for x in xs))
    if not yes_ids or not no_ids:
        raise ValueError("예·아니오 토큰을 못 찾음")
    return lse(yes_ids) - lse(no_ids)


def score_entry(entry, score_ids, encode_chat):
    """한 저장소. score_ids(번호 목록) → 예·아니오 점수, encode_chat(글) → 번호 목록(대화 틀 적용)"""
    scores, tokens = {}, 0
    for c in entry["candidates"]:
        ids = encode_chat(kor_prompt(entry["purpose"], c["text"]))
        tokens += len(ids)
        scores[c["id"]] = score_ids(ids)
    return scores, tokens


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("devset")
    ap.add_argument("out")
    ap.add_argument("--model", default="K-intelligence/Midm-2.0-Mini-Instruct")
    a = ap.parse_args(argv)
    import mlx.core as mx
    from mlx_lm import load
    model, tok = load(a.model)
    enc = lambda w: tok.encode(w, add_special_tokens=False)  # noqa: E731
    yes_ids, no_ids = first_ids(enc, YES), first_ids(enc, NO)
    if set(yes_ids) & set(no_ids):
        raise SystemExit("예·아니오 첫 토큰이 겹침")

    def encode_chat(text):
        return tok.apply_chat_template([{"role": "user", "content": text}], add_generation_prompt=True, tokenize=True)

    def score_ids(ids):
        logits = model(mx.array([ids]))[0, -1].astype(mx.float32)
        lp = logits - mx.logsumexp(logits)
        return yes_no_score(lambda i: lp[i].item(), yes_ids, no_ids)

    rows = [json.loads(x) for x in open(a.devset, encoding="utf-8") if x.strip()]
    with open(a.out, "w", encoding="utf-8") as f:
        for e in rows:
            t0 = time.perf_counter()
            scores, tokens = score_entry(e, score_ids, encode_chat)
            f.write(json.dumps({"repo": e["repo"], "key": entry_key(e), "scores": scores, "seconds": round(time.perf_counter() - t0, 3),
                                "tokens_in": tokens, "model": a.model}, ensure_ascii=False) + "\n")
            f.flush()
    print(f"{len(rows)}곳 끝", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
