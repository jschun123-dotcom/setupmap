"""릴리스의 자료 판 묶기: 가르치는 짝 + 다른 도메인의 기록 + 시험 묶음(결정 082). 셋의 이름을 judge_clean 의 규칙 하나로 맞춤.

    python -m fogmap.judge_bundle --base 정리한_판(a8c177de) --clean C --before-clean F --late 앞_관문_판(12024022) --papers papers.json --hold hold.json … \\
        --others bio=폴더 traffic=폴더 … --used used.jsonl … --exam bio=시험_폴더 traffic=… --writers writers.json --out incoming/judge-data [--teach] [--frozen 고정한_판 [--drop 뺄_문제.json]] [--limits limits.json] [--official 폴더] [--service service/judge --before 앞_판]

- base: 가르치는 짝. 후보의 공개 설명(about)을 붙이고, 저장소를 함께 쓰는 논문들을 한 그룹(group)과 한 묶음(fold)으로 맞춤. 나머지는 그대로
- 시험의 논문, 제외 목록, 마지막 시험 자리(hold)와 저장소를 함께 쓰는 연구는 가르치는 짝에서도 기록에서도 뺌. 논문의 저장소를 모두 보고, 판에 없는 논문을 거쳐 이어진 것까지
- papers: 논문마다 저장소를 모두 아는 파일(judge_more 의 papers.json)
- clean, before-clean: 우주의 정리한 세계와 정리하기 전 세계(뺀 수를 세려고)
- others, used, teach: judge_release pack 과 같음. 기록으로만 넣고, --teach 면 가르치기도 함(R3)
- late: 관문의 우주 문제를 낸 논문의 번호를 읽어 옴. 문제는 정리한 이름으로 새로 만듦
- exam: 시험 도메인의 폴더(purposes.jsonl, used.jsonl). 문제마다 후보 20개를 judge_release 의 규칙으로 만듦
- frozen: 시험 묶음을 새로 만들지 않고 그 판의 것을 바이트 그대로 씀. 가르치는 짝이나 기록만 바꿀 때(TEST_HASH 가 그대로여야 할 때). 시험의 논문과 그룹이 지금 자료와 맞지 않으면 멈춤
- drop: 고정한 시험에서 뺄 문제(논문, 도메인, 종류)와 까닭. 남은 문제는 한 글자도 바꾸지 않음. 첫 배포 전에만 씀. 뺀 기록은 quality.exam_dropped 에 남고 그 판을 고정한 다음 판으로 이어짐
- limits: 이 자료의 알려진 한계. quality.known_limits 에 그대로 적음
- official: 도구 정답을 공식 저장소의 것으로(judge_official pack 의 폴더). 우주와 생명과학에서 공식이 아닌 것은 빼거나 다시 읽은 것으로 바꾸고, 새 도메인에는 더함.
  고친 논문의 도구 줄만 다시 만들고 나머지 줄은 그대로. 새로 안 저장소도 이어 봄. 센 것은 quality.official_tools 에
- service: 그 폴더의 DATA_VERSION, MANIFEST.json, gate.yaml(시험 해시와 도메인)을 새 판으로 바꿈
- before: 앞서 배포한 자료 판의 폴더. 칸마다 누락률과 글 길이를 견주어 MANIFEST.json 의 shape 칸에 적음(judge_shape). service 와 함께
- 시험의 점수는 재지 않음. 화면과 MANIFEST 에는 수와 해시만
"""
import argparse
import json
import random
import re
from collections import Counter
from pathlib import Path

from fogmap import judge_clean as jk
from fogmap import judge_compare as jc
from fogmap import judge_features as jf
from fogmap import judge_hard as jh
from fogmap import judge_mix as jm
from fogmap import judge_new as jn
from fogmap import judge_shape as js
from fogmap import judge_pack as jp
from fogmap import judge_purpose as jq
from fogmap import judge_release as jl

