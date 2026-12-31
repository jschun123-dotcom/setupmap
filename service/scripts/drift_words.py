"""드리프트 관제가 쓰는 '가르친 낱말'의 목록을 만든다 (이슈 #635). 낱말은 해시로만 담는다.

    uv run python scripts/drift_words.py <자료 판 폴더> <그 모델의 card.json>     # 모델이 바뀔 때마다 서버에서. 나온 파일을 커밋

모델이 배운 그 pairs.jsonl 인지 card 의 sha256 으로 확인하고, 모델의 판과 자료의 판을 함께 적는다. 현행 판이 이 둘과 같을 때만 쓰인다.
pairs.jsonl 만 연다. 시험 묶음은 열지 않는다.
words: 저장소 열에 하나를 떼어 놓은 나머지의 낱말. rate: 떼어 둔 것의 낱말 가운데 words 에 없는 비율.
요즘 비율도 같은 words 로 센다. 떼어 둔 것의 낱말까지 목록에 넣으면 같은 이름을 다시 물어도 비율이 0 이 되어 견줄 수 없다.
"""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
from fogmap_web.modules.m05_judging import drift

OUT = ROOT / "backend/src/fogmap_web/modules/m05_judging/drift_words.json"


def apart(row: dict) -> bool:
    return int(hashlib.sha256(row["repo"].encode()).hexdigest(), 16) % 10 == 0


def build(pairs: list[dict]) -> dict:
    known = {w for r in pairs if not apart(r) for w in drift.words_of(r["candidate"])}
    held = [w for r in pairs if apart(r) for w in drift.words_of(r["candidate"])]
    if not known or not held:
        raise SystemExit("학습 쌍이 모자라 비율을 잴 수 없음")
    return {"rate": round(sum(w not in known for w in held) / len(held), 4), "words": sorted(map(drift.word_key, known))}


def of_model(raw: bytes, card: dict) -> dict:
    if hashlib.sha256(raw).hexdigest() != card["pairs_sha"]:
        raise SystemExit("이 모델이 배운 학습 쌍이 아님")
    return {"model_version": card["model_version"], "data_hash": card["data_hash"], **build([json.loads(x) for x in raw.decode("utf-8").splitlines()])}


if __name__ == "__main__":
    made = of_model((Path(sys.argv[1]) / "pairs.jsonl").read_bytes(), json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(made) + "\n", encoding="utf-8", newline="\n")
    print("낱말", len(made["words"]), "학습 때 비율", made["rate"])
