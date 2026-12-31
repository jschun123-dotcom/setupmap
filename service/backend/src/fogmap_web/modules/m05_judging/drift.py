"""드리프트 관제 (M05, 이슈 #635): 학습 때 낸 답의 비율과 최근 7일에 실제로 낸 답의 비율을 견준다.

목적 글과 후보 이름은 적지 않는다. 날마다 답의 수, 글자 수, 낱말 수만 더한다.
여기서는 읽고 셀 뿐이다. 상태가 '위험'이어도 학습이나 배포를 시작하지 않는다.
"""
import hashlib
import json
import math
import re
from datetime import date, datetime, timedelta, timezone
from functools import cache
from pathlib import Path
from typing import Literal

from ...db import Db, now
from .second import verdict

DAYS = 7
LEAST = 100  # 답이 이보다 적으면 '아직 모름'. 현행 0.1.7 의 기준 비율에서 우연히 0.1 을 넘는 일이 100개에 1.5%, 200개에 0.02%
WARN, DANGER = 0.1, 0.25  # 수업의 출발값 그대로
FLOOR = 0.001  # 0 인 비율을 받침
UNSURE = (0.4, 0.6)  # 어느 쪽이든 확률이 0.6 이 안 되는 답
ANSWERS = ("use", "unclear", "irrelevant")
COUNTS = ("requests", "use_count", "unclear_count", "irrelevant_count", "unsure_count", "purpose_chars", "name_chars", "words", "new_words")
PRACTICE_FOR = timedelta(minutes=30)  # 시험용 요청으로 본 모습을 보이는 동안
BINS = 20  # 확신도를 0.05 씩 나눈 칸. judge/evaluate.py 와 같음(시험이 견줌)
KST = timezone(timedelta(hours=9))
HERE = Path(__file__).parent
MEASURED = "이 모델이 학습 자료에 낸 답"
State = Literal["normal", "warning", "danger", "unknown"]


def psi(train: dict[str, float], recent: dict[str, float]) -> float:
    total = 0.0
    for k in train.keys() | recent.keys():
        a, b = max(train.get(k, 0), FLOOR), max(recent.get(k, 0), FLOOR)
        total += (b - a) * math.log(b / a)
    return total


def state_of(value: float) -> State:
    return "normal" if value < WARN else "warning" if value < DANGER else "danger"


# --- 적기 -------------------------------------------------------------------

def word_key(word: str) -> str:
    return hashlib.sha256(f"word:{word}".encode()).hexdigest()[:12]


def words_of(name: str) -> set[str]:
    """후보 이름의 낱말. 주소와 숫자뿐인 것은 뺀다. scripts/drift_words.py 도 이것을 쓴다."""
    plain = re.sub(r"https?://\S+", " ", name).lower()
    return {w for w in re.findall(r"[^\W_]+", plain) if len(w) > 1 and not w.isdigit()}


@cache
def word_list() -> dict | None:
    """scripts/drift_words.py 가 만든 목록. 아직 만들지 않았으면 None."""
    path = HERE / "drift_words.json"
    if not path.exists():
        return None
    told = json.loads(path.read_text(encoding="utf-8"))
    return told | {"words": frozenset(told["words"])}


def _made_of(db: Db, version_id: int) -> tuple[str, str] | None:
    """그 판의 (모델의 판, 학습 자료의 판). 기준과 낱말 목록은 이 둘이 모두 같을 때만 쓴다."""
    row = db.one("SELECT model_version, data_hash FROM release_record WHERE engine_version_id = %s ORDER BY release_id DESC LIMIT 1", version_id)
    return (row["model_version"], row["data_hash"]) if row and row["model_version"] else None


def model_of(db: Db, version_id: int) -> str | None:
    """그 판이 답에 적어 보내는 모델의 판"""
    made_of = _made_of(db, version_id)
    return made_of and made_of[0]


def _same(told: dict, made_of: tuple[str, str] | None) -> bool:
    return made_of is not None and (told.get("model_version"), told.get("data_hash")) == made_of


def taught_words(db: Db, version_id: int) -> dict | None:
    """이 판의 학습 자료에서 만든 낱말 목록(해시)과, 떼어 둔 학습 자료를 그 목록으로 잰 '처음 보는 낱말'의 비율. 다른 판의 목록이면 None."""
    told = word_list()
    return told if told and _same(told, _made_of(db, version_id)) else None


def today() -> str:
    return now().astimezone(KST).date().isoformat()