SOURCE = {"task": "Papers with Code", "method": "Papers with Code", "package": "GitHub 의존성"}  # 정답의 출처는 종류로 갈림
NEW_TOOLS = {"traffic": "교통과 도시", "language": "언어와 글", "medical": "의료 영상"}  # 도메인 → judge_official 이 낸 파일의 이름
PERSONAL = {
    "email": r"[\w.+-]+@[\w-]+\.[\w.-]+",
    "phone": r"(?<!\d)(?:\+82[- ]?|0)\d{1,2}[- .]\d{3,4}[- .]\d{4}(?!\d)|\+\d{1,3}[- .]\d{2,4}[- .]\d{3,4}[- .]\d{3,4}",
    "address": r"[가-힣]+(?:시|도|군|구) ?[가-힣0-9]+(?:로|길|동|읍|면) ?\d+|\b\d{1,5} [A-Z][a-z]+ (?:Street|St|Avenue|Ave|Road|Rd)\b",
    "account": r"(?<![\w.])@[A-Za-z][\w.-]{2,}(?![\w./-])",  # @모임/꾸러미 꼴의 npm 이름은 계정이 아님
}


class Names:
    """이름 하나에 꼴 하나. 먼저 넣은 자료의 꼴을 따름"""

    def __init__(self):
        self.kept, self.n = {}, Counter()

    def learn(self, kind, key, shown):
        self.kept.setdefault((kind, jk.one_name(kind, key)), (key, shown))

    def tidy(self, used):
        """{종류: {이름 열쇠: 보이는 이름}} → 정리한 것. 넓은 이름은 빼고, 같은 것은 하나로"""
        out = {}
        for kind, v in used.items():
            keep = {}
            for key, shown in sorted(v.items()):
                one = jk.one_name(kind, key)
                if one in jk.WHY:
                    self.n["broad_answers_removed"] += 1
                    continue
                self.learn(kind, key, shown)
                at = self.kept[kind, one]
                self.n["renamed"] += at[0] != key
                self.n["same_answer_twice"] += at[0] in keep
                keep[at[0]] = at[1]
            if keep:
                out[kind] = keep
        return out


class Official:
    """공식 저장소에서만 온 도구 정답(judge_official pack 의 폴더). repos: 새로 안 저장소 {번호: {저장소}}"""

    def __init__(self, folder):
        self.fixes = {(r["domain"], r["paper"]): r for r in jc._read_jsonl(folder / "우주와_생명과학_고침.jsonl")}
        self.more = {(n, jq.ident(r["title_key"])): r for n, file in NEW_TOOLS.items() for r in jc._read_jsonl(folder / f"{file}.jsonl")}
        self.read, self.repos = {n: v["read"] for n, file in NEW_TOOLS.items() if (v := jm.read(folder / "MANIFEST.json").get(file))}, {}
        for (_, i), r in [*self.fixes.items(), *self.more.items()]:
            if r["repo"]:
                self.repos.setdefault(i, set()).add(r["repo"].lower())

    def of(self, domain, i):
        """바꿀 도구 {열쇠: 보이는 이름}. 빈 것이면 도구를 뺌, None 이면 그대로"""
        r = self.fixes.get((domain, i)) or self.more.get((domain, i))
        return r and {jc.cand_name(s): jc.bare_name(s) for s in r["used"].get("package", {}).values()}

    def change(self, domain, projects):
        """연구들의 도구 정답을 바꿈. 돌려줌: 바꾼 연구의 번호들"""
        done = []
        for i, x in projects.items():
            if (tools := self.of(domain, i)) is not None:
                x["used"] = {**{k: v for k, v in x["used"].items() if k != "package"}, **({"package": tools} if tools else {})}
                done.append(i)
        return done


def retold(base, w, ids):
    """우주의 고친 논문(ids)의 도구 줄만 다시. 틀린 답은 앞 자료와 같은 법으로 뽑음(jn.lines_of). 돌려줌: 줄들"""
    kept = [r for r in base if r["kind"] != "package" or r["paper"] not in ids]
    was = {r["paper"]: r for r in base}
    taught, rng, lines = [i for i in sorted(was) if i in w.p], random.Random(0), []
    common = w.common(taught, "package")
    for i in sorted(set(ids) & set(was)):
        if good := sorted(set(w.p[i]["used"].get("package", ())) - common):
            mine = [j for j in taught if was[j]["fold"] == was[i]["fold"]]
            bad, _ = w.wrong(rng, i, "package", [mine, taught], common, jn.RATIO * len(good))
            lines += [{"id": i, "kind": "package", "name": n, "y": y} for ns, y in ((good, 1), (bad, 0)) for n in ns]
    new = [r for r in jl.pack_rows(w, lines, sorted(set(ids) & set(was)), {}) if r["kind"] == "package"]
    # 논문에 딸린 칸(글, 묶음, 달, 저장소)은 앞 줄의 것 그대로
    return kept + [{**r, **{k: was[r["paper"]][k] for k in ("purpose", "fold", "month", "repo")}} for r in new]


