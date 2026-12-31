"""셋업 구성 과정 기록과 기술부채 지표(이슈 #117 할 일 2·4, docs/intent.md 1절 셋업 판 고정·4절 ⑥).

    python -m fogmap.buildlog check 구성기록.jsonl 묶음정의.json 조사기록.jsonl [--record 기록2.jsonl] [--repo 저장소]
    python -m fogmap.buildlog debt  구성기록.jsonl 묶음정의.json 조사기록.jsonl [--record …] [--repo …] [--json]

끝 코드: 0 통과, 1 거부(기록·정의에 문제), 2 파일을 열 수 없음

구성 과정 기록은 조사 기록(fogmap/record.py)과 따로 두는 파일이다. 셋업(묶음 정의) 한 판에 한 파일, JSON Lines로
한 줄에 사건 하나. 조사 기록과 묶음 정의는 읽기만 하고 그 형식은 바꾸지 않는다.

모든 사건에 들어가는 칸
- seq: 1, 2, 3 … (빠짐·겹침·뒤바뀜 없이)
- setup, setup_version: 묶음 정의의 bundle(이름)·version(셋업 판). 파일 안에서 모두 같고 정의와 같아야 함(판 고정)
- step: 단계(STEPS), result: 그 단계에서 쓸 수 있는 결과
- by: "rule:…", "ai:…", "human:…", at: 날짜 또는 날짜와 시각(조사 기록과 같은 꼴)
- component: 묶음 정의의 구성 이름(smoke만 빼고). smoke는 components(검사에 든 구성 이름 목록)
- from: 어느 조사 기록 항목에서 왔나 {"run": 조사 이름, "seq": 사건 번호, "item": 항목 번호}.
  고른 구성(pick이 있는 구성)의 choose·version·fit·fail·fix에는 꼭 있어야 함. 그 run은 구성의 고름 조사,
  seq는 그 조사 기록에 있는 사건(양의 정수), 그 사건의 item은 구성의 고른 항목. 고름 면제 구성(repo_path: 이 저장소의
  스킬·분야 부품)은 조사 기록 항목이 없어 from을 쓰지 않음. smoke는 from을 쓰지 않음(구성 이름으로 이어짐)

단계(STEPS)와 더 들어가는 칸
- choose / compared: 이 자리에 견준 대안. alternatives(조사 기록 항목 번호 목록, 하나 이상). 대안마다 같은 조사
  기록에 고르지 않은 까닭이 있어야 함: 마지막 고름 결정이 unpicked, 거르기 drop, 쓸모없음 판정(useful false) 중
  하나이고 reason이 있음. 까닭은 조사 기록의 글을 그대로 쓰고 여기 다시 적지 않음. 지금 고른 항목은 대안이 아님
- version / pinned | unpinned: 판 고르기. target(설치·실행하는 것의 이름), version(판), origin({"url", "seen"}:
  판을 확인한 공식 주소와 본 날짜), reason(왜 이 판). pinned는 정확한 판만(범위·latest·* 안 됨). 묶음 정의에
  package나 run.image가 있으면 구성마다 마지막 version 사건의 target·version이 그것과 같아야 함(기록과 묶음이
  어긋나지 않게). 앞선 version 사건(예: 실패한 1.4.1 → 고친 1.4.2)은 이력으로 남기고 정의와 견주지 않음
  정확한 판(pinned로 인정하는 것)
  · 패키지(package.registry가 npm·pypi 등): 그 저장소의 정확한 판 꼴(묶음 정의 규칙과 같음)
  · 그 밖(컨테이너 이미지 태그 등): sha256 다이제스트(sha256:64자리 16진수, 가장 단단함), 또는 숫자 세 자리 판
    태그(1.4.2, v1.4.2, 뒤에 -alpine·-rc1 같은 꼬리 허용)
  · 인정하지 않음: 같은 이름에 다른 판이 올라오는 움직이는 태그. latest·stable·main·master·rolling·edge·
    nightly·lts처럼 숫자 판이 없는 태그, 1·1.4·3-alpine처럼 세 자리가 안 되는 태그. 이런 판은 unpinned로 적고
    기술부채 지표의 판 고정에서 빠짐
- fit / changed: 부품끼리 맞추며 바꾼 것. with(맞춘 상대 구성 이름 목록, 하나 이상), change(무엇을 바꿨나), reason
- fail / failed: 실패. problem(무엇이 안 됐나)
- fix / fixed: 고침. fixes(같은 구성의 앞선 fail 사건 seq, 양의 정수. 한 실패는 한 번만 고침), change, reason
  참조 번호(from.seq, fixes)가 양의 정수가 아니면(목록·글·0·참거짓 등) 찾아보기 전에 거부
- smoke / passed | failed | skipped: 띄워 보기 검사 결과(fogmap.up의 결과와 같은 값). components, where(돌린 곳,
  예 "gitlab-runner"), line(결과 한 줄). 이 모듈은 기록 꼴만 다루고 컨테이너를 띄우지 않음(smoke_from_up 참고)

기술부채 지표(debt): 고른 구성마다 넷을 보고, 넷이 다 있는 구성의 비율
- 고른 이유: 조사 기록에서 그 항목의 마지막 고름 결정이 picked이고 reason이 있음
- 대안: choose 사건에 받아들여진 대안이 하나 이상
- 판 고정: 그 구성의 마지막 version 사건이 pinned
- 검사 통과: 그 구성이 든 마지막 smoke가 passed이고, 그 구성의 마지막 version·fit·fix보다 뒤(바꾼 뒤 다시 검사).
  다른 구성이 이 구성에 맞춰 바꾼 fit(with에 이 구성)도 이 구성의 바꿈으로 셈
  그 구성의 마지막 fail보다도 뒤여야 함(검사 통과 뒤 실패가 오면 다시 통과하기 전까지 인정하지 않음)
비율은 두 기준을 함께 낸다(이름을 붙여).
- 고른 구성 기준(ratio, total): 고름 면제 구성은 분모에 넣지 않고 따로 적음(exempt)
- 전체 구성 기준(all_ratio, all_total): 묶음 정의의 구성 전체가 분모. 고름 면제 구성은 고른 이유·대안이 없어 다 있는 구성이 못 됨
고치지 않은 실패(fix가 없는 fail)는 따로 적는다.
기록·정의에 문제가 하나라도 있으면 지표를 내지 않는다(문제를 숨긴 숫자를 만들지 않음).
"""

