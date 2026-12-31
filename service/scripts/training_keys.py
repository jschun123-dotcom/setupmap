"""학습 자료 화면이 쓰는 '이어진 것의 열쇠'를 만든다 (이슈 #582). 이름과 글은 내지 않고 해시만.

    uv run python scripts/training_keys.py <자료 판 폴더>     # 자료 판이 바뀔 때마다. 나온 파일을 커밋

시험 묶음(devset.jsonl)은 열지 않는다. 그 저장소는 제외 목록(exclude_ids.json)에, 지문은 MANIFEST.json 에 있다.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
from fogmap_web.modules.m18_training import rules

OUT = ROOT / "backend/src/fogmap_web/modules/m18_training/exam_keys.json"


def build(folder: Path) -> dict:
    man = json.loads((folder / "MANIFEST.json").read_text(encoding="utf-8"))
    ids = {i for s in json.loads((folder / "exclude_ids.json").read_text(encoding="utf-8"))["sources"].values() for i in s["ids"]}
    pairs = [json.loads(x) for x in (folder / "pairs.jsonl").read_text(encoding="utf-8").splitlines()]

    def repo(name):
        """화면이 올린 주소를 바꾸는 것과 같은 함수로. 바꾸지 못하는 이름이 있으면 그 저장소는 막지 못하므로 멈춘다."""
        found = rules.repo_of(f"https://github.com/{name}")
        if found is None:
            raise SystemExit("저장소의 꼴이 아닌 이름이 제외 목록이나 학습 쌍에 있음")
        return found
    repos = {repo(i) for i in ids if "://" not in i}

    def keys(kind, names):
        return sorted({rules.key(kind, n) for n in names})
    return {"base_version": man["data_hash"][:8], "exam_sha": man["files"]["devset.jsonl"]["sha256"], "before": man["before"],
            "exam": {"repos": keys("repo", repos), "owners": keys("owner", (r.split("/")[0] for r in repos)), "urls": keys("url", (rules.bare_url(i) for i in ids if "://" in i))},
            "base": {"repos": keys("repo", {repo(n) for n in {r["repo"] for r in pairs}}), "purposes": keys("goal", (rules.flat(r["purpose"]) for r in pairs))}}


if __name__ == "__main__":
    made = build(Path(sys.argv[1]))
    OUT.write_text(json.dumps(made) + "\n", encoding="utf-8", newline="\n")
    print(made["base_version"], {f"{a} {b}": len(v) for a in ("exam", "base") for b, v in made[a].items()})
