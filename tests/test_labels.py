"""판정 모델 라벨 자료 계약(이슈 #136): 쌍 뽑기 형식·나눔 지킴, 라벨 맞춤 규칙(엄격 → used, 느슨만 → unknown, 없음 → unrelated), 요약.
기록과 정답 목록은 모두 가짜. 실제 정답 목록은 열지 않음."""

import json
from pathlib import Path

import pytest

from fogmap import labels as lb

ROOT = Path(__file__).resolve().parents[1]


def ev(seq, step, result, item=None, **kw):
    return {"seq": seq, "run": "t-01", "step": step, "result": result, "item": item, "by": "ai:x", "at": "2026-12-17", **kw}


RECORD = [
    ev(1, "scope", "written"),
    ev(2, "collect", "candidate", 1, name="Alpha Catalog", source="https://example.org/alpha/"),
    ev(3, "collect", "candidate", 2, name="Beta Net", source="https://github.com/acme/betanet"),
    ev(4, "collect", "candidate", 3, name="Gamma Tool", source="https://gamma.dev"),
    ev(5, "rescue", "rescued", 4, name="Delta Kit", source="다른 조사 이력: X", note="주소 https://delta.io/kit). 끝"),
    ev(6, "filter", "pass", 1), ev(7, "filter", "pass", 2), ev(8, "filter", "drop", 3, reason="주제 밖"),
    ev(9, "sample", "right-drop", 3), ev(10, "read", "read", 1), ev(11, "read", "open-failed", 2),
    ev(12, "judge", "쓸모 있음", 1, useful=True), ev(13, "skip", "skipped", 4, reason="예산"),
    ev(14, "pick", "unpicked", 2), ev(15, "pick", "picked", 1, slot="data"),
    ev(16, "read", "read", 99),  # 후보로 들어오지 않은 item은 쌍이 아님
]


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def purpose(sentence, extra=""):
    return f"# 과제\n\n목적 문장(실행에 그대로 준 것):\n\n> {sentence}\n\n- 분야: 우주{extra}\n"


def tree(tmp_path):
    runs, scores = tmp_path / "runs", tmp_path / "scores"
    rec = "\n".join(json.dumps(e, ensure_ascii=False) for e in RECORD) + "\n"
    for task, extra in (("aaa", ""), ("bbb", ", 나눔 제안: 다듬기용"), ("dalmeong", ""), ("exam", ", 종류: 성과, 나눔 제안: 시험용"),
                        ("nosplit", ""), ("zzz", "\n- 쓰임: 다듬기용 과제")):
        write(runs / task / "purpose.md", purpose(f"{task} 목적", extra))
        write(runs / task / "skill" / "record.jsonl", rec)
        write(runs / task / "skill" / "run.json", json.dumps({"tool": "우리 스킬", "model": "m", "date": "2026-12-17"}))
        write(runs / task / "codex" / "found.md", "답 글만")
    for task in ("aaa", "dalmeong"):
        write(scores / task / "codex.json", json.dumps({"split": "다듬기용"}))
    write(scores / "exam" / "codex.json", json.dumps({"split": "시험용"}))
    write(runs / "empty" / "purpose.md", purpose("빈 과제", ", 나눔 제안: 다듬기용"))
    return runs, scores


def test_pairs_contract(tmp_path):
    runs, scores = tree(tmp_path)
    rows, skipped = lb.extract(runs, scores)
    assert {r["task"] for r in rows} == {"aaa", "bbb", "zzz"}
    assert all(tuple(r) == lb.PAIR_FIELDS for r in rows)
    assert len(rows) == 3 * 4 and all(r["split"] == "다듬기용" and r["group"] == r["task"] and r["run_dir"] == "skill" for r in rows)
    assert set(skipped) == {"dalmeong", "exam", "nosplit", "empty"}
    assert "결정 026" in skipped["dalmeong"] and "시험용" in skipped["exam"] and skipped["nosplit"] == "나눔 모름"
    a = {r["item"]: r for r in rows if r["task"] == "aaa"}
    assert a[1]["purpose"] == "aaa 목적" and a[1]["run"] == "t-01" and a[1]["tool"] == "우리 스킬"
    assert (a[1]["read"], a[1]["useful"], a[1]["picked"], a[1]["dropped"]) == (True, True, True, False)
    assert (a[2]["read"], a[2]["useful"], a[2]["picked"]) == (False, None, False)
    assert a[3]["dropped"] is True and a[3]["picked"] is None
    assert (a[4]["origin"], a[4]["source"], a[4]["skipped"]) == ("rescue", "https://delta.io/kit", True)
    assert 99 not in a


