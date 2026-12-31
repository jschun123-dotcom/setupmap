"""판정 모델 관문 결과를 다시 보고 남긴다 (M14, data-model §4-1, FR-092·098).

순서: 탈락(어긴 칸·누수·계약 깨짐) → 보류(못 잰 칸) → 통과. CI 가 보낸 끝 코드와 칸의 글자를 믿지 않는다.
꼭 있어야 하는 칸이 숫자에서 모두 통과로 다시 나올 때만 통과다. 숫자가 빠지거나 꼴이 틀리면 통과가 될 수 없다.
마지막 확인은 v_gate_g8_live 뷰가 한다. 칸을 읽는 규칙이 화면과 여기서 갈라지지 않게 하기 위함이다.
"""
import json
import re
from typing import Literal

from ...api.errors import Invalid
from ...db import Db

Verdict = Literal["passed", "failed", "held"]
TRAINED = {"baseline", "data", "model", "mixed"}  # 새로 학습하는 종류(judge/change_kind.py TRAIN_KINDS)
NUMBERS = ("miss10", "miss10_lo", "miss10_hi", "random_miss10", "random_lo", "random_hi", "champion_miss10",
           "champion_lo", "champion_hi", "p95_ms", "memory_mb", "image_mb", "leak_overlap")
PARTS = "_parts"  # domain_json 안에서 부분마다의 값이 드는 열쇠(결정 100: DB 구조는 그대로). 도메인 이름과 겹치지 않게 밑줄로 시작
PART_STATES = ("pass", "warn", "fail", "not_measured", "not_applicable")
STATE_WORDS = dict(zip(PART_STATES, ("통과", "경고", "탈락", "못 잼", "해당 없음"), strict=True))
PART_NAMES = {"domain": ("space", "bio", "traffic", "language", "medical"), "kind": ("task", "package", "method")}  # judge/gate.yaml 의 domains, kinds
LAST_WITHOUT_PARTS = (0, 1, 9)  # judge@ 뒤의 판 번호. 부분마다의 값과 후보 200개의 p95 를 재지 않던 마지막 판(R5b). 그 뒤(R6 부터)는 꼭 있어야 함(결정 098, 101)
PART_INTERVAL, PART_WARN_DROP, RANK200_MAX_MS = 0.994, 0.03, 2000  # judge/gate.yaml 의 slice_interval, slice_warn_drop, rank200_p95_ms. 보고의 칸만 믿지 않고 여기서도 봄(시험이 두 곳이 같은지 봄)
P95_MAX_MS, MEMORY_MAX_MB, IMAGE_MAX_MB, TRAIN_MAX_SECONDS = 150, 1000, 1000, 120  # judge/gate.yaml 의 limits(1GB = 1000MB)
TOOLS_AND_METHODS = "tools_and_methods"  # judge/evaluate.py 의 unseen_domains 가 붙이는 이름
UNSEEN_MARGIN = 0.03  # judge/gate.yaml 의 unseen_margin. 처음 보는 분야(R6 부터, 결정 154)
DEVSET_SHA = "80dda6fdc432a5f747d0d49f4958f75649ec0e402ae761c9a112544305a8df19"  # 시험 묶음. R1 부터 같음
# (이 판까지, gate.yaml 의 sha256, 최소 recall@3). 마지막 줄은 그 뒤의 모든 판. gate.yaml 이 바뀌면 줄을 더하고 웹을 판정 모델보다 먼저 배포함
GATES = (((0, 1, 4), "51d4b8c128ad6ed398070e986f09df858ec82ffe4be268d7ca87f68c907c3642", 0.4),   # R1, R2
         ((0, 1, 5), "9b8d63e5c1be5f3d876f4cbfe2a48a86883b839e54d1c456ca8a66db4bf60daa", 0.4),   # R3
         ((0, 1, 9), "9b8d63e5c1be5f3d876f4cbfe2a48a86883b839e54d1c456ca8a66db4bf60daa", 0.5),   # R4, R5a, R5b
         (None, "8644ac9d04c3c02dff7420fe78c4f004cf243bee479ec382a6cfb91affda14ac", 0.5))        # R6 부터