import argparse
import json
import os
import re
import sys

from .bundle import (CTRL_RE, IMAGE_RE, REGISTRIES, REPO, _origin_problems, _secret_hits, _strings, _text,
                     check_definition, load_definition)
from .check import file_written_at, valid_date
from .count import _pct
from .record import BY_RE, load

STEPS = {
    "choose": ({"compared"}, ["component", "alternatives"]),
    "version": ({"pinned", "unpinned"}, ["component", "target", "version", "origin", "reason"]),
    "fit": ({"changed"}, ["component", "with", "change", "reason"]),
    "fail": ({"failed"}, ["component", "problem"]),
    "fix": ({"fixed"}, ["component", "fixes", "change", "reason"]),
    "smoke": ({"passed", "failed", "skipped"}, ["components", "where", "line"]),
}
COMMON = ["seq", "setup", "setup_version", "step", "result", "by", "at"]
OPTIONAL = {"from", "note"}
FROM_STEPS = {"choose", "version", "fit", "fail", "fix"}
TEXT_FIELDS = {"component", "target", "reason", "change", "problem", "where", "line", "note"}
# 정확한 판이 아닌 것: 범위 글자(^ ~ < > = * | 공백), latest, x 자리(1.x, 1.2.X)
LOOSE_RE = re.compile(r"[\^~<>=*|\s]|^latest$|(?:^|\.)[xX](?:\.|$)", re.I)
# 패키지가 아닌 대상(이미지 태그 등)에서 정확한 판으로 인정하는 꼴: 다이제스트 또는 숫자 세 자리 판(+꼬리)
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
FULL_VERSION_RE = re.compile(r"^v?\d+\.\d+\.\d+(?:[-+._][A-Za-z0-9][A-Za-z0-9._+-]*)?$")
CHECKS = ["reason", "alternatives", "pinned", "smoke"]
CHECK_NAMES = {"reason": "고른 이유", "alternatives": "대안", "pinned": "판 고정", "smoke": "검사 통과"}