def exam_world(folder, names):
    """시험 도메인의 연구들 → ({번호: 연구}, {번호: 저장소들}, 센 것)"""
    said = {r["title_key"]: r for r in jc._read_jsonl(folder / "purposes.jsonl")}
    out, repos, n = {}, {}, Counter()
    for r in jc._read_jsonl(folder / "used.jsonl"):
        i, p = jq.ident(r["title_key"]), said.get(r["title_key"])
        why = "글이 없음" if not p or len(p["lines"]) != 3 else "분야가 아님" if p.get("field") == "off" else "나온 달이 맞지 않음" if not r["month"] or r["month"] < jm.CUTOFF else None
        n[why or "씀"] += 1
        if not why:
            raw = {k: {jc.cand_name(s): jc.bare_name(s) for s in v.values()} for k, v in r["used"].items() if k in jh.KINDS}
            out[i] = {"text": "\n".join(p["lines"]), "month": r["month"], "fold": jm.fold_of(r["title_key"]), "used": names.tidy(raw)}
            repos[i] = {x.lower() for x in r["repos"] or ()}
    return out, repos, n


def exam_rows(domain, w, late, rest, known, repos):
    """[(시험 문제 한 줄)], 못 채운 수"""
    qs, few = jl.gate_questions(w, late, rest, known=known)
    return [{"repo": min(repos.get(q["id"]) or {f"paper/{q['id']}"}), "paper": q["id"], "month": w.p[q["id"]]["month"], "domain": domain, "purpose": w.p[q["id"]]["text"],
             "candidates": [{"id": f"c{j}", "text": w.label(q["kind"], n), "kind": q["kind"], "label4": "used" if y else "unknown"}
                            for j, (n, y) in enumerate(zip(q["names"], q["y"]), 1)]} for q in qs], few


def known_names(rows):
    """기록에 있는 이름들 {종류: {열쇠}}. 모델과 k-NN 규칙이 보는 그 기록(달을 아는 연구)"""
    out = {k: set() for k in jh.KINDS}
    for r in rows:
        if r["label4"] == "used" and r["month"]:
            out[r["kind"]].add(jc.cand_name(r["candidate"]))
    return out


def quality(rows, dev, cleaning, writers):
    """수업 템플릿 3절과 4절의 칸: 출처별 쌍, 중복, 라벨 충돌, 개인정보 꼴, 목적 글을 만든 도구"""
    labels, texts = {}, {t for r in rows for t in (r["purpose"], r["candidate"], r["about"])} | {t for e in dev for t in (e["purpose"], *(c["text"] for c in e["candidates"]))}
    for r in rows:
        labels.setdefault((r["paper"], r["kind"], jc.cand_name(r["candidate"])), []).append(r["label"])
    by = {}
    for r in rows:
        d = by.setdefault(SOURCE[r["kind"]], {"pairs": 0, "used": 0})
        d["pairs"] += 1
        d["used"] += r["label"]
    return {"sources": by, "duplicate_pairs_left": sum(len(v) - 1 for v in labels.values()), "label_conflicts": sum(len(set(v)) > 1 for v in labels.values()) + len(jp.label_clash(rows)),
            "cleaning": cleaning, "personal_data_found": {k: sum(bool(re.search(rx, t)) for t in texts) for k, rx in PERSONAL.items()}, "purpose_writers": writers}


def cleaning_counts(before, public, names):
    """우주의 정답을 정리하며 뺀 수와, 다른 도메인과 시험을 같은 규칙으로 맞추며 바꾼 수"""
    _, _, n = jk.cleaned(before, public)
    return {"space": {"names_merged": n["합쳐진 이름"], "same_answer_twice": n["한 논문에서 겹쳐 하나가 된 정답"], "broad_answers_removed": n["뺀 정답"]},
            "other_domains_and_exam": {k: names.n[k] for k in ("renamed", "same_answer_twice", "broad_answers_removed")}}


def pairs_of(texts):
    return [(n, Path(p)) for n, p in (t.split("=", 1) for t in texts or ())]