CELL_NAMES = {"random": "단순 규칙과의 비교", "recall": "최소 recall@3", "champion": "현행 판과의 비교", "domain_values": "도메인마다의 값", "domain_champion": "도메인마다 현행 판과의 비교",
              "p95": "응답 시간 p95", "memory": "메모리", "image": "이미지 크기", "train_seconds": "학습 시간", "leak": "누수", "unseen": "처음 보는 분야"}
BAD_VALUE = "값이 없거나 꼴이 틀림"
EPS = 1e-9  # judge/evaluate.py 와 같음
STORED_HALF = 5e-7 + EPS  # judge_gate_result 의 놓침은 소수 여섯 자리라 저장할 때 생기는 차이
NO_PARTS = "부분마다의 값(여덟)이나 후보 200개의 응답 시간이 빠졌거나 꼴이나 구간이 정한 것과 다름"


def _number(value: object) -> float | None:
    return value if type(value) in (int, float) and abs(value) < 1e15 else None  # NaN, 무한대, 터무니없이 큰 수도 못 잰 것


def check_shape(kind: str, stage: str, body: dict) -> None:
    """단계별 필수 칸(data-model §4-1 둘째 표). 값이 나쁜 것이 아니라 보고가 덜 된 것이라 422 로 돌려보낸다."""
    report, wrong = body["report"], {}
    if (kind == "baseline") != (body["base_version_id"] is None):
        wrong["body.base_version_id"] = "첫 판(baseline)만 비운다"
    if not isinstance(report.get("reasons", []), list):
        wrong["body.report.reasons"] = "목록이어야 함"
    if stage != "train" and not isinstance(report.get("cells"), dict):
        wrong["body.report.cells"] = "train 을 지난 판에는 칸별 결과가 있어야 함"
    if stage in ("smoke", "done") and not report.get("model_version"):
        wrong["body.report.model_version"] = "없음"
    if kind in TRAINED and not body.get("mlflow_run_id"):
        wrong["body.mlflow_run_id"] = "학습한 판에는 학습 run 번호가 있어야 함"
    if kind not in TRAINED and body.get("model_from_version_id") is None:
        wrong["body.model_from_version_id"] = "학습하지 않은 판에는 모델을 받아 온 판이 있어야 함"
    if stage == "done":
        if not body.get("image_tag"):
            wrong["body.image_tag"] = "통과한 판에는 최종 이미지 이름이 있어야 함"
        if not body.get("model_sha256"):
            wrong["body.model_sha256"] = "없음"
    if (body["exit_code"] != 0 or stage != "done") and not report.get("reasons"):
        wrong["body.report.reasons"] = "통과하지 못한 까닭이 있어야 함"
    if wrong:
        raise Invalid(wrong)


def judge(stage: str, exit_code: int, report: dict, states: dict[str, tuple[str, str]]) -> Verdict:
    """뷰가 보기 전의 판정. 탈락이 보류보다 먼저다(뒤 칸을 재지 않았어도 탈락). states: _cell_states 가 숫자로 정한 것"""
    cells = report.get("cells") or {}
    leak = _number(report.get("leak_overlap"))
    if exit_code == 1 or "fail" in cells.values() or (leak or 0) > 0 or \
            "fail" in [state for state, _ in states.values()] or _contradicts(report):
        return "failed"
    proven = all(state in ("pass", "not_applicable") for state, _ in states.values())  # 해당 없음은 보고가 아니라 변화 종류로 서버가 정함
    return "passed" if exit_code == 0 and stage == "done" and proven else "held"