# ---------------------------------------------------------------- 읽기

def _components(defn):
    """묶음 정의의 구성: {이름: {"run": 고름 조사, "seq": 고름 사건, "item": 항목} 또는 None(고름 면제)}."""
    out = {}
    for c in defn.get("components", []) if isinstance(defn, dict) else []:
        if not isinstance(c, dict) or not isinstance(c.get("name"), str):
            continue
        pick = c.get("pick")
        if isinstance(pick, dict):
            out[c["name"]] = {"run": pick.get("run", defn.get("run")), "seq": pick.get("seq"),
                              "item": pick.get("item"), "def": c}
        else:
            out[c["name"]] = None
    return out


def _by_run(records):
    """조사 기록들 → {run: {seq: 사건}}."""
    out = {}
    for rows in records:
        events = {ev["seq"]: ev for _, ev, _ in rows if isinstance(ev, dict) and isinstance(ev.get("seq"), int)}
        for ev in events.values():
            out.setdefault(ev.get("run"), {})[ev["seq"]] = ev
    return out


def _last_pick(events, item):
    return max((e for e in events.values() if e.get("step") == "pick" and e.get("item") == item),
               key=lambda e: e["seq"], default=None)


def _why_not(events, item):
    """조사 기록에서 항목을 고르지 않은 까닭 (단계, 이유) 또는 None."""
    last = _last_pick(events, item)
    if last is not None and last.get("result") == "unpicked" and _text(last.get("reason")):
        return "pick", last["reason"]
    for e in sorted(events.values(), key=lambda e: e["seq"]):
        if e.get("item") != item or not _text(e.get("reason")):
            continue
        if e.get("step") == "filter" and e.get("result") == "drop":
            return "filter", e["reason"]
        if e.get("step") == "judge" and e.get("useful") is False:
            return "judge", e["reason"]
    return None


def _image_parts(image):
    m = IMAGE_RE.match(image) if isinstance(image, str) else None
    if not m:
        return None
    name = (m["domain"] + "/" if m["domain"] else "") + m["path"]
    return name, (m["digest"][1:] if m["digest"] else m["tag"])


def _expected(c):
    """묶음 정의에 적힌 설치 대상과 판 (target, version) 또는 None."""
    pkg = c.get("package")
    if isinstance(pkg, dict):
        return pkg.get("name"), pkg.get("version")
    run = c.get("run")
    if isinstance(run, dict):
        return _image_parts(run.get("image"))
    return None


def _exact(version, comp_def):
    if not _text(version) or LOOSE_RE.search(version):
        return False
    pkg = comp_def.get("package") if comp_def else None
    if isinstance(pkg, dict) and pkg.get("registry") in REGISTRIES:
        return bool(REGISTRIES[pkg["registry"]][1].match(version))
    return bool(DIGEST_RE.match(version) or FULL_VERSION_RE.match(version))   # 움직이는 태그(stable 등)는 안 됨


# ---------------------------------------------------------------- 검사

