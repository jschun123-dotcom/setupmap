"""판정 모델이 배우는 학습 데이터 그 자체 (M18, 이슈 #636). 러너의 CI 가 만들어 올린 표를 보이기만 한다. 학습은 이 표를 읽지 않는다.

    CI: start → take(묶음마다) → finish. 다 받은 뒤에만 화면에 나오고, 앞의 표는 그때까지 그대로 보인다

- 줄과 목적 글과 저장소 이름은 운영자 화면에만. 시험 묶음은 문제 수만 온다
- 지워 달라는 요청이 있는 자료는 받지 않고, 뒤에 요청이 오면 그 줄을 지운다(service.mark)
"""
import json

from ...api.errors import Conflict, Invalid, NotFound
from ...db import Db, now
from . import rules

PAGE, KEEP, CHUNK = 50, 3, 200
WIDE = 9  # 피처의 값 하나가 차지하는 글자. 폭이 같아 SUBSTR 로 뽑아 세울 수 있다(두 DB 의 JSON 함수가 달라서). 적힌 것은 그대로 JSON 이다
DOUBTS = ("high0", "low1", "split", "short")
# 피처의 이름과 한 줄 뜻. 이름은 judge/app/model.py 의 FEATURES 와 같다(시험이 견줌)
FEATURES = {
    "name": ("이름 유사도", "목적 글과 쓴 것의 이름이 뜻으로 얼마나 가까운가"),
    "near20r": ("유사 연구 사용률", "목적이 비슷한 연구 스무 곳이 이것을 얼마나 썼나"),
    "broad_task": ("작업 유형 일치", "하려는 작업의 종류가 맞으면 1, 아니면 0"),
    "broad_data": ("데이터 유형 일치", "다루는 데이터의 종류가 맞으면 1, 아니면 0"),
    "line3": ("기대 결과 유사도", "목적 글의 셋째 줄(바라는 결과)과 이름이 얼마나 가까운가"),
    "broad_result": ("결과물 유형 일치", "바라는 결과물의 종류가 맞으면 1, 아니면 0"),
    "popular": ("분야 내 사용 빈도", "비슷한 분야의 연구가 쓴 횟수(로그)"),
    "recent": ("요즘 사용", "마지막으로 쓰인 때가 얼마나 가까운가. 0이 가장 요즘"),
    "desc": ("설명 유사도", "목적 글과 쓴 것의 공개 설명이 얼마나 가까운가"),
    "users_mean": ("쓴 연구들과의 유사도(평균)", "이것을 쓴 연구들의 목적과 평균으로 얼마나 가까운가"),
    "users_max": ("쓴 연구들과의 유사도(최대)", "이것을 쓴 연구 가운데 가장 가까운 것과 얼마나 가까운가"),
}


# ---------- CI ----------

def start(db: Db, body: dict) -> int:
    if unknown := [f for f in body["features"] if f not in FEATURES]:
        raise Invalid({"body.features": "unknown"}, f"모르는 피처 {len(unknown)}개")
    for old in db.all("SELECT table_no FROM training_table WHERE state = 'loading'"):  # 올리다 만 것
        _drop(db, old["table_no"])
    number = db.next_id("training_table")
    web = db.scalar("SELECT MAX(version_no) FROM training_version WHERE data_hash LIKE %s", body["web_data"] + "%") if body["web_data"] else None
    db.insert("training_table", table_no=number, version_no=web, features=json.dumps(body["features"]), state="loading", parts=0, rows_erased=0, made_at=now(),
              **{k: body[k] for k in ("data_hash", "base_rows", "row_count", "study_count", "exam_count")})
    return number