def test_folds(tmp_path):
    runs, scores = tree(tmp_path)
    rows, _ = lb.extract(runs, scores)
    assert {r["task"]: r["fold"] for r in rows} == {"aaa": 0, "bbb": 1, "zzz": 2}  # 기본: 과제 하나씩 빼기
    rows, _ = lb.extract(runs, scores, folds=2)
    assert {r["task"]: r["fold"] for r in rows} == {"aaa": 0, "bbb": 1, "zzz": 0}
    with pytest.raises(lb.LabelError, match="--folds"):
        lb.extract(runs, scores, folds=4)


def test_split_of(tmp_path):
    runs, scores = tree(tmp_path)
    rows, skipped = lb.extract(runs, scores, {"nosplit": "다듬기용"})
    assert "nosplit" in {r["task"] for r in rows} and "nosplit" not in skipped
    with pytest.raises(lb.LabelError, match="다름"):
        lb.extract(runs, scores, {"exam": "다듬기용"})  # 시험용을 다듬기용으로 바꿀 수 없음
    rows, skipped = lb.extract(runs, scores, {"dalmeong": "다듬기용"})
    assert "dalmeong" in skipped and "dalmeong" not in {r["task"] for r in rows}
    with pytest.raises(lb.LabelError, match="과제 폴더"):
        lb.extract(runs, scores, {"nothere": "다듬기용"})


def test_split_conflict_in_scores(tmp_path):
    runs, scores = tree(tmp_path)
    write(scores / "aaa" / "other.json", json.dumps({"split": "시험용"}))
    with pytest.raises(lb.LabelError, match="나눔이 다름"):
        lb.extract(runs, scores)


ANSWERS = [
    {"name": "Alpha", "kind": "데이터", "evidence": "https://paper.org/p1 3절"},  # 근거 칸은 맞춤에 쓰지 않음
    {"names": ["Omega", "BetaNet"]},              # 묶은 항목: 하나라도 맞으면
    {"name": "Gamma Toolkit Suite"},               # 이름이 다름 → 조각(Gamma)만 맞음 → 느슨
    {"url": "https://delta.io/kit"},               # 주소: 같거나 그 아래
]


def row(name, source, task="aaa"):
    return {"task": task, "name": name, "source": source}


@pytest.mark.parametrize("name,source,label,idx", [
    ("Alpha Catalog", "https://x.org", "used", [0]),
    ("alpha", None, "used", [0]),                                 # 대소문자 무시
    ("Alphabet", "https://x.org", "unrelated", []),               # 낱말 단위(Alpha ≠ Alphabet)
    ("SuperAlpha", "https://x.org", "unrelated", []),             # 앞쪽도 낱말 단위
    ("Beta Net", "https://github.com/acme/betanet", "used", [1]), # 주소 안의 낱말
    ("Gamma Tool", "https://gamma.dev", "unknown", [2]),
    ("Delta Kit", "https://www.delta.io/kit/v2", "used", [3]),
    ("Delta Kit", "https://delta.io/kitchen", "unrelated", []),   # 주소는 경로 단위
    ("Something", "https://paper.org/p1", "unrelated", []), # 근거 칸의 주소는 쓰지 않음
])
def test_label_rule(name, source, label, idx):
    answers = {"aaa": lb.load_answers_from(ANSWERS)}
    (out,) = lb.label_rows([row(name, source)], answers)
    assert (out["label"], out["answer_index"]) == (label, idx)
    assert out["match"] == {"used": "strict", "unknown": "loose", "unrelated": "none"}[label]


@pytest.mark.parametrize("answer_url,source,label", [
    ("https://example.org/Data/Set", "HTTPS://Example.ORG/Data/Set/v1", "used"),   # 스킴·호스트는 대소문자 무시
    ("https://example.org/Data/Set", "https://example.org/data/set", "unrelated"),  # 일반 주소는 경로 대소문자 구분
    ("https://example.org/p?id=AbC", "https://example.org/p?id=abc", "unrelated"),  # 쿼리도 구분
    ("https://github.com/Acme/BetaNet", "https://github.com/acme/betanet/tree/main", "used"),  # 저장소 소유자/이름은 무시
    ("https://gitlab.com/acme/betanet", "https://GitLab.com/ACME/BetaNet", "used"),
    ("https://github.com/acme/betanet/blob/main/README.md", "https://github.com/acme/betanet/blob/main/readme.md", "unrelated"),  # 저장소 안 경로는 구분
    ("HTTPS://Example.org/Data/Set", "https://example.org/Data/Set", "used"),     # 정답 주소 대문자 스킴도 주소로 판별
    ("Https://www.Example.org/Data/Set", "https://example.org/Data/Set/v1", "used"),  # 그 아래 주소도 맞음
    ("HTTPS://Example.org/Data/Set", "https://example.org/Data/Settings", "unrelated"),  # 주소는 경로 단위
])
def test_url_case(answer_url, source, label):
    answers = {"aaa": lb.load_answers_from([{"url": answer_url}])}
    (out,) = lb.label_rows([row("Something", source)], answers)
    assert out["label"] == label