def add(db: Db, version_id: int, purpose: str, names: list[str], confidences: list[float]) -> None:
    """요청 하나의 답을 그날의 수에 더한다."""
    said = [(v[0] if (v := verdict(c)) else "unclear") for c in confidences]
    taught, words = taught_words(db, version_id), [w for n in names for w in words_of(n)]
    values = (1, *(said.count(a) for a in ANSWERS), sum(UNSURE[0] < c < UNSURE[1] for c in confidences),
              len(purpose), sum(map(len, names)), len(words) if taught else 0,
              sum(word_key(w) not in taught["words"] for w in words) if taught else 0)
    clash = "ON DUPLICATE KEY UPDATE" if db.kind == "mariadb" else "ON CONFLICT (answered_on, engine_version_id) DO UPDATE SET"
    db.run(f"INSERT INTO judge_answer_day (answered_on, engine_version_id, {', '.join(COUNTS)}) "
           f"VALUES (%s, %s, {', '.join(['%s'] * len(COUNTS))}) {clash} {', '.join(f'{c} = {c} + %s' for c in COUNTS)}",
           today(), version_id, *values, *values)
    clash = "ON DUPLICATE KEY UPDATE" if db.kind == "mariadb" else "ON CONFLICT (answered_on, engine_version_id, bin_no) DO UPDATE SET"
    for n, count in enumerate(bins_of(confidences)):
        if count:
            db.run(f"INSERT INTO judge_score_day (answered_on, engine_version_id, bin_no, answer_count) VALUES (%s, %s, %s, %s) {clash} answer_count = answer_count + %s",
                   today(), version_id, n, count, count)


def bins_of(confidences: list[float]) -> list[int]:
    out = [0] * BINS
    for c in confidences:
        out[min(int(c * BINS), BINS - 1)] += 1
    return out


def skew(counts: list[int]) -> float | None:
    """왜도: 꼬리의 방향. 0 이면 좌우가 같고, 0 보다 크면 높은 점수 쪽으로, 작으면 낮은 점수 쪽으로 꼬리가 길다. 점수가 어느 쪽으로 옮겨 갔는지는 말하지 않는다(그것은 평균과 중앙값). 칸의 가운데 값으로 셈"""
    n = sum(counts)
    if not n:
        return None
    mids = [(i + 0.5) / BINS for i in range(BINS)]
    mean = sum(c * x for c, x in zip(counts, mids, strict=True)) / n
    two, three = (sum(c * (x - mean) ** k for c, x in zip(counts, mids, strict=True)) / n for k in (2, 3))
    return round(three / two ** 1.5, 2) if two > 1e-9 else None


def save_base(db: Db, version_id: int, report: dict) -> None:
    """게이트가 새 판에게 시험 문제를 풀게 하며 실제 판정의 경계로 센 답의 수(judge/evaluate.py answers)를 그 판의 기준으로 적는다. 없으면 기준도 없다."""
    db.run("DELETE FROM judge_answer_base WHERE engine_version_id = %s", version_id)
    told, made_of = report.get("answers"), [report.get(k) for k in ("model_version", "data_hash")]
    if not isinstance(told, dict) or not all(isinstance(x, str) and x for x in made_of):
        return
    counts = {k: told.get(k) for k in (*ANSWERS, "unsure")}
    if any(type(n) is not int or n < 0 for n in counts.values()) or not sum(counts[a] for a in ANSWERS) or counts["unsure"] > counts["unclear"]:
        return
    db.insert("judge_answer_base", engine_version_id=version_id, model_version=made_of[0], data_hash=made_of[1],
              **{f"{k}_count": n for k, n in counts.items()}, score_bins=",".join(map(str, bins)) if (bins := _bins(told.get("bins"), sum(counts[a] for a in ANSWERS))) else None)


def _bins(told, total: int) -> list[int] | None:
    """보고의 칸. 수가 맞지 않으면 쓰지 않는다. 옛 보고에는 없다"""
    ok = isinstance(told, list) and len(told) == BINS and all(type(n) is int and n >= 0 for n in told) and sum(told) == total
    return told if ok else None


# --- 읽기 -------------------------------------------------------------------

def _base(db: Db, version_id: int) -> dict | None:
    """이 판의 모델이 직접 낸 답의 수. 다른 모델의 것은 쓰지 않는다."""
    made_of = _made_of(db, version_id)
    row = db.one("SELECT * FROM judge_answer_base WHERE engine_version_id = %s", version_id)
    if row and _same(row, made_of):
        return {**{a: row[f"{a}_count"] for a in ANSWERS}, "unsure": row["unsure_count"], "bins": [int(n) for n in row["score_bins"].split(",")] if row["score_bins"] else None, "source": "이 판이 게이트에서 시험 문제에 낸 답"}
    return next((b | {"source": MEASURED} for b in measured_bases() if _same(b, made_of)), None)