def take(db: Db, table_no: int, part: int, studies: list[dict], rows: list[dict]) -> int:
    """묶음 하나. 답을 못 받아 같은 묶음을 다시 보낸 것은 넘긴다. 돌려줌: 지금까지 받은 묶음의 수"""
    head = _loading(db, table_no)
    if part == head["parts"]:
        return part
    if part != head["parts"] + 1:
        raise Conflict("묶음이 차례대로 오지 않았습니다.")
    width = len(json.loads(head["features"]))
    if any(len(r["values"]) != width for r in rows):
        raise Invalid({"body.rows": "values"}, "피처의 수가 다른 줄이 있습니다.")
    erased, fresh = _erased(db), []
    for s in studies:
        source, goal = rules.key("source", s["repo"].partition("#")[0].lower()), rules.key("goal", rules.flat(s["purpose"]))
        gone = source in erased.sources or goal in erased.goals
        fresh.append((table_no, s["no"], *(("", "", "", "") if gone else (s["purpose"], s["domain"], s["month"], s["repo"])), s["fold"], source, goal, int(gone)))
    _put(db, "training_table_study", ("table_no", "study_no", "purpose", "domain", "month", "repo", "fold", "source_key", "goal_key", "erased"), fresh)
    wanted = sorted({r["study"] for r in rows})
    known = {r["study_no"]: r["erased"] for at in range(0, len(wanted), CHUNK) for r in db.all(
        f"SELECT study_no, erased FROM training_table_study WHERE table_no = %s AND study_no IN ({', '.join(['%s'] * len(wanted[at:at + CHUNK]))})", table_no, *wanted[at:at + CHUNK])}
    if lost := [r["no"] for r in rows if r["study"] not in known]:
        raise Invalid({"body.rows": "study"}, f"없는 연구를 가리킨 줄이 {len(lost)}개 있습니다.")
    kept = [r for r in rows if not known[r["study"]]]
    _put(db, "training_table_row", ("table_no", "row_no", "study_no", "item_name", "kind", "label", "role", "features", "score", "doubts"),
         [(table_no, r["no"], r["study"], r["item"], r["kind"], r["label"], r["role"], _wide(r["values"]), r.get("score"), None if r.get("doubts") is None else ",".join(r["doubts"])) for r in kept])
    db.run("UPDATE training_table SET parts = %s, rows_erased = rows_erased + %s WHERE table_no = %s", part, len(rows) - len(kept), table_no)
    return part


def finish(db: Db, table_no: int) -> None:
    head = db.one("SELECT * FROM training_table WHERE table_no = %s", table_no, lock=True)
    if head is None:
        raise NotFound()
    if head["state"] == "ready":  # 답을 못 받아 다시 부른 것
        return
    stored, studies = (db.scalar(f"SELECT COUNT(*) FROM {t} WHERE table_no = %s", table_no) for t in ("training_table_row", "training_table_study"))
    if (stored + head["rows_erased"], studies) != (head["row_count"], head["study_count"]):  # 받았다는 말이 아니라 저장된 것을 센다
        raise Conflict(f"저장된 줄 {stored}개(지운 것 {head['rows_erased']}개)와 연구 {studies}개가 알려 온 줄 {head['row_count']}개, 연구 {head['study_count']}개와 다릅니다.")
    db.run("UPDATE training_table SET state = 'ready', made_at = %s WHERE table_no = %s", now(), table_no)
    ready = db.all("SELECT table_no, data_hash FROM training_table WHERE state = 'ready' ORDER BY table_no DESC")
    kept = [t["table_no"] for t in ready if t["table_no"] == table_no or t["data_hash"] != head["data_hash"]][:KEEP]
    for t in ready:
        if t["table_no"] not in kept:
            _drop(db, t["table_no"])


def forget(db: Db, pairs: list[tuple[str, str]]) -> None:
    """지워 달라는 요청에 걸린 연구의 글과 줄을 모든 표에서 지운다. 번호만 남는다. pairs: rules.marks 의 (출처, 목적 글) 해시.

    요청을 적은(training_erasure) 뒤에 부른다. 올리기(take)도 표의 줄을 먼저 잠그므로 둘의 차례가 정해진다: 올리기가 먼저면 여기서 그 연구가 보여 지우고,
    이쪽이 먼저면 올리기가 요청을 보고 담지 않는다. 앞서 읽은 모습이 아니라 지금 것을 보게 잠그며 읽는다"""
    db.all("SELECT table_no FROM training_table ORDER BY table_no", lock=True)
    for source, goal in pairs:
        for column, value in (("source_key", source), ("goal_key", goal)):
            for s in db.all(f"SELECT table_no, study_no FROM training_table_study WHERE {column} = %s AND erased = 0", value, lock=True) if value else ():
                gone = db.run("DELETE FROM training_table_row WHERE table_no = %s AND study_no = %s", s["table_no"], s["study_no"])
                db.run("UPDATE training_table SET rows_erased = rows_erased + %s WHERE table_no = %s", gone, s["table_no"])
                db.run("UPDATE training_table_study SET purpose = '', domain = '', month = '', repo = '', erased = 1 WHERE table_no = %s AND study_no = %s", s["table_no"], s["study_no"])


