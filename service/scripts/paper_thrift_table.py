"""논문 검색을 줄이기 전후에 어떤 물음이 빠지는지 표로 보인다. 인터넷과 DB 에 닿지 않는다.

    cd service && uv run --frozen python scripts/paper_thrift_table.py 기록.json [볼 곳 하나의 물음 수, 처음 값 2]

기록은 {"searches": [{"site": "openalex.org", "label": "자리", "text": "검색어"}, ...]} 를 물은 차례대로 적은 것
(예: backend/tests/fixtures/sources/moon_0.1.11.json). 볼 곳의 경계는 기록에 없어, 같은 자리의 물음을 차례대로 둘씩 볼 곳 하나로 본다.
"""
import datetime
import json
import sys
from itertools import groupby

from fogmap_web.worker import thrift


def rows(searches: list[dict], per_item: int = 2) -> list[tuple[str, str, str]]:
    """(자리, 물음, 어떻게 됐나)."""
    kept, asked, out = {}, [], []
    at = datetime.datetime(2026, 12, 23, tzinfo=datetime.timezone.utc)

    def get(query, count):
        key = frozenset(query.lower().split())
        return ([[f"{sorted(key)}#{n}", "x", 2026, "article"] for n in range(count)], at) if key in kept else None

    papers = [s for s in searches if s["site"] == "openalex.org"]
    slots: dict[str, list[str]] = {}
    for s in papers:
        slots.setdefault(s["label"], []).append(s["text"])
    shown: set[str] = set()
    for label, texts in slots.items():
        items = [texts[i:i + per_item] for i in range(0, len(texts), per_item)]
        used = 0
        for n, item in enumerate(items):
            p = thrift.Papers(asked, shown, thrift.share(used, len(items) - n - 1, per_item), get)
            if p.left == 1:
                item = [q[0][0] for q in thrift.best_first([([t], "") for t in item], "다른 이름", False)]
            for text in item:
                if got := p.reuse(text, label, 5):
                    why = "거의 같음" if got.note.startswith(thrift.NEAR) else "자리의 몫을 다 씀" if got.note.startswith(thrift.FULL) else "저장해 둔 것"
                    out.append((label, text, f"{why} → `{got.query}`의 다음 {len(got.found)}개"))
                    continue
                kept[frozenset(text.lower().split())] = True
                asked.append((text, label))
                used, p.left = used + 1, p.left and p.left - 1
                shown |= {w[0] for w in get(text, thrift.WIDE)[0][:5]}
                out.append((label, text, "물음"))
    return out


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        got = rows(json.load(f)["searches"], int(sys.argv[2]) if len(sys.argv) > 2 else 2)
    print(f"줄이기 전 {len(got)}번, 줄인 뒤 {sum(r[2] == '물음' for r in got)}번\n\n| 자리 | 물음 | 줄인 뒤 |\n|---|---|---|")
    for label, group in groupby(got, key=lambda r: r[0]):
        for _, text, what in group:
            print(f"| {label} | {text} | {what} |")