@cache
def measured_bases() -> list[dict]:
    """보고에 답의 수가 없던 판을 그 모델 파일로 따로 잰 것: scripts/drift_base.py 가 낸 한 줄을 옮긴다. 근거는 docs/research/드리프트_기준_0.1.7_2026-12-29.md"""
    return json.loads((HERE / "drift_base.json").read_text(encoding="utf-8"))


def _sum(days: dict[str, dict], last: date) -> dict:
    """last 까지 7일의 합."""
    rows = [r for i in range(DAYS) if (r := days.get((last - timedelta(days=i)).isoformat()))]
    return {c: sum(r[c] for r in rows) for c in COUNTS}


def recent_counts(db: Db, version_id: int) -> dict[str, int]:
    """최근 7일에 이 판이 낸 답의 수. 비율에서 되돌린 값이 아니라 적힌 수 그대로"""
    first = (date.fromisoformat(today()) - timedelta(days=DAYS - 1)).isoformat()
    row = db.one(f"SELECT {', '.join(f'COALESCE(SUM({a}_count), 0) AS {a}_count' for a in ANSWERS)} FROM judge_answer_day WHERE engine_version_id = %s AND answered_on >= %s", version_id, first)
    return {a: int(row[f"{a}_count"]) for a in ANSWERS}


def _shares(counts: dict[str, int]) -> dict[str, float] | None:
    n = sum(counts.values())
    return {k: v / n for k, v in counts.items()} if n else None


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def _corrected(db: Db, version_id: int, first: date) -> dict:
    """사람이 답한 후보 가운데 이 판의 뚜렷한 답과 다르게 답한 것. 사람의 마지막 답만 본다."""
    since = datetime(first.year, first.month, first.day, tzinfo=KST)
    human = {r["n"]: r["label"] for r in db.all("SELECT candidate_id AS n, label FROM judgement WHERE judge_kind = 'human' AND judged_at >= %s "
                                               "ORDER BY judgement_id", since)}
    model = {r["n"]: r["label"] for r in db.all(
        "SELECT m.candidate_id AS n, m.label FROM judgement m WHERE m.judge_kind = 'judge_model' AND m.engine_version_id = %s AND EXISTS "
        "(SELECT 1 FROM judgement h WHERE h.candidate_id = m.candidate_id AND h.judge_kind = 'human' AND h.judged_at >= %s) "
        "ORDER BY m.judgement_id", version_id, since)}
    both = [(human[n], label) for n, label in model.items() if human.get(n) in ("use", "irrelevant")]
    changed = sum(a != b for a, b in both)
    return {"answered": len(both), "changed": changed, "rate": _rate(changed, len(both))}


def _recent_bins(db: Db, version_id: int, last: date) -> list[int] | None:
    rows = {r["bin_no"]: int(r["n"]) for r in db.all("SELECT bin_no, SUM(answer_count) AS n FROM judge_score_day WHERE engine_version_id = %s AND answered_on > %s GROUP BY bin_no",
                                                    version_id, (last - timedelta(days=DAYS)).isoformat())}
    return [rows.get(i, 0) for i in range(BINS)] if sum(rows.values()) >= LEAST else None  # 칸을 세기 전의 답은 분포를 모른다


def _spread(bins: list[int] | None) -> dict | None:
    return {"bins": [round(n / sum(bins), 4) for n in bins], "skew": skew(bins), "answers": sum(bins)} if bins else None


def _side_by_side(train: dict | None, recent: dict | None) -> list[dict]:
    return [{"answer": a, "train": round(train[a], 4) if train else None, "recent": round(recent[a], 4) if recent else None} for a in ANSWERS]