# ---------- 화면 ----------

def shown(db: Db, table_no: int | None = None, page: int = 1, sort: str = "row", down: bool = False, group: bool = False, **only) -> dict:
    """표 하나의 한 쪽과, 거른 것 모두의 요약. table_no 가 없으면 가장 나중 것. only: 거르는 것들(_where).
    group: 줄 대신 목적 글마다 하나로 묶은 것(groups)을 준다. 그 안의 줄은 only 의 goal 로 다시 묻는다(이슈 #657)"""
    if group and sort != "row":
        raise Invalid({"query.sort": "group"}, "묶어 볼 때는 차례를 세울 수 없습니다.")
    tables = db.all("SELECT * FROM training_table WHERE state = 'ready' ORDER BY table_no DESC")
    head = next((t for t in tables if table_no in (None, t["table_no"])), None)
    if head is None:
        if table_no is not None:
            raise NotFound()
        return {"tables": [], "table": None, "features": [], "total": 0, "page": page, "size": PAGE, "rows": [], "groups": None, "summary": None}
    names = json.loads(head["features"])
    tools = _tools(db, head["table_no"])
    if not tools and (sort != "row" or only.get("blank") or only.get("doubt")):
        raise Conflict("이 표는 세우기, 빈칸, 의심 줄이 생기기 전에 올라온 것입니다. 표를 다시 올리면 됩니다.")
    where, args = _where(head, names, **only)
    joined = f"FROM training_table_row r JOIN training_table_study s ON s.table_no = r.table_no AND s.study_no = r.study_no WHERE {' AND '.join(where)}"
    order, more = _order(names, sort, down)
    total, summary = _summary(db, joined, args, len(names))
    rows = db.all(f"SELECT r.row_no, r.item_name, r.kind, r.label, r.role, r.features, r.score, r.doubts, s.purpose, s.domain, s.month, s.repo, s.fold {joined} ORDER BY {order}r.row_no LIMIT %s OFFSET %s",
                  *args, *more, PAGE, (page - 1) * PAGE) if not group else []
    return {"tables": [_title(db, t) for t in tables], "table": {**_title(db, head), "exam_count": head["exam_count"], "tools": tools, **_counts(db, head["table_no"])},
            "features": [{"key": f, "name": FEATURES[f][0], "meaning": FEATURES[f][1]} for f in names],
            "total": total, "page": page, "size": PAGE, "summary": summary, "groups": _groups(db, head["table_no"], joined, args, page) if group else None,
            "rows": [{**{k: r[k] for k in r if k not in ("features",)}, "repo": r["repo"].partition("#")[0], "values": json.loads(r["features"]), "doubts": [d for d in (r["doubts"] or "").split(",") if d],
                      "state": "base" if r["row_no"] <= head["base_rows"] else "augmented" if rules.variant(r["repo"]) else "added"} for r in rows]}


def _groups(db: Db, table_no: int, joined: str, args: list, page: int) -> dict:
    """거른 줄을 목적 글마다 하나로. 한 줄이 '목적 글 하나와 후보 하나의 짝'이라 같은 글이 후보 수만큼 되풀이되는 것이지 중복이 아니다.
    repeats: 진짜 중복. 표 전체에서 목적 글, 종류, 쓴 것이 모두 같은 줄이 둘 이상이면 하나를 뺀 나머지의 수"""
    got = db.all(f"SELECT s.goal_key, MIN(s.study_no) AS study_no, COUNT(*) AS n, SUM(r.label) AS ones {joined} GROUP BY s.goal_key ORDER BY MIN(r.row_no) LIMIT %s OFFSET %s",
                 *args, PAGE, (page - 1) * PAGE)
    said = {s["study_no"]: s for s in db.all(f"SELECT study_no, purpose, domain, month, repo FROM training_table_study WHERE table_no = %s AND study_no IN ({', '.join(['%s'] * len(got))})",
                                             table_no, *(g["study_no"] for g in got))} if got else {}
    whole = "FROM training_table_row r JOIN training_table_study s ON s.table_no = r.table_no AND s.study_no = r.study_no WHERE r.table_no = %s"
    return {"total": db.scalar(f"SELECT COUNT(DISTINCT s.goal_key) {joined}", *args),
            "repeats": int(db.scalar(f"SELECT COALESCE(SUM(n - 1), 0) FROM (SELECT COUNT(*) AS n {whole} GROUP BY s.goal_key, r.kind, LOWER(r.item_name) HAVING COUNT(*) > 1) twice", table_no)),
            "list": [{"goal": g["goal_key"], "count": g["n"], "ones": int(g["ones"]), "purpose": (s := said[g["study_no"]])["purpose"], "domain": s["domain"], "month": s["month"],
                      "repo": s["repo"].partition("#")[0]} for g in got]}