def _contradicts(report: dict) -> bool:
    """칸에는 통과라고 적혔는데 숫자가 부분별 하락이나 후보 200개의 응답 시간을 어기는가. 단순 규칙보다 평균이 낮은지도 봄

    열 이름은 옛것 그대로다: miss10* 는 놓침@k, random_* 는 단순 규칙의 값(결정 065).
    """
    if any(r["state"] == "fail" and r["diff"] for r in parts_of(report)["rows"]):  # 부분 하나가 분명히 내려감(결정 098, 101)
        return True
    mine, simple = _number(report.get("miss10")), _number(report.get("random_miss10"))
    return _too_slow(report) or (None not in (mine, simple) and mine >= simple)


def _version(label: str) -> tuple[int, ...] | None:
    """판 이름(CI 는 judge@0.1.7 꼴로 보냄)의 번호. 숫자 셋으로 읽히지 않으면 None"""
    m = re.fullmatch(r"(?:judge@)?(\d+)\.(\d+)\.(\d+)", label, re.ASCII)
    return m and tuple(map(int, m.groups()))


def _gate_of(label: str) -> tuple[str, float]:
    """그 판이 따라야 할 (gate.yaml 의 sha256, 최소 recall@3). 읽히지 않는 이름은 새 판으로 봄"""
    number = _version(label)
    return next((sha, least) for last, sha, least in GATES if last is None or (number and number <= last))


def _cell_states(body: dict, base: dict | None) -> dict[str, tuple[str, str]]:
    """꼭 있어야 하는 칸을 숫자로 다시 정한 {칸: (상태, 숫자)}. 부분마다의 값과 후보 200개는 _parts_measured 가 봄

    규칙은 judge/evaluate.py 의 judge 와 같고, 숫자의 꼴(범위, 구간의 차례)은 더 엄하게 봄. base: 견준 판의 저장된 결과(result)
    """
    report, first = body["report"], body["change_kind"] == "baseline"

    def at_most(key: str, limit: float, unit: str) -> tuple[str, str]:
        value = _number(report.get(key))
        if value is None or value <= 0:  # 시간과 크기가 0 이하면 잘못 잰 것
            return "not_measured", BAD_VALUE
        return "pass" if value <= limit + EPS else "fail", f"{value:.3f}{unit}, 상한 {limit}{unit}"

    mine, simple = ({"miss10": report.get(f"{x}miss10"), "lo": report.get(f"{x}{y}lo"), "hi": report.get(f"{x}{y}hi")} for x, y in (("", "miss10_"), ("random_", "")))
    diff, leak, least = report.get("simple_diff"), _number(report.get("leak_overlap")), _gate_of(body["version_label"])[1]
    out = dict.fromkeys(("random", "recall", "leak"), ("not_measured", BAD_VALUE))
    if _miss_ok(simple) and isinstance(diff, dict) and _within(diff.get("mean"), -1) and _range_ok(diff, -1):  # 놓침의 차이(모델 - 단순 규칙)
        out["random"] = "pass" if diff["hi"] < -EPS else "fail", f"놓침 차이의 구간 위쪽 {100 * diff['hi']:+.3f}%포인트"
    if _miss_ok(mine):
        out["recall"] = "pass" if 1 - mine["miss10"] >= least - EPS else "fail", f"{100 * (1 - mine['miss10']):.3f}, 최소 {100 * least:.0f}"
    if leak is not None and leak >= 0:
        out["leak"] = "pass" if leak == 0 else "fail", f"{leak}건"
    domains = report.get("domain_json") if isinstance(report.get("domain_json"), dict) else {}
    lost = [name for name in PART_NAMES["domain"] if not _miss_ok(domains.get(name))]
    out["domain_values"] = ("not_measured", f"{', '.join(lost)}: {BAD_VALUE}") if lost else ("pass", "")
    if first:
        out |= dict.fromkeys(("champion", "domain_champion"), ("not_applicable", "첫 판"))
    else:
        old, stored = _champion_values(report, base), (base or {}).get("domains")
        out["champion"] = _not_worse(mine, old), f"저장된 현행 판의 놓침 {old['miss10']}, 구간 위쪽 {old['hi']}"
        each = {name: _not_worse(domains.get(name), stored.get(name) if isinstance(stored, dict) else None) for name in PART_NAMES["domain"]}
        state = next((s for s in ("fail", "not_measured") if s in each.values()), "pass")
        out["domain_champion"] = state, ", ".join(name for name, s in each.items() if s == state)
    out |= {"p95": at_most("p95_ms", P95_MAX_MS, "ms"), "memory": at_most("memory_mb", MEMORY_MAX_MB, "MB"), "image": at_most("image_mb", IMAGE_MAX_MB, "MB")}
    out["train_seconds"] = at_most("train_seconds", TRAIN_MAX_SECONDS, "초") if body["change_kind"] in TRAINED else ("not_applicable", "학습하지 않음")
    if _needs_parts(body["version_label"]):
        out["unseen"] = _unseen_state(report) if body["change_kind"] in TRAINED and not first else ("not_applicable", "첫 판이거나 학습하지 않음")
    return out