def look(db: Db) -> dict:
    """화면 하나에 필요한 것 전부. 아무것도 바꾸지 않는다."""
    last = date.fromisoformat(today())
    champion = db.one("SELECT v.engine_version_id, v.version_label FROM champion c JOIN engine_version v "
                      "ON v.engine_version_id = c.engine_version_id WHERE c.kind = 'judge_model'")
    version_id = champion["engine_version_id"] if champion else 0
    first = last - timedelta(days=2 * DAYS - 2)  # 그래프의 첫날도 앞의 7일을 본다
    days = {r["answered_on"]: r for r in db.all("SELECT * FROM judge_answer_day WHERE engine_version_id = %s AND answered_on >= %s",
                                                version_id, first.isoformat())}
    base = _base(db, version_id) if champion else None
    train = _shares({a: base[a] for a in ANSWERS}) if base else None

    def at(day: date) -> tuple[dict, dict | None, float | None]:
        got = _sum(days, day)
        recent = _shares({a: got[f"{a}_count"] for a in ANSWERS})
        enough = sum(got[f"{a}_count"] for a in ANSWERS) >= LEAST
        return got, recent, psi(train, recent) if train and recent and enough else None

    got, recent, value = at(last)
    answers = sum(got[f"{a}_count"] for a in ANSWERS)
    old, new = (base or {}).get("bins"), _recent_bins(db, version_id, last) if answers >= LEAST else None
    taught = taught_words(db, version_id) if champion else None
    why = None if value is not None else "no_model" if not champion else "no_base" if not train else "few"
    return {
        "version_label": champion["version_label"] if champion else None,
        "state": state_of(value) if value is not None else "unknown", "why_unknown": why,
        "psi": None if value is None else round(value, 4),
        "limits": {"warning": WARN, "danger": DANGER, "least": LEAST, "days": DAYS},
        "answers": answers, "requests": got["requests"],
        "base": {"source": base["source"], "answers": sum(base[a] for a in ANSWERS)} if base else None,
        "shares": _side_by_side(train, recent),
        "scores": {"train": _spread(old), "recent": _spread(new)},
        "daily": [{"day": d.isoformat(), "psi": None if v is None else round(v, 4)}
                  for d in (last - timedelta(days=i) for i in range(DAYS - 1, -1, -1)) for v in [at(d)[2]]],
        "new_words": {"train": taught["rate"] if taught else None, "recent": _rate(got["new_words"], got["words"])},
        "unsure": {"train": _rate(base["unsure"], sum(base[a] for a in ANSWERS)) if base else None, "recent": _rate(got["unsure_count"], answers)},
        "corrected": _corrected(db, version_id, last - timedelta(days=DAYS - 1)),
        "mean_chars": {"purpose": round(got["purpose_chars"] / got["requests"]) if got["requests"] else None,
                       "name": round(got["name_chars"] / answers) if answers else None},
    }


# --- 시험용 요청 --------------------------------------------------------------

def _switch_no(db: Db) -> int:
    """마지막으로 현행 판을 새 판으로 옮긴 배포의 번호(누르기만 한 것은 아님). 물러난 판은 다시 현행이 되지 못하므로, 떠났다가 돌아온 모델은 그 사이에 반드시 다른 판의 배포가 있다.
    때는 초까지라 차례를 가르지 못해 번호로 본다"""
    return db.scalar("SELECT MAX(a.action_id) FROM ops_action a JOIN engine_version v ON v.engine_version_id = a.engine_version_id AND v.kind = 'judge_model' WHERE "
                     "a.action_kind = 'promote' AND a.actor_user_id IS NULL") or 0


def add_practice(db: Db, version_id: int, kind: str, user_id: int, requests: int, confidences: list[float]) -> None:
    """운영자가 보낸 시험용 요청 한 번에 이 판이 낸 답. 실제 요청의 수에는 더하지 않는다."""
    said = [(v[0] if (v := verdict(c)) else "unclear") for c in confidences]
    db.insert("watch_practice", practice_no=db.next_id("watch_practice"), action_kind=kind, actor_user_id=user_id, acted_at=now(), requests=requests,
              engine_version_id=version_id, switch_no=_switch_no(db),
              **{f"{a}_count": said.count(a) for a in ANSWERS}, score_bins=",".join(map(str, bins_of(confidences))))


def practice(db: Db) -> dict | None:
    """지금 모델에 마지막으로 보낸 시험용 요청으로 본 모습. 실제와 같은 기준과 셈. 한동안 보내지 않았거나 그 뒤로 모델이 바뀌었으면(다시 돌아왔어도) 없다"""
    row = db.one("SELECT p.*, u.masked_name AS who FROM watch_practice p JOIN champion c ON c.engine_version_id = p.engine_version_id AND c.kind = 'judge_model' "
                 "LEFT JOIN v_user_masked u ON u.user_id = p.actor_user_id WHERE p.acted_at > %s AND p.switch_no = %s ORDER BY p.practice_no DESC LIMIT 1", now() - PRACTICE_FOR, _switch_no(db))
    if row is None:
        return None
    base, counts = _base(db, row["engine_version_id"]), {a: row[f"{a}_count"] for a in ANSWERS}
    train, recent = _shares({a: base[a] for a in ANSWERS}) if base else None, _shares(counts)
    enough = sum(counts.values()) >= LEAST
    value = psi(train, recent) if train and recent and enough else None
    return {"kind": row["action_kind"], "sent_at": row["acted_at"], "sent_by": row["who"], "requests": row["requests"], "answers": sum(counts.values()),
            "state": state_of(value) if value is not None else "unknown", "why_unknown": None if value is not None else "few" if train else "no_base",
            "psi": None if value is None else round(value, 4), "shares": _side_by_side(train, recent),
            "scores": {"train": _spread((base or {}).get("bins")), "recent": _spread([int(n) for n in row["score_bins"].split(",")])}}