def _where(head: dict, names: list[str], kind: str | None = None, label: int | None = None, state: str | None = None, domain: str | None = None, fold: int | None = None,
           since: str | None = None, until: str | None = None, blank: str | None = None, doubt: str | None = None, q: str | None = None, goal: str | None = None) -> tuple[list[str], list]:
    where, args = ["r.table_no = %s"], [head["table_no"]]
    for column, value in (("r.kind", kind), ("r.label", label), ("s.domain", domain), ("s.fold", fold), ("s.goal_key", goal)):
        if value is not None:
            where.append(f"{column} = %s")
            args.append(value)
    if state:
        where.append("r.row_no <= %s" if state == "base" else "r.row_no > %s")
        args.append(head["base_rows"])
        if state != "base":
            where.append(f"s.repo {'LIKE' if state == 'augmented' else 'NOT LIKE'} %s")
            args.append("%#augment-%")
    for sign, value in ((">=", since), ("<=", until)):  # 달을 모르는 줄은 날로 거르면 빠진다
        if value:
            where.append(f"s.month <> '' AND s.month {sign} %s")
            args.append(value)
    if blank:
        where.append("SUBSTR(r.features, %s, 4) = 'null'")
        args.append(_at(names, blank))
    if doubt:
        where.append("r.doubts LIKE %s")
        args.append(f"%{doubt}%")
    if q and q.strip():
        like = "%" + q.strip().lower().replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"
        where.append("(LOWER(r.item_name) LIKE %s ESCAPE '!' OR LOWER(s.purpose) LIKE %s ESCAPE '!' OR LOWER(s.repo) LIKE %s ESCAPE '!')")
        args += [like] * 3
    return where, args


def _at(names: list[str], feature: str) -> int:
    """그 피처의 값이 시작하는 자리(1부터). '[' 다음부터 값과 쉼표가 같은 폭으로 이어진다"""
    if feature not in names:
        raise Invalid({"query": "feature"}, "이 표에 없는 피처입니다.")
    return 2 + names.index(feature) * (WIDE + 1)


def _order(names: list[str], sort: str, down: bool) -> tuple[str, list]:
    """(차례의 글, 그 자리표시의 값). 모르는 값은 어느 쪽으로 세워도 뒤로"""
    way = " DESC" if down else ""
    if sort == "row":
        return ("r.row_no DESC, " if down else ""), []
    if sort == "month":
        return f"CASE WHEN s.month = '' THEN 1 ELSE 0 END, s.month{way}, ", []
    if sort == "score":
        return f"CASE WHEN r.score IS NULL THEN 1 ELSE 0 END, r.score{way}, ", []
    at = _at(names, sort)
    return f"CASE WHEN SUBSTR(r.features, %s, 4) = 'null' THEN 1 ELSE 0 END, SUBSTR(r.features, %s, {WIDE}) + 0{way}, ", [at, at]


def _wide(values: list[float | None]) -> str:
    told = [json.dumps(v).ljust(WIDE) for v in values]
    if any(len(t) > WIDE for t in told):
        raise Invalid({"body.rows": "values"}, "피처의 값이 너무 긴 줄이 있습니다.")
    return "[" + ",".join(told) + "]"


def _tools(db: Db, table_no: int) -> bool:
    """세우기와 의심 줄이 되는 표인가. 이 칸을 모르는 CI 가 올린 것이면 아니다"""
    return bool(db.all("SELECT row_no FROM training_table_row WHERE table_no = %s AND doubts IS NOT NULL LIMIT 1", table_no))