def _unseen_state(report: dict) -> tuple[str, str]:
    """처음 보는 분야: 앞 판과의 recall 차이의 구간이 여유 아래로 내려가면 탈락. 여유가 정한 것과 다르거나 도메인이 빠지면 못 잰 것"""
    got = _unseen_of(report)
    if got is None or _number(report.get("unseen_margin")) != UNSEEN_MARGIN or set(got["domains"]) != set(PART_NAMES["domain"]) or not _kinds_ok(got):
        return "not_measured", BAD_VALUE
    return "pass" if got["diff"]["lo"] >= -UNSEEN_MARGIN - EPS else "fail", f"차이의 구간 아래쪽 {100 * got['diff']['lo']:+.3f}%포인트, 여유 {100 * UNSEEN_MARGIN:g}%포인트"


def _kinds_ok(got: dict) -> bool:
    """종류 셋과 '도구와 방법을 모은 것'이 다 있고 문제 수가 서로 맞는가. 빠지면 도구와 방법이 낮은 것을 볼 수 없음"""
    asked = {k: v["questions"] for k, v in got["kinds"].items()}
    return set(asked) == {*PART_NAMES["kind"], TOOLS_AND_METHODS} and asked[TOOLS_AND_METHODS] == asked["package"] + asked["method"] \
        and got["questions"] == asked["task"] + asked[TOOLS_AND_METHODS] == sum(v["questions"] for v in got["domains"].values())


def _unseen_of(report: dict) -> dict | None:
    """보고의 unseen(judge/evaluate.py). 하나라도 꼴이 다르면 None"""
    def one(s: object) -> dict | None:
        if not isinstance(s, dict) or not isinstance(s.get("diff"), dict):
            return None
        asked, groups, d = s.get("questions"), s.get("groups"), s["diff"]
        good = type(asked) is int and type(groups) is int and _number(asked) is not None and 1 <= groups <= asked and _within(s.get("recall"), 0) \
            and _within(s.get("champion_recall"), 0) and _within(d.get("mean"), -1) and _range_ok(d, -1)
        return {**{k: s[k] for k in ("questions", "groups", "recall", "champion_recall")}, "diff": {k: d[k] for k in ("mean", "lo", "hi")}} if good else None
    given = report.get("unseen")
    whole, out = one(given), {}
    for part in ("domains", "kinds"):
        each = given.get(part) if isinstance(given, dict) else None
        out[part] = {str(k): one(v) for k, v in each.items()} if isinstance(each, dict) else {}
    return None if whole is None or any(None in v.values() for v in out.values()) else {**whole, **out}


def _miss_ok(s: object) -> bool:
    """놓침 하나와 그 구간이 모두 0~1 의 숫자인가"""
    return isinstance(s, dict) and _within(s.get("miss10"), 0) and _range_ok(s, 0)