def check_log(log_rows, defn, records, repo=REPO, written_at=None):
    """구성 과정 기록 검사. (문제 목록, 사건 목록). records: 조사 기록 rows 목록(첫째가 정의의 run, 나머지는 runs)."""
    problems = []
    first, more = (records[0] if records else []), [(r, None) for r in records[1:]]
    p, _ = check_definition(defn, first, written_at, repo, more)
    problems += [f"묶음 정의: {x}" for x in p]
    comps = _components(defn)
    runs = _by_run(records)
    events = []
    for no, ev, err in log_rows:
        if err:
            problems.append(f"{no}번 줄: 읽을 수 없음({err})")
        else:
            events.append(ev)
    if not log_rows:
        problems.append("구성 과정 기록에 사건이 없음")
    setup, version = defn.get("bundle") if isinstance(defn, dict) else None, \
        defn.get("version") if isinstance(defn, dict) else None
    fails, fixed = {}, set()
    for n, ev in enumerate(events, 1):
        who = f"사건 {ev.get('seq', n)}"
        problems += _event_problems(who, n, ev, setup, version, comps, runs, fails, fixed)
    problems += _final_version_problems(events, comps)
    return problems, events


def _final_version_problems(events, comps):
    """구성마다 마지막 version 사건만 묶음 정의의 판과 견줌(앞선 판은 실패·고침 이력으로 보존)."""
    last = {}
    for n, ev in enumerate(events, 1):
        if ev.get("step") == "version" and isinstance(ev.get("component"), str) and {"target", "version"} <= set(ev):
            last[ev["component"]] = (f"사건 {ev.get('seq', n)}", ev)
    out = []
    for name, (who, ev) in last.items():
        comp = comps.get(name)
        want = _expected(comp["def"]) if comp else None
        if want and (ev["target"], ev["version"]) != want:
            out.append(f"{who}: 마지막 판 target·version({ev['target']} {ev['version']})이 "
                       f"묶음 정의({want[0]} {want[1]})와 다름")
    return out


def _pos_int(x):
    return type(x) is int and x >= 1


def _event_problems(who, n, ev, setup, version, comps, runs, fails, fixed):
    out = []
    if ev.get("seq") != n or type(ev.get("seq")) is not int:
        out.append(f"{who}: seq가 {n}이어야 함(1부터 빠짐·겹침 없이)")
    step = ev.get("step")
    if not isinstance(step, str) or step not in STEPS:   # 목록·객체는 찾아보기 전에 거부(프로그램 오류 대신)
        return out + [f"{who}: 모르는 단계 {step}"]
    results, need = STEPS[step]
    if step == "fail" and _pos_int(ev.get("seq")):   # 칸이 틀린 실패도 실패로 둬서 뒤 fix에 문제가 겹쳐 나오지 않게
        fails[ev["seq"]] = ev.get("component")
    for k in COMMON + need:
        if k not in ev:
            out.append(f"{who}: {k} 칸이 없음")
    extra = set(ev) - set(COMMON) - set(need) - OPTIONAL
    out += [f"{who}: {step} 사건에 모르는 칸 {k}" for k in sorted(extra)]
    if out:
        return out
    if ev["result"] not in results:
        out.append(f"{who}: {step}의 결과는 {', '.join(sorted(results))} 중 하나(받은 값 {ev['result']})")
    if ev["setup"] != setup or ev["setup_version"] != version or type(ev["setup_version"]) is not int:
        out.append(f"{who}: setup·setup_version이 묶음 정의의 bundle·version({setup}, 판 {version})과 다름(셋업 판 고정)")
    if not (isinstance(ev["by"], str) and BY_RE.match(ev["by"])):
        out.append(f"{who}: by가 rule:/ai:/human: 으로 시작하지 않음")
    if not valid_date(ev["at"]):
        out.append(f"{who}: at이 날짜(시각) 꼴이 아님")
    for k in TEXT_FIELDS & set(ev):
        if not _text(ev[k]):
            out.append(f"{who}: {k}가 비어 있지 않은 글이 아님")
    for path, s in _strings(ev, ""):
        if CTRL_RE.search(s):
            out.append(f"{who}: {path}에 줄바꿈·제어 글자")
        for label, hit in _secret_hits(s):
            out.append(f"{who}: {path}에 비밀값 모양({label}: {hit[:6]}…)")
    if out:
        return out
    if step == "smoke":
        return out + _smoke_problems(who, ev, comps)
    name = ev["component"]
    if name not in comps:
        return out + [f"{who}: 구성 {name}이 묶음 정의에 없음"]
    comp = comps[name]
    out += _from_problems(who, ev, comp, runs)
    if step == "choose" and comp is None:
        out.append(f"{who}: 고름 면제 구성({name})은 조사 기록의 대안이 없음")
    elif step == "choose":
        out += _alt_problems(who, ev["alternatives"], comp, runs.get(comp["run"], {}))
    elif step == "version":
        out += _version_problems(who, ev, comp)
    elif step == "fit":
        w = ev["with"]
        if not (isinstance(w, list) and w and all(isinstance(x, str) and x in comps and x != name for x in w)):
            out.append(f"{who}: with는 이 구성이 아닌 묶음 정의의 구성 이름 목록(하나 이상)이어야 함")
    elif step == "fix":
        f = ev["fixes"]
        if not _pos_int(f):
            out.append(f"{who}: fixes는 앞선 실패 사건 번호(양의 정수)여야 함(받은 값 {f!r})")
        elif fails.get(f) != name:
            out.append(f"{who}: fixes {f}가 같은 구성({name})의 앞선 실패(fail) 사건이 아님")
        elif f in fixed:
            out.append(f"{who}: 실패 사건 {f}를 이미 고침(한 실패는 한 번만 고침)")
        else:
            fixed.add(f)
    return out