def _summary(db: Db, joined: str, args: list, width: int) -> tuple[int, dict]:
    """(거른 것 모두의 줄 수, 그 비율들). 어디가 기울었는지 보이려고. 종류와 도메인으로 나눠 한 번만 훑고 여기서 더한다"""
    marks = ", ".join(f"SUM(CASE WHEN r.doubts LIKE %s THEN 1 ELSE 0 END) AS is_{d}" for d in DOUBTS)
    got = db.all(f"SELECT r.kind, s.domain, COUNT(*) AS n, SUM(r.label) AS ones, SUM(LENGTH(r.features) - LENGTH(REPLACE(r.features, 'null', ''))) AS gone, {marks} {joined} GROUP BY r.kind, s.domain",
                 *(f"%{d}%" for d in DOUBTS), *args)

    def by(column: str) -> list[dict]:
        out: dict[str, dict] = {}
        for g in got:
            one = out.setdefault(g[column], {"key": g[column], "ones": 0, "zeros": 0})
            one["ones"] += int(g["ones"])
            one["zeros"] += g["n"] - int(g["ones"])
        return sorted(out.values(), key=lambda x: (-x["ones"] - x["zeros"], x["key"]))
    total = sum(g["n"] for g in got)
    return total, {"kinds": by("kind"), "domains": by("domain"), "blank_rate": sum(int(g["gone"]) for g in got) / len("null") / width / total if total else None,
                   "doubts": {d: sum(int(g[f"is_{d}"]) for g in got) for d in DOUBTS}}


def _title(db: Db, t: dict) -> dict:
    """줄 수는 올 때 적힌 것이 아니라 지금 남은 것을 센다. 지운 뒤에도 표와 맞게"""
    n = db.one("SELECT COUNT(*) AS all_rows, COALESCE(SUM(CASE WHEN row_no > %s THEN 1 ELSE 0 END), 0) AS added FROM training_table_row WHERE table_no = %s", t["base_rows"], t["table_no"])
    return {"table_no": t["table_no"], "hash": t["data_hash"][:8], "version_no": t["version_no"], "row_count": n["all_rows"], "added_count": int(n["added"]), "made_at": t["made_at"]}


def _counts(db: Db, table_no: int) -> dict:
    """남은 연구 수, 라벨마다의 줄 수, 가르치지 않는 줄의 수(까닭마다 따로)"""
    got = db.all("SELECT label, role, COUNT(*) AS n FROM training_table_row WHERE table_no = %s GROUP BY label, role", table_no)
    def many(key: str, value: int | str) -> int:
        return sum(g["n"] for g in got if g[key] == value)
    return {"ones": many("label", 1), "zeros": many("label", 0), "record_only": many("role", "record"), "left_out": many("role", "left"),
            "study_count": db.scalar("SELECT COUNT(*) FROM training_table_study WHERE table_no = %s AND erased = 0", table_no)}


# ---------- 안쪽 ----------

def _erased(db: Db) -> rules.Erased:
    return rules.Erased([(e["source_key"], e["goal_key"]) for e in db.all("SELECT source_key, goal_key FROM training_erasure WHERE withdrawn_at IS NULL")])


def _loading(db: Db, table_no: int) -> dict:
    head = db.one("SELECT * FROM training_table WHERE table_no = %s", table_no, lock=True)
    if head is None:
        raise NotFound()
    if head["state"] != "loading":
        raise Conflict("이미 다 받은 표입니다.")
    return head


def _put(db: Db, table: str, columns: tuple[str, ...], rows: list[tuple]) -> None:
    for at in range(0, len(rows), CHUNK):
        part = rows[at:at + CHUNK]
        marks = ", ".join([f"({', '.join(['%s'] * len(columns))})"] * len(part))
        sql = {"training_table_study": "INSERT INTO training_table_study", "training_table_row": "INSERT INTO training_table_row"}[table]
        db.run(f"{sql} ({', '.join(columns)}) VALUES {marks}", *(v for r in part for v in r))


def _drop(db: Db, table_no: int) -> None:
    db.run("DELETE FROM training_table_row WHERE table_no = %s", table_no)
    db.run("DELETE FROM training_table_study WHERE table_no = %s", table_no)
    db.run("DELETE FROM training_table WHERE table_no = %s", table_no)