def _champion_values(report: dict, base: dict | None) -> dict[str, float | None]:
    """견줄 현행 판의 {miss10, lo, hi}. 서버가 저장한 값. 보고의 값이 반올림만큼만 다르면 반올림 전인 보고의 값을 씀(게이트와 판정이 갈리지 않게)"""
    said = {k: _number(report.get(f"champion_{k}")) for k in ("miss10", "lo", "hi")}
    stored = {k: _number((base or {}).get(c)) for k, c in (("miss10", "miss10"), ("lo", "miss10_lo"), ("hi", "miss10_hi"))}
    return {k: said[k] if None not in (said[k], v) and abs(said[k] - v) <= STORED_HALF else v for k, v in stored.items()}


def _wrong_champion(body: dict, base: dict | None) -> list[str]:
    """보고에 적힌 현행 판의 값이 서버가 저장한 것과 다름. 첫 판과 재기 전에 멈춘 판에는 그 값이 없음"""
    if body["change_kind"] == "baseline" or body["stage_reached"] == "train":
        return []
    said, stored = [_number(body["report"].get(f"champion_{k}")) for k in ("miss10", "lo", "hi")], list(_champion_values(body["report"], base).values())
    return [] if said == stored else [f"보고에 적힌 현행 판의 놓침과 구간 {said} 이 저장된 값 {stored} 과 다름"]


def _not_worse(mine: object, base: object) -> str:
    """놓침이 견준 판보다 높지 않거나 두 구간이 겹치면 통과"""
    if not (_miss_ok(mine) and _miss_ok(base)):
        return "not_measured"
    return "pass" if mine["miss10"] <= base["miss10"] + EPS or mine["lo"] <= base["hi"] + EPS else "fail"


def _cell_reasons(body: dict, states: dict[str, tuple[str, str]]) -> list[str]:
    """보고에 적힌 글자가 숫자와 어긋난 칸과, 통과라고 보낸 보고에서 숫자로 통과를 보이지 못한 칸. 재기 전에(train) 멈춘 판은 칸이 비어 있으므로 숫자로 탈락인 것만"""
    cells, claims = body["report"].get("cells") or {}, body["exit_code"] == 0 and body["stage_reached"] == "done"
    return [f"{CELL_NAMES[c]}: 보고에는 {STATE_WORDS.get(str(cells.get(c)), '없음')}, 숫자로는 {STATE_WORDS[state]}({detail})"
            for c, (state, detail) in states.items()
            if (cells.get(c) != state or (claims and state == "not_measured")) and (body["stage_reached"] != "train" or state == "fail")]


def _wrong_files(body: dict) -> list[str]:
    """정한 것과 다른 게이트 파일이나 시험 묶음으로 잰 것. 보고를 만든 곳(body)과 잰 곳(report)의 해시를 둘 다 봄. 안쪽은 칸이 없을 때만 넘기고, 적혀 있으면 빈 값도 틀린 것"""
    want = {"gate_spec_sha": ("게이트 파일", _gate_of(body["version_label"])[0]), "devset_sha": ("시험 묶음", DEVSET_SHA)}
    return [f"{name}의 해시가 정한 것과 다름(정한 것 {sha[:8]}, 보고 {str(got)[:8] or "빈 값"})" for key, (name, sha) in want.items()
            for got in [body[key], *([body["report"][key]] if key in body["report"] else [])] if got != sha]


def _part_state(diff: dict) -> str:
    """차이의 숫자로 정한 상태. judge/evaluate.py 의 slice_result 와 같은 규칙"""
    return "fail" if diff["hi"] < -EPS else "warn" if diff["mean"] < -PART_WARN_DROP - EPS else "pass"