def _from_problems(who, ev, comp, runs):
    f = ev.get("from")
    if comp is None:
        return [f"{who}: 고름 면제 구성은 조사 기록 항목이 없어 from을 쓰지 않음"] if "from" in ev else []
    if f is None:
        return [f"{who}: from이 없음(어느 조사 기록 항목에서 왔는지 이어야 함)"]
    if not (isinstance(f, dict) and set(f) == {"run", "seq", "item"}):
        return [f"{who}: from은 {{\"run\", \"seq\", \"item\"}} 꼴이어야 함"]
    if not _pos_int(f["seq"]):
        return [f"{who}: from.seq는 조사 기록 사건 번호(양의 정수)여야 함(받은 값 {f['seq']!r})"]
    if f["run"] != comp["run"]:
        return [f"{who}: from.run({f['run']})이 이 구성의 고름 조사({comp['run']})가 아님"]
    src = runs.get(f["run"], {}).get(f["seq"])
    if src is None:
        return [f"{who}: 조사 {f['run']} 기록에 seq {f['seq']} 사건이 없음"]
    if f["item"] != comp["item"] or src.get("item") != comp["item"]:
        return [f"{who}: from 사건(seq {f['seq']})의 항목이 이 구성의 고른 항목 {comp['item']}이 아님"]
    return []


def _alt_problems(who, alts, comp, events):
    if not (isinstance(alts, list) and alts and all(type(a) is int and a >= 1 for a in alts)):
        return [f"{who}: alternatives는 항목 번호(1 이상의 정수) 목록(하나 이상)이어야 함"]
    out = []
    if len(set(alts)) != len(alts):
        out.append(f"{who}: alternatives에 같은 항목이 두 번")
    for a in alts:
        if a == comp["item"]:
            out.append(f"{who}: 대안 {a}는 이 구성의 고른 항목")
            continue
        last = _last_pick(events, a)
        if last is not None and last.get("result") == "picked":
            out.append(f"{who}: 대안 {a}는 지금 고른 항목(대안이 아님)")
        elif not any(e.get("item") == a for e in events.values()):
            out.append(f"{who}: 대안 {a}가 조사 기록에 없는 항목")
        elif _why_not(events, a) is None:
            out.append(f"{who}: 대안 {a}를 고르지 않은 까닭(unpicked·drop·쓸모없음 판정의 reason)이 조사 기록에 없음")
    return out