def bundle(a):
    """돌려줌: (파일들, MANIFEST, 센 것)"""
    man, base, _, exclude = jp.load_pack(Path(a.base))
    world, public = jm.read(a.clean / "world.json"), {tuple(k.split("|", 1)): v for k, v in jm.read(a.clean / "public.json").items() if v}
    names, space = Names(), jn.World(world["projects"], world["keywords"])
    for r in base:
        names.learn(r["kind"], jc.cand_name(r["candidate"]), jc.bare_name(r["candidate"]))
    for x in space.p.values():
        for k, v in x["used"].items():
            for key, shown in v.items():
                names.learn(k, key, shown)
    fields = [jl.Field(n, p) for n, p in pairs_of(a.others)]
    tools = Official(Path(a.official)) if a.official else None
    if tools:
        changed = tools.change("space", {i: x for i, x in space.p.items() if (x["month"] or "") < man["before"]})
        for i in changed:
            space.p[i]["used"] = names.tidy(space.p[i]["used"])
        base = retold(base, space, set(changed))
        for f in fields:
            tools.change(f.name, f.w.p)
    for f in fields:
        f.w = jn.World({i: {**x, "used": u} for i, x in sorted(f.w.p.items()) if (u := names.tidy(x["used"]))}, {})
        for (kind, key), v in f.public.items():
            public.setdefault((kind, names.kept.get((kind, jk.one_name(kind, key)), (key,))[0]), v)
    exams, exam_repos, counts = {}, {}, {}
    for n, folder in pairs_of(a.exam):
        exams[n], r, counts[f"시험 {n}"] = exam_world(folder, names)
        exam_repos |= r
    held, old_dev = {x for p in a.hold for x in jm.read(p)["ids"]}, jp.load_pack(Path(a.late))[2]
    space_repos = {i: {r["repo"].lower() for r in rs} for i, rs in grouped(old_dev).items()}
    known_repos = jl.repos_known(a.used or [])
    for i, r in (tools.repos if tools else {}).items():
        known_repos.setdefault(i, set()).update(r)
    # 저장소를 함께 쓰는 논문들을 한 그룹으로. 시험이나 마지막 시험 자리와 한 그룹인 연구는 가르치는 짝에서도 기록에서도 뺌
    all_repos = {}
    for v in (known_repos, space_repos, exam_repos, {i: p["repos"] for i, p in jm.read(a.papers).items()}):
        for i, r in v.items():
            all_repos.setdefault(i, set()).update(x.lower() for x in r)
    for r in base:
        if not r["repo"].startswith("paper/"):
            all_repos.setdefault(r["paper"], set()).add(r["repo"].lower())
    asked_ids = {*space_repos, *exam_repos}
    if both := asked_ids & {r["paper"] for r in base}:
        raise SystemExit(f"시험의 논문 {len(both)}편이 가르치는 짝에 있음")
    group = jm.groups_of({*all_repos, *asked_ids, *(r["paper"] for r in base), *(i for f in fields for i in f.w.p)}, all_repos)
    no_devset = {"sources": {k: v for k, v in exclude["sources"].items() if k != "devset"}}
    is_blocked = jl.shared_with(all_repos, no_devset, [], held)
    closed = {group[i] for i in group if i in asked_ids or is_blocked(i)}
    kept = [r for r in base if group[r["paper"]] not in closed]
    counts["가르치는 짝"] = {"연구": len({r["paper"] for r in kept}), "시험과 저장소가 이어져 뺀 연구": len({r["paper"] for r in base}) - len({r["paper"] for r in kept})}
    base = kept
    jl.stop_if_shared(sorted(asked_ids), all_repos, no_devset, [], held)

    def is_shared(i):
        return group[i] in closed
    jf.PUBLIC.clear()
    jf.PUBLIC.update(public)
    rows = [{**{k: v for k, v in r.items() if k != "tags"}, "about": jl.about_of(r["kind"], jc.cand_name(r["candidate"]))} for r in base]
    more, got = jl.other_rows(fields, {*space.p, *asked_ids}, known_repos, man["before"], a.teach, is_shared)
    rows += more
    counts |= {f"기록 {k}": v for k, v in got.items()}
    rows, moved = jl.with_groups(rows, group)
    studies = {r["paper"] for r in rows}
    known, dev = known_names(rows), []
    late = sorted(set(space_repos) & {i for i, x in space.p.items() if (x["month"] or "") >= man["before"]})
    parts = [("space", space, late, sorted({r["paper"] for r in base} & set(space.p)), space_repos)]
    for n, late_ones in exams.items():
        rest = next((f.w.p for f in fields if f.name == n), {})
        rest = {i: x for i, x in rest.items() if i not in late_ones and i in {r["paper"] for r in more if r["domain"] == n}}
        parts.append((n, jn.World({**rest, **{i: x for i, x in late_ones.items() if x["used"]}}, {}), sorted(i for i, x in late_ones.items() if x["used"]), sorted(rest), exam_repos))
    for n, w, ids, rest, repos in [] if a.frozen else parts:
        made, few = exam_rows(n, w, ids, rest, known, repos)
        dev += [{**e, "group": group[e["paper"]]} for e in made]
        counts[f"문제 {n}"] = {"연구": len(ids), "문제를 낸 연구": len({e["paper"] for e in made}), "문제": len(made), "못 채움": few}
    if a.frozen:
        dev = frozen_exam(Path(a.frozen), asked_ids, group)
        dropped = jm.read(Path(a.frozen) / "MANIFEST.json").get("quality", {}).get("exam_dropped", [])
        if a.drop:
            dev, note = drop_questions(dev, jm.read(a.drop), jp._sha(jp.rows_bytes(dev)))
            dropped = [*dropped, note]
        counts["고정한 시험"] = {"연구": len({e["paper"] for e in dev}), "문제": len(dev)}
    exclude["sources"]["devset"] = jp.source_entry({e["repo"].lower() for e in dev})
    files = {"pairs.jsonl": jp.rows_bytes(rows), "devset.jsonl": jp.rows_bytes(dev), "exclude_ids.json": jp.json_bytes(exclude)}
    shas = {n: jp._sha(b) for n, b in files.items()}
    listed = exclude["sources"].items()
    new = {"data_hash": jp.data_hash(shas), "before": man["before"], "from": man["data_hash"], "files": {
        "pairs.jsonl": {"sha256": shas["pairs.jsonl"], "count": len(rows), "papers": len({r["paper"] for r in rows}), "only_record": sum(bool(r.get("only_record")) for r in rows),
                        "domains": jl.domains_of(rows), "labels4": dict(Counter(r["label4"] for r in rows))},
        "devset.jsonl": {"sha256": shas["devset.jsonl"], "count": len(dev), "papers": len({e["paper"] for e in dev}), "kinds": dict(Counter(e["candidates"][0]["kind"] for e in dev)),
                         "domains": {n: {"questions": sum(e["domain"] == n for e in dev), "papers": len({e["paper"] for e in dev if e["domain"] == n})} for n, *_ in parts},
                         "labels4": dict(Counter(c["label4"] for e in dev for c in e["candidates"]))},
        "exclude_ids.json": {"sha256": shas["exclude_ids.json"], "count": sum(e["count"] for _, e in listed), "sources": {
            s: {k: e[k] for k in ("status", "count", "repos", "sha256", "no_address", "unresolved")} for s, e in listed}}},
        "quality": quality(rows, dev, cleaning_counts(jm.read(a.before_clean / "world.json"), jm.read(a.before_clean / "public.json"), names), jm.read(a.writers))}
    new["quality"]["groups"] = {"papers_sharing_a_repository": sum(n for n in Counter(g for i, g in group.items() if i in studies).values() if n > 1), "papers_moved_to_one_fold": moved}
    if tools:
        has = {}
        for r in rows:
            if r["kind"] == "package" and r["label4"] == "used":
                has.setdefault(r["domain"], {}).setdefault(r["paper"], 0)
                has[r["domain"]][r["paper"]] += 1
        new["quality"]["official_tools"] = {n: {"papers": len(v), "answers": sum(v.values()), **({"papers_read": tools.read[n]} if n in tools.read else
                                                {"papers_changed": sum(d == n for d, _ in tools.fixes)})} for n, v in sorted(has.items())}
    if a.frozen and dropped:
        new["quality"]["exam_dropped"] = dropped
    if a.limits:
        new["quality"]["known_limits"] = jm.read(a.limits)
    return files, new, counts