def _disagreements(report: dict) -> list[str]:
    """부분마다 보고에 적힌 상태가 숫자와 어긋난 것"""
    return [f"{r['name']}: 보고에는 {STATE_WORDS[r['said']]}, 숫자로는 {STATE_WORDS[r['state']]}(차이 {100 * r['diff']['mean']:+.1f}%포인트, {100 * r['diff']['lo']:+.1f}~{100 * r['diff']['hi']:+.1f})"
            for r in _rows(report) if r["diff"] and r["said"] != r["state"]]


def _too_slow(report: dict) -> bool:
    return (_number(report.get("rank200_p95_ms")) or 0) > RANK200_MAX_MS


def parts_of(report: dict) -> dict:
    """보고의 slices(judge/evaluate.py) → 화면에 보일 부분마다의 값. 꼴이 다른 것은 버리고, 못 잰 숫자는 None. 상태는 숫자로 다시 정한 것"""
    rows = [{k: v for k, v in r.items() if k != "said"} for r in _rows(report)]
    return {"interval": _number(report.get("slice_interval")), "rank200_p95_ms": _number(report.get("rank200_p95_ms")), "rows": rows, "unseen": _unseen_of(report)}


def _rows(report: dict) -> list[dict]:
    """부분마다의 줄. said 는 보고에 적힌 상태, state 는 차이가 있으면 숫자로 정한 상태"""
    rows, given = [], report.get("slices")
    for part in ("domain", "kind"):
        named = given.get(part) if isinstance(given, dict) else None
        for name, s in (named.items() if isinstance(named, dict) else ()):
            if not isinstance(s, dict):
                continue
            d = s.get("diff") if isinstance(s.get("diff"), dict) else {}
            diff = {k: _number(d.get(k)) for k in ("mean", "lo", "hi")}
            diff = None if None in diff.values() else diff
            said = s.get("state") if s.get("state") in PART_STATES else "not_measured"
            rows.append({"part": part, "name": str(name), "said": said, "state": _part_state(diff) if diff else said,
                         **{k: _number(s.get(k)) for k in ("questions", "groups", "recall", "lo", "hi", "champion_recall")},
                         "diff": diff})
    return rows


def _needs_parts(label: str) -> bool:
    """R6 부터의 판인가. 숫자 셋으로 읽히지 않는 이름은 새 판으로 봄(빠진 보고를 옛 판이라며 받지 않게)"""
    number = _version(label)
    return number is None or number > LAST_WITHOUT_PARTS


def _parts_measured(report: dict, first: bool) -> bool:
    """여덟 부분의 값과 후보 200개의 p95 가 모두 있고 맞는 꼴인가. first: 견줄 판이 없는 첫 판이라 차이가 없음"""
    cells, given = report.get("cells") or {}, report.get("slices")
    if cells.get("slices") != ("not_applicable" if first else "pass") or cells.get("rank200") != "pass":
        return False
    p95 = _number(report.get("rank200_p95_ms"))
    if p95 is None or p95 <= 0 or _number(report.get("slice_interval")) != PART_INTERVAL:  # 더 넓은 구간이면 내려간 부분이 가려짐
        return False
    if not isinstance(given, dict) or set(given) != set(PART_NAMES):
        return False
    return all(isinstance(given[part], dict) and set(given[part]) == set(names) and all(_part_ok(s, first) for s in given[part].values())
               for part, names in PART_NAMES.items())


def _part_ok(s: object, first: bool) -> bool:
    if not isinstance(s, dict) or s.get("state") not in (("not_applicable",) if first else ("pass", "warn", "fail")):  # 숫자와 맞는지는 _disagreements 가 봄
        return False
    asked, groups = s.get("questions"), s.get("groups")
    if type(asked) is not int or type(groups) is not int or _number(asked) is None or not 1 <= groups <= asked:
        return False
    if not _within(s.get("recall"), 0) or not _range_ok(s, 0):
        return False
    d = s.get("diff")
    return first or (_within(s.get("champion_recall"), 0) and isinstance(d, dict) and _within(d.get("mean"), -1) and _range_ok(d, -1))