def _version_problems(who, ev, comp):
    out = _origin_problems(who, "version", ev["origin"])
    pinned = ev["result"] == "pinned"
    cdef = comp["def"] if comp else None
    if pinned and not _exact(ev["version"], cdef):
        out.append(f"{who}: pinned인데 version({ev['version']})이 정확한 판이 아님(범위·latest·* 안 됨, "
                   f"이미지 태그는 sha256 다이제스트나 1.4.2 꼴 판만. stable·main 같은 움직이는 태그는 unpinned)")
    return out


def _smoke_problems(who, ev, comps):
    out = []
    c = ev["components"]
    if not (isinstance(c, list) and c and all(isinstance(x, str) for x in c)):
        return [f"{who}: components는 구성 이름 목록(하나 이상)이어야 함"]
    if len(set(c)) != len(c):
        out.append(f"{who}: components에 같은 구성이 두 번")
    out += [f"{who}: 구성 {x}이 묶음 정의에 없음" for x in c if x not in comps]
    if "from" in ev:
        out.append(f"{who}: smoke는 from을 쓰지 않음(components로 이어짐)")
    return out


# ---------------------------------------------------------------- 지표

def debt(events, defn, records):
    """기술부채 지표. 검사를 통과한 기록에만 쓴다(check_log 먼저)."""
    comps = _components(defn)
    runs = _by_run(records)
    rows, exempt = [], []
    for name, comp in comps.items():
        if comp is None:
            exempt.append(name)
            continue
        evs = runs.get(comp["run"], {})
        mine = [e for e in events if e.get("component") == name]
        last_pick = _last_pick(evs, comp["item"])
        reason = last_pick is not None and last_pick.get("result") == "picked" and _text(last_pick.get("reason"))
        alts = sorted({a for e in mine if e["step"] == "choose" for a in e["alternatives"]})
        versions = [e for e in mine if e["step"] == "version"]
        pinned = bool(versions) and versions[-1]["result"] == "pinned"
        changed = max((e["seq"] for e in events if (e.get("component") == name and e["step"] in ("version", "fit", "fix"))
                       or (e["step"] == "fit" and name in e["with"])), default=0)   # 상대가 맞춰 바꾼 것도 바뀜
        smokes = [e for e in events if e["step"] == "smoke" and name in e["components"]]
        last_smoke = smokes[-1] if smokes else None
        failed = max((e["seq"] for e in mine if e["step"] == "fail"), default=0)   # 통과 뒤 실패면 다시 통과해야 함
        smoke = last_smoke is not None and last_smoke["result"] == "passed" and last_smoke["seq"] > max(changed, failed)
        have = {"reason": bool(reason), "alternatives": bool(alts), "pinned": pinned, "smoke": smoke}
        rows.append({"component": name, "run": comp["run"], "item": comp["item"],
                     "reason": last_pick.get("reason") if reason else None,
                     "alternatives": [{"item": a, "why_not": _why_not(evs, a)[1]} for a in alts],
                     "version": versions[-1]["version"] if versions else None,
                     "smoke": last_smoke["result"] if last_smoke else None,
                     "smoke_stale": bool(last_smoke and last_smoke["result"] == "passed" and not smoke),
                     "has": have, "missing": [k for k in CHECKS if not have[k]]})
    fixed = {e["fixes"] for e in events if e["step"] == "fix"}
    unfixed = [{"seq": e["seq"], "component": e["component"], "problem": e["problem"]}
               for e in events if e["step"] == "fail" and e["seq"] not in fixed]
    full = sum(1 for r in rows if not r["missing"])
    return {"setup": defn.get("bundle"), "version": defn.get("version"), "total": len(rows), "full": full,
            "ratio": (full / len(rows)) if rows else None,
            "all_total": len(comps), "all_ratio": (full / len(comps)) if comps else None,
            "basis": {"ratio": "고른 구성 기준(고름 면제 빼고)", "all_ratio": "전체 구성 기준(고름 면제 포함)"},
            "components": rows, "exempt": exempt, "unfixed": unfixed}