def test_upper_scheme_answer_is_url():
    (a,) = lb.load_answers_from([{"url": "HTTPS://Example.org/Data/Set"}])
    assert a["loose"] == []  # 주소는 조각 맞춤 재료로 쓰지 않음
    (out,) = lb.label_rows([row("Data Set", "https://other.org/x")], {"aaa": [a]})
    assert out["label"] == "unrelated"  # 이름 낱말 맞춤으로 처리하지 않음


def test_loose_skips_common_and_short():
    (a,) = lb.load_answers_from([{"name": "Deep Learning Data model XY"}])
    assert a["loose"] == []
    (a,) = lb.load_answers_from([{"name": "은하 분류 표", "loose_words": ["GZ"]}])
    assert a["loose"] == ["GZ", "분류", "은하"]


def test_answers_file_shapes(tmp_path):
    p = tmp_path / "a.json"
    write(p, json.dumps({"task": "x", "items": ANSWERS}))
    assert len(lb.load_answers(p)) == 4
    write(p, json.dumps({"task": "x", "rows": ANSWERS}))
    with pytest.raises(lb.LabelError, match="rows"):
        lb.load_answers(p)
    write(p, json.dumps([{"항목": "비밀이름", "종류": "도구"}]))
    with pytest.raises(lb.LabelError) as e:
        lb.load_answers(p)
    assert "항목" in str(e.value) and "비밀이름" not in str(e.value)  # 칸 이름만, 값은 보이지 않음
    assert lb.load_answers(p, ["항목"])[0]["strict"] == ["비밀이름"]


def test_label_needs_every_task():
    with pytest.raises(lb.LabelError, match="bbb"):
        lb.label_rows([row("a", None), row("b", None, task="bbb")], {"aaa": []})


def test_cli_end_to_end(tmp_path, capsys):
    runs, scores = tree(tmp_path)
    pairs, labels, summ = tmp_path / "out" / "pairs.jsonl", tmp_path / "out" / "labels.jsonl", tmp_path / "out" / "s.md"
    assert lb.main(["pairs", "--runs", str(runs), "--scores", str(scores), "--out", str(pairs)]) == 0
    assert "뺀 과제: dalmeong" in capsys.readouterr().out
    ans = tmp_path / "secret.json"
    write(ans, json.dumps({"items": [{"name": "SecretAlpha"}, {"name": "Alpha"}]}))
    args = ["label", str(pairs), "--out", str(labels), "--summary", str(summ)]
    for t in ("aaa", "bbb", "zzz"):
        args += ["--answers", f"{t}={ans}"]
    assert lb.main(args) == 0
    out = capsys.readouterr().out
    rows = [json.loads(x) for x in labels.read_text(encoding="utf-8").splitlines()]
    assert all(tuple(r) == lb.PAIR_FIELDS + lb.LABEL_FIELDS for r in rows) and len(rows) == 12
    assert [r["label"] for r in rows if r["task"] == "aaa"] == ["used", "unrelated", "unrelated", "unrelated"]
    text = summ.read_text(encoding="utf-8")
    assert "| aaa | 4 | 1 | 3 | 0 | 25% |" in text and "| 합계 | 12 | 3 | 9 | 0 | 25% |" in text and "| aaa / skill | 4 |" in text
    assert "SecretAlpha" not in text and "SecretAlpha" not in out and "SecretAlpha" not in labels.read_text(encoding="utf-8")
    assert lb.main(["summary", str(labels)]) == 0 and capsys.readouterr().out == text
    assert lb.main(["summary", str(pairs)]) == 1  # 라벨 칸이 없는 파일은 멈춤
    assert lb.main(["label", str(pairs), "--answers", f"aaa={ans}", "--out", str(labels)]) == 1


def test_real_runs_keep_split():
    """저장소의 실제 기록: 달멍·시험용은 뽑히지 않음(결정 026)"""
    rows, skipped = lb.extract(ROOT / "eval" / "runs", ROOT / "eval" / "scores")
    assert rows and all(r["split"] == "다듬기용" for r in rows)
    tasks = {r["task"] for r in rows}
    assert "dalmeong" not in tasks and "dalmeong" in skipped
    for t in tasks:
        assert "시험용" not in (ROOT / "eval" / "runs" / t / "purpose.md").read_text(encoding="utf-8")