def drop_questions(dev, asked, sha):
    """고정한 시험에서 적힌 문제만 뺌 → (남은 문제, 남길 기록). 다른 묶음을 보고 적은 목록이거나 하나씩 맞지 않으면 멈춤"""
    if asked["test_hash"] != sha:
        raise SystemExit("뺄 문제의 목록이 다른 시험 묶음을 보고 적은 것임")
    key, want = lambda e: (e["paper"], e["domain"], e["candidates"][0]["kind"]), Counter((x["paper"], x["domain"], x["kind"]) for x in asked["items"])
    if not want or Counter(key(e) for e in dev if key(e) in want) != want:
        raise SystemExit("뺄 문제가 고정한 시험에 하나씩 있지 않음")
    kinds, domains = (dict(sorted(Counter(k[at] for k in want).items())) for at in (2, 1))
    return [e for e in dev if key(e) not in want], {"why": asked["why"], "questions": len(want), "kinds": kinds, "domains": domains, "from_test": sha}


def frozen_exam(folder, asked_ids, group):
    """이미 고정한 시험 묶음. 논문이 모두 시험 쪽으로 다뤄졌고(그래야 이어진 연구를 뺌) 그룹이 지금 셈과 같을 때만"""
    man, _, dev, _ = jp.load_pack(folder)
    if bad := {e["paper"] for e in dev if e["paper"] not in asked_ids or e["group"] != group[e["paper"]]}:
        raise SystemExit(f"고정한 시험의 논문 {len(bad)}편이 지금 자료의 시험이나 그룹과 맞지 않음")
    if jp._sha(jp.rows_bytes(dev)) != man["files"]["devset.jsonl"]["sha256"]:
        raise SystemExit("고정한 시험을 같은 바이트로 옮기지 못함")
    return dev