def debt_text(d):
    lines = [f"셋업 {d['setup']} 판 {d['version']}: 고른 이유·대안·판 고정·검사 통과가 다 있는 구성",
             f"- {d['basis']['ratio']} {d['full']} / {d['total']} ({_pct(d['ratio'])})",
             f"- {d['basis']['all_ratio']} {d['full']} / {d['all_total']} ({_pct(d['all_ratio'])})"]
    for r in d["components"]:
        miss = ", ".join(CHECK_NAMES[k] for k in r["missing"]) or "없음"
        stale = " (검사 통과 뒤에 바뀌거나 실패함, 다시 검사 필요)" if r["smoke_stale"] else ""
        lines.append(f"- {r['component']} (조사 {r['run']} 항목 {r['item']}): 빠진 것 {miss}{stale}")
    if d["exempt"]:
        lines.append(f"고름 면제(고른 구성 기준 분모에 넣지 않음, 전체 구성 기준에는 넣음): {', '.join(d['exempt'])}")
    for u in d["unfixed"]:
        lines.append(f"고치지 않은 실패: 사건 {u['seq']} {u['component']}({u['problem']})")
    return "\n".join(lines)


def smoke_from_up(result, components, where, by, at, setup, version, seq):
    """fogmap.up 결과(dict: status, line)를 smoke 사건으로. 컨테이너를 띄우는 것은 up이 하고 여기서는 꼴만 바꿈."""
    return {"seq": seq, "setup": setup, "setup_version": version, "step": "smoke", "result": result["status"],
            "by": by, "at": at, "components": list(components), "where": where, "line": result["line"]}


# ---------------------------------------------------------------- 명령

def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.buildlog", description="셋업 구성 과정 기록 검사와 기술부채 지표")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pc = sub.add_parser("check", help="구성 과정 기록 검사")
    pd = sub.add_parser("debt", help="검사 뒤 기술부채 지표")
    for p in (pc, pd):
        p.add_argument("log")
        p.add_argument("definition")
        p.add_argument("record")
        p.add_argument("--record", action="append", default=[], dest="more", help="조사 기록이 여럿인 묶음의 다음 기록")
        p.add_argument("--repo", default=str(REPO), help="repo_path를 찾을 저장소(기본: 이 저장소)")
    pd.add_argument("--json", action="store_true", help="지표를 JSON으로")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    paths = [("구성 과정 기록", a.log), ("묶음 정의", a.definition), ("조사 기록", a.record)]
    for label, path in paths + [("조사 기록", m) for m in a.more]:
        if not os.path.isfile(path):
            print(f"{label} 파일을 열 수 없음: {path}. 경로를 확인하세요", file=sys.stderr)
            return 2
    try:
        log_rows = load(a.log)
        records = [load(a.record)] + [load(m) for m in a.more]
        defn = load_definition(a.definition)
    except (OSError, UnicodeDecodeError) as e:
        print(f"파일을 열 수 없음: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"묶음 정의가 JSON이 아님: {e}")
        return 1
    problems, events = check_log(log_rows, defn, records, a.repo, file_written_at(a.record))
    if problems:
        for p in problems:
            print(f"거부: {p}")
        print(f"검사 끝: 문제 {len(problems)}개" + (", 지표를 내지 않음" if a.cmd == "debt" else ""))
        return 1
    if a.cmd == "check":
        print(f"검사 끝: 문제 0개 (사건 {len(events)}개)")
        return 0
    d = debt(events, defn, records)
    print(json.dumps(d, ensure_ascii=False, indent=1) if a.json else debt_text(d))
    return 0


if __name__ == "__main__":
    sys.exit(main())