def _within(value: object, least: int) -> bool:
    """least~1 의 숫자인가. 평균을 내며 생기는 끝자리 차이는 넘김"""
    n = _number(value)
    return n is not None and least - 1e-9 <= n <= 1 + 1e-9


def _range_ok(s: dict, least: int) -> bool:
    return _within(s.get("lo"), least) and _within(s.get("hi"), least) and s["lo"] <= s["hi"]


def save(db: Db, version_id: int, body: dict) -> Verdict:
    """결과를 남기고 판정을 돌려준다. 다시 보고한 판이면 앞의 것을 덮어쓴다(그래도 되는지는 M15 가 본다)."""
    report = body["report"]
    base = result(db, body["base_version_id"]) if body["base_version_id"] is not None else None
    states = _cell_states(body, base)
    verdict = judge(body["stage_reached"], body["exit_code"], report, states)
    values = {k: _number(report.get(k)) for k in NUMBERS}
    domains, parts = report.get("domain_json"), parts_of(report)
    if isinstance(domains, dict) and domains and parts["rows"]:
        domains = {**domains, PARTS: parts}
    reasons = list(report.get("reasons") or [])
    if _too_slow(report) and (report.get("cells") or {}).get("rank200") != "fail":
        reasons.append(f"후보 200개의 응답 시간 p95 {report['rank200_p95_ms']:.1f}ms 가 상한 {RANK200_MAX_MS}ms 를 넘음")
    if verdict == "passed" and _needs_parts(body["version_label"]) and not _parts_measured(report, body["change_kind"] == "baseline"):
        verdict = "held"
        reasons.append(NO_PARTS)
    if wrong := _wrong_files(body) + _wrong_champion(body, base) + _cell_reasons(body, states) + _disagreements(report):  # 탈락은 숫자가 이미 정함. 그 밖에는 글자, 해시, 현행 판의 값이 어긋난 보고를 받지 않음
        verdict = "held" if verdict == "passed" else verdict
        reasons += wrong
    row = dict(gate_spec_sha=body["gate_spec_sha"], devset_sha=body["devset_sha"], stage_reached=body["stage_reached"],
               verdict=verdict, model_sha256=body.get("model_sha256"),
               model_from_version_id=body.get("model_from_version_id"), **values,
               domain_json=_json(domains), cells_json=_json(report.get("cells")),
               reasons="\n".join(map(str, reasons)) or None)
    db.run("DELETE FROM judge_gate_result WHERE engine_version_id = %s", version_id)
    db.insert("judge_gate_result", engine_version_id=version_id, **row)
    if verdict == "passed" and hold_reason(db, version_id):
        verdict = "held"
        db.run("UPDATE judge_gate_result SET verdict = 'held' WHERE engine_version_id = %s", version_id)
    return verdict


def _json(value: object) -> str | None:
    return json.dumps(_finite(value), ensure_ascii=False) if value else None


def _finite(value: object) -> object:
    """NaN 과 무한대는 JSON 이 아니라 읽는 쪽이 깨질 수 있어 null 로 적음"""
    if isinstance(value, dict):
        return {k: _finite(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_finite(v) for v in value]
    return None if isinstance(value, float) and (value != value or abs(value) == float("inf")) else value


def hold_reason(db: Db, version_id: int) -> str | None:
    """G8 판정 지점. 보류할 까닭이 없으면 None."""
    return db.scalar("SELECT hold_reason FROM v_gate_g8_live WHERE engine_version_id = %s", version_id)


def result(db: Db, version_id: int) -> dict | None:
    row = db.one("SELECT * FROM judge_gate_result WHERE engine_version_id = %s", version_id)
    if row:
        row["domains"] = json.loads(row.pop("domain_json") or "null")
        row["parts"] = row["domains"].pop(PARTS, None) if isinstance(row["domains"], dict) else None
        row["cells"] = json.loads(row.pop("cells_json") or "null")
        row["reasons"] = (row["reasons"] or "").splitlines()
    return row