def grouped(dev):
    out = {}
    for e in dev:
        out.setdefault(e["paper"], []).append(e)
    return out


def put(service, manifest, shape):
    """서비스의 DATA_VERSION, MANIFEST.json, gate.yaml 을 새 판으로. gate.yaml 은 시험 해시와 도메인 두 줄만"""
    test, gate = manifest["files"]["devset.jsonl"], service / "gate.yaml"
    text = gate.read_text(encoding="utf-8")
    for rx, line in ((r"(?m)^devset_sha256: .*$", f"devset_sha256: {test['sha256']}"),
                     (r"(?m)^  domains: \[[^\]]*\] *", f"  domains: [{', '.join(test['domains'])}]  ")):
        text, n = re.subn(rx, line, text)
        if n != 1:
            raise SystemExit("gate.yaml 에서 바꿀 줄을 찾지 못함")
    gate.write_text(text, encoding="utf-8", newline="\n")
    (service / "DATA_VERSION").write_text(manifest["data_hash"][:8] + "\n", encoding="utf-8", newline="\n")
    (service / "MANIFEST.json").write_text(json.dumps({"seed": 0, "test_hash": test["sha256"][:8], "pack": manifest, "shape": shape}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.judge_bundle", description=__doc__.split("\n")[0])
    for x in ("base", "clean", "before-clean", "late", "papers", "writers"):
        ap.add_argument("--" + x, type=Path, required=True)
    for x in ("others", "used", "exam"):
        ap.add_argument("--" + x, nargs="+")
    ap.add_argument("--hold", nargs="+", type=Path, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--teach", action="store_true")
    ap.add_argument("--frozen", type=Path)
    ap.add_argument("--drop", type=Path)
    ap.add_argument("--limits", type=Path)
    ap.add_argument("--official", type=Path)
    ap.add_argument("--service", type=Path)
    ap.add_argument("--before", type=Path)
    a = ap.parse_args(argv)
    if a.drop and not a.frozen:
        ap.error("--drop 은 --frozen 과 함께")
    if bool(a.service) != bool(a.before):
        ap.error("--service 와 --before 는 함께")
    before = js.of_pack(a.before) if a.before else None  # 묶기 전에 읽어, 앞 판이 틀리면 먼저 멈춤
    out = jp.check_out(a.out)
    files, man, counts = bundle(a)
    d, made = jp.write_pack(files, man, out)
    for k, v in counts.items():
        print(k, dict(v))
    print("만듦" if made else "이미 있고 같음", d.name, "TEST_HASH", man["files"]["devset.jsonl"]["sha256"][:8], json.dumps(man["quality"], ensure_ascii=False))
    if a.service:
        put(a.service, man, js.compare(js.of_pack(d), before))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
