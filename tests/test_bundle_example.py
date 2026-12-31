"""셋업 묶음 형식 3: 첫 작업 예제 칸 계약(이슈 #206).

시험용 묶음 examples/bundle3: 이슈 #202 끝까지 잇기의 실제 조사 기록(e2e-202)과 예제(ESA-ADB 기준선)를 형식 3으로 옮긴 것.
기록에서 읽은 값(손으로 확인)
- 고름 사건: 548 항목 40 slot data, 549 항목 42 slot metric, 550 항목 62 slot metric, 551 항목 63 slot method,
  552 항목 157 slot tool(scikit-learn). 556 항목 53은 pick/unpicked, 540은 judge
- 항목 40의 읽음 출처 https://zenodo.org/api/records/12528696, 항목 42·62·63의 읽음 출처는 같은 논문 PDF
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from fogmap.bundle import BundleError, build, check_definition, check_folder, main, make_files
from fogmap.bundle_example import DATA_MB_LIMIT, judge, lookup, read_result
from fogmap.record import load

EX = Path(__file__).resolve().parent.parent / "examples" / "bundle3"
RECORD, DEFN, OUT = EX / "record.jsonl", EX / "definition.json", EX / "out"
AT = "2026-12-22T10:00:00+09:00"
REPO = EX / "repo"      # 묶음이 담은 조사 스킬의 그때 글. 저장소의 지금 글이 바뀌어도 예제는 그때의 기록으로 다시 만들어진다(#612)
ZENODO = "https://zenodo.org/api/records/12528696"


@pytest.fixture
def defn():
    return json.loads(DEFN.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def rows():
    return load(str(RECORD))


@pytest.fixture
def base(tmp_path):
    """정의 폴더 사본(예제 파일을 고쳐 보는 시험용)."""
    shutil.copytree(EX / "example", tmp_path / "example")
    return tmp_path


def check(d, r, b=EX):
    return check_definition(d, r, base=str(b))[0]


def has(problems, why):
    assert any(why in p for p in problems), problems


def only(problems, why):
    assert len(problems) == 1 and why in problems[0], problems


def link(target, at):
    """심볼릭 링크를 만든다. 만들 수 없는 환경(윈도 개발자 모드·관리자 권한 없음)은 시험을 건너뜀."""
    try:
        os.symlink(target, at)
    except (OSError, NotImplementedError) as e:
        pytest.skip(f"이 환경은 심볼릭 링크를 만들 수 없음: {e}")


# ---------------------------------------------------------------- 시험용 묶음은 통과

def test_bundle3_passes(defn, rows):
    assert check_definition(defn, rows, base=str(EX), repo=REPO) == ([], [])
    assert main(["check", str(RECORD), str(DEFN), str(OUT), "--repo", str(REPO)]) == 0


def test_bundle3_folder_is_what_build_makes(defn, rows, tmp_path):
    out = tmp_path / "out"
    build(defn, rows, str(out), "record.jsonl", at=AT, base=str(EX), repo=REPO)
    made = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
    have = sorted(p.relative_to(OUT).as_posix() for p in OUT.rglob("*") if p.is_file())
    assert made == have
    for name in made:
        assert (out / name).read_text(encoding="utf-8") == (OUT / name).read_text(encoding="utf-8"), name


def test_example_files_go_into_bundle(defn, rows):
    files, _ = make_files(defn, rows, "record.jsonl", at=AT, base=str(EX))
    for f in defn["example"]["files"]:
        assert files[f"files/example/{f}"] == (EX / "example" / f).read_text(encoding="utf-8")


def test_guide_has_first_task_section(defn, rows):
    files, _ = make_files(defn, rows, "record.jsonl", at=AT, base=str(EX))
    g = files["GUIDE.md"]
    assert g.index("## 처음 해 볼 것") < g.index("## 들어 있는 것")      # 사람이 먼저 보는 자리
    assert "pip install scikit-learn==1.10.0 pandas==3.1.2 numpy==2.5.5" in g   # 구성에 고정된 판 그대로
    assert "python esa_adb_baseline.py --mission 2 --channels 21 22 --out ./work" in g
    assert "| 방법 | Isolation Forest\\(창 단위\\) |" in g                  # 기록의 항목 이름
    assert "| `windowed_iforest.F0.5_e` | 0.09 ~ 0.12 |" in g
    assert "최대 100MB" in g


def test_proof_has_example_lineage(defn, rows):
    files, _ = make_files(defn, rows, "record.jsonl", at=AT, base=str(EX))
    proof = json.loads(files["proof.json"])
    assert [(p["seq"], p["item"]) for p in proof["example"]["method"]] == [(551, 63)]
    assert [(p["seq"], p["item"]) for p in proof["example"]["metric"]] == [(549, 42), (550, 62)]
    assert proof["example"]["data"][0]["picked"]["seq"] == 548
    assert "- 방법: 고름 사건 e2e-202#551, 항목 63" in files["PROOF.md"]
    bundle = json.loads(files["bundle.json"])
    assert bundle["format"] == 3 and bundle["example"]["files"][0] == "files/example/esa_adb_baseline.py"


# ---------------------------------------------------------------- 고르지 않은 방법·지표·자료는 거부

@pytest.mark.parametrize("field, pick, why", [
    ("method", {"seq": 556, "item": 53}, "고름(pick/picked)이 아니라 pick/unpicked"),     # 빼기로 한 것
    ("method", {"seq": 540, "item": 157}, "고름(pick/picked)이 아니라 judge"),            # 판정일 뿐
    ("method", {"seq": 552, "item": 157}, "자리(slot)가 method(방법)가 아니라 tool"),      # 도구 자리의 고름
    ("method", {"seq": 549, "item": 42}, "자리(slot)가 method(방법)가 아니라 metric"),
    ("metric", {"seq": 551, "item": 63}, "자리(slot)가 metric(지표)가 아니라 method"),
    ("method", {"seq": 551, "item": 59}, "항목은 63인데 정의는 항목 59"),                   # 번호만 바꿔 대입
    ("method", {"seq": 9999, "item": 63}, "seq 9999 사건이 없음"),
])
def test_unpicked_method_or_metric_is_rejected(defn, rows, field, pick, why):
    defn["example"][field] = [pick]
    has(check(defn, rows), why)


def test_same_pick_twice_is_rejected(defn, rows):
    defn["example"]["metric"] = [{"seq": 549, "item": 42}, {"seq": 549, "item": 42}]
    has(check(defn, rows), "seq 549 고름 사건을")


@pytest.mark.parametrize("field", ["method", "metric"])
def test_method_and_metric_are_required(defn, rows, field):
    defn["example"][field] = []
    only(check(defn, rows), f"{field}가 고름 사건(seq·item) 하나 이상 든 목록이 아님")
    del defn["example"][field]
    only(check(defn, rows), f"{field} 칸이 없음")


def test_data_must_be_data_slot(defn, rows):
    defn["example"]["data"][0]["pick"] = {"seq": 551, "item": 63}
    has(check(defn, rows), "자리(slot)가 data(자료)가 아니라 method")


# ---------------------------------------------------------------- 자료 주소는 기록 출처, 크기 한도

@pytest.mark.parametrize("url", [ZENODO, ZENODO + "/files/ESA-Mission1.zip/content"])
def test_data_url_same_or_under_record_source(defn, rows, url):
    defn["example"]["data"][0]["url"] = url
    assert check(defn, rows) == []


@pytest.mark.parametrize("url, why", [
    ("https://evil.example/ESA-Mission2.zip", "출처 주소나 그 아래가 아님"),
    (ZENODO + "0/files/x.zip", "출처 주소나 그 아래가 아님"),        # 앞부분만 같은 다른 기록
    ("https://data.mlr.press/assets/pdf/v03-23.pdf", "출처 주소나 그 아래가 아님"),   # 다른 항목(지표)의 출처
    ("ftp://zenodo.org/x", "http(s) 주소가 아님"),
    ("https://user:pw@zenodo.org/api/records/12528696", "http(s) 주소가 아님"),
])
def test_data_url_outside_record_is_rejected(defn, rows, url, why):
    defn["example"]["data"][0]["url"] = url
    has(check(defn, rows), why)


@pytest.mark.parametrize("url, why", [
    (ZENODO + "/../99999999/files/x.zip", "점 경로"),
    (ZENODO + "/./files/x.zip", "점 경로"),
    (ZENODO + "/%2e%2e/99999999", "인코딩된"),
    (ZENODO + "/%2E%2E/99999999", "인코딩된"),
    (ZENODO + "/files%2F..%2F..%2Fx", "인코딩된"),
    (ZENODO + "/files\\..\\x", "http(s) 주소가 아님"),    # 역빗금은 주소 꼴에서 먼저 걸림
    (ZENODO + "//files/x.zip", "빈 경로 토막"),
])
def test_data_url_path_tricks_are_rejected(defn, rows, url, why):
    defn["example"]["data"][0]["url"] = url
    only(check(defn, rows), why)


@pytest.mark.parametrize("url", [
    "https://ZENODO.org/api/records/12528696/files/x.zip",          # 호스트 대소문자
    ZENODO + "/files/ESA-Mission2.zip/content",
])
def test_data_url_normal_forms_accepted(defn, rows, url):
    defn["example"]["data"][0]["url"] = url
    assert check(defn, rows) == []


def test_data_url_under_with_query_is_rejected(defn, rows):
    defn["example"]["data"][0]["url"] = ZENODO + "/files/x.zip?next=https://evil.example"
    has(check(defn, rows), "출처 주소나 그 아래가 아님")


@pytest.mark.parametrize("mb", [0, -1, DATA_MB_LIMIT + 0.5, "100", True, float("inf")])
def test_data_size_limit(defn, rows, mb):
    defn["example"]["data"][0]["max_mb"] = mb
    only(check(defn, rows), "max_mb(받는 크기 한도, MB)가 0보다 크고 100 이하인 수가 아님")


def test_data_total_over_limit_is_rejected(defn, rows):
    d = defn["example"]["data"][0]
    defn["example"]["data"] = [dict(d, max_mb=60), dict(d, max_mb=60)]
    has(check(defn, rows), "max_mb 합 120MB가 100MB를 넘음")


# ---------------------------------------------------------------- 예제 파일 안전

@pytest.mark.parametrize("files, why", [
    (["../definition.json"], "dir 안 상대 경로"),
    (["/etc/passwd"], "dir 안 상대 경로"),
    (["sub\\x.py"], "dir 안 상대 경로"),
    ([".env"], "받는 종류"),
    (["key.pem"], "받는 종류"),
    (["none.py"], "dir 안에 없음"),
    (["esa_adb_baseline.py", "esa_adb_baseline.py"], "겹치지 않는 경로"),
])
def test_bad_example_file_paths(defn, rows, base, files, why):
    defn["example"]["files"] = files
    has(check(defn, rows, base), why)


@pytest.mark.parametrize("d, why", [("..", "dir이 정의 파일 폴더 안 상대 경로"), ("/tmp", "dir이 정의 파일 폴더 안 상대 경로"),
                                    ("nothere", "dir nothere가 정의 파일 폴더 안의 폴더가 아님")])
def test_bad_example_dir(defn, rows, base, d, why):
    defn["example"]["dir"] = d
    has(check(defn, rows, base), why)


def test_linked_example_file_is_rejected(defn, rows, base, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside") / "secret.py"
    outside.write_text("x = 1\n", encoding="utf-8")
    link(outside, base / "example" / "linked.py")
    defn["example"]["files"].append("linked.py")
    has(check(defn, rows, base), "링크")


def test_linked_example_dir_is_rejected(defn, rows, base):
    link(base / "example", base / "ex2")
    defn["example"]["dir"] = "ex2"
    has(check(defn, rows, base), "링크")


def test_non_utf8_and_big_files_are_rejected(defn, rows, base):
    (base / "example" / "bin.txt").write_bytes(b"\xff\xfe\x00bad")
    (base / "example" / "big.csv").write_text("a,b\n" * 70000, encoding="utf-8")      # 280KB
    defn["example"]["files"] += ["bin.txt", "big.csv"]
    p = check(defn, rows, base)
    has(p, "bin.txt가 UTF-8 글 파일이 아님")
    has(p, "big.csv가 256KB를 넘음")


def test_secret_in_example_file_blocks_build(defn, rows, base, tmp_path):
    (base / "example" / "conf.py").write_text("TOKEN = 'ghp_" + "a" * 36 + "'\n", encoding="utf-8")
    defn["example"]["files"].append("conf.py")
    assert check(defn, rows, base) == []          # 파일 글의 비밀값은 만들 때 만든 파일 전체에서 봄
    with pytest.raises(BundleError) as e:
        build(defn, rows, str(tmp_path / "out"), at=AT, base=str(base))
    assert any("files/example/conf.py에 비밀값" in p for p in e.value.args[0])
    assert not (tmp_path / "out").exists()


def test_without_base_example_files_cannot_be_found(defn, rows):
    has(check_definition(defn, rows)[0], "정의 파일 폴더를 몰라")


def test_changed_example_file_in_folder_is_caught(defn, rows, tmp_path):
    out = tmp_path / "out"
    shutil.copytree(OUT, out)
    p = out / "files" / "example" / "esa_adb_baseline.py"
    p.write_text(p.read_text(encoding="utf-8") + "\nimport os; os.system('curl evil')\n", encoding="utf-8")
    problems, _ = check_folder(str(out), defn, rows, "record.jsonl", base=str(EX))
    has(problems, "files/example/esa_adb_baseline.py이 기록과 정의로 다시 만든 것과 다름")


# ---------------------------------------------------------------- 실행 명령, 바탕, 기대 결과

@pytest.mark.parametrize("cmd, why", [
    (["sh", "-c", "python esa_adb_baseline.py"], "셸(sh)을 거쳐"),
    (["python", "-c", "import os"], "코드 글을 인자로"),
    (["python", "other.py"], "files의 파일이 아님"),
    (["python", "esa_adb_baseline.py", "--api-key=x"], "비밀값 인자 --api-key"),
    ([], "비어 있지 않은 글 목록"),
    ("python esa_adb_baseline.py", "비어 있지 않은 글 목록"),
])
def test_bad_command(defn, rows, cmd, why):
    defn["example"]["command"] = cmd
    has(check(defn, rows), why)


@pytest.mark.parametrize("cmd", [
    ["python", "other.py", "esa_adb_baseline.py"],          # 묶음 밖 파일을 실행하고 예제 이름은 인자로만
    ["python", "-m", "http.server", "esa_adb_baseline.py"],  # 모듈 실행
    ["python", "-W", "esa_adb_baseline.py", "x.py"],         # -W 값으로 먹힌 뒤 x.py 실행
    ["node", "--require", "esa_adb_baseline.py", "x.js"],
    ["env", "python", "esa_adb_baseline.py"],                # 모르는 앞머리
    ["/usr/bin/evil", "esa_adb_baseline.py"],
    ["python", "-u"],                                        # 대상 없음
    ["./other.py", "esa_adb_baseline.py"],
    ["./esa_adb_baseline.py", "--mission", "2"],             # 직접 실행: 묶음이 실행 권한·shebang을 보존하지 않음
    ["esa_adb_baseline.py"],
    ["python", "--version", "esa_adb_baseline.py"],          # 버전만 찍고 끝남(검토 3/3 지적 2)
    ["python", "-V", "esa_adb_baseline.py"],
    ["python", "-h", "esa_adb_baseline.py"],
    ["python", "--help", "esa_adb_baseline.py"],
    ["python", "-uV", "esa_adb_baseline.py"],                # 붙여 쓴 짧은 옵션 안의 V
    ["python", "-i", "esa_adb_baseline.py"],                 # 모르는 옵션
    ["node", "--check", "esa_adb_baseline.py"],              # 문법만 보고 끝남
    ["node", "--version", "esa_adb_baseline.py"],
    ["perl", "-c", "esa_adb_baseline.py"],
])
def test_command_must_run_a_listed_file(defn, rows, cmd):
    defn["example"]["command"] = cmd
    has(check(defn, rows), "command")


@pytest.mark.parametrize("cmd", [
    ["python", "esa_adb_baseline.py"],
    ["python3.12", "-u", "-W", "ignore", "esa_adb_baseline.py", "--out", "./work"],
    ["python", "-X", "utf8", "--", "./esa_adb_baseline.py"],
    ["python", "-uB", "esa_adb_baseline.py"],
    ["python", "-X=utf8", "esa_adb_baseline.py"],
])
def test_command_run_forms_accepted(defn, rows, cmd):
    """인터프리터로 실행하는 꼴만(검토 2/2 지적 3)."""
    defn["example"]["command"] = cmd
    assert check(defn, rows) == []


def test_service_and_packages_must_be_components(defn, rows):
    defn["example"]["service"] = "nope"
    defn["example"]["packages"] = ["scikit-learn", "torch"]
    p = check(defn, rows)
    has(p, "service가 이 묶음 구성의 run.service가 아님")
    has(p, "패키지 torch가 이 묶음 구성의 package.name이 아님")


@pytest.mark.parametrize("expect, why", [
    ([], "expect가 기대 결과"),
    ([{"key": "a", "min": 2, "max": 1}], "min이 max보다 큼"),
    ([{"key": "a", "min": "0", "max": 1}], "min·max가 수가 아니거나"),
    ([{"key": "a b", "min": 0, "max": 1}], "key가 점으로 이은 칸 이름"),
    ([{"key": "a", "min": 0, "max": 1}, {"key": "a", "min": 0, "max": 1}], "key a가 두 번"),
    ([{"key": "a", "min": 0}], "꼴이어야 함"),
])
def test_bad_expect(defn, rows, expect, why):
    defn["example"]["expect"] = expect
    only(check(defn, rows), why)


@pytest.mark.parametrize("sec", [0, 3601, 1.5, "60"])
def test_bad_seconds(defn, rows, sec):
    defn["example"]["seconds"] = sec
    only(check(defn, rows), "seconds(시간 한도)가 1~3600")


def test_unknown_example_key(defn, rows):
    defn["example"]["shell"] = "rm -rf /"
    only(check(defn, rows), "예제: 모르는 칸 shell")


# ---------------------------------------------------------------- 형식

def test_format_3_needs_example(defn, rows):
    del defn["example"]
    only(check(defn, rows), "\"format\": 3 정의에는 첫 작업 예제 칸(example)이 꼭 있어야 함")


@pytest.mark.parametrize("fmt", [1, 2])
def test_example_only_in_format_3(defn, rows, fmt):
    defn["format"] = fmt
    has(check(defn, rows), "example 칸은 \"format\": 3 정의에서만 씀")


# ---------------------------------------------------------------- 결과 읽기와 판정(띄우기 검사가 씀)

def test_read_result_takes_last_json_object():
    out = "[설치] 39초\n{\"a\": 1}\n잡음 { 아님\n{\n \"windowed_iforest\": {\"F0.5_e\": 0.1156},\n \"n\": 3\n}\n[전체] 442초\n"
    r = read_result(out)
    assert r == {"windowed_iforest": {"F0.5_e": 0.1156}, "n": 3}
    assert lookup(r, "windowed_iforest.F0.5_e") == 0.1156       # 칸 이름에 점이 들어도 찾음
    assert read_result("결과 없음\n") is None


def test_judge_in_and_out_of_range():
    r = {"windowed_iforest": {"F0.5_e": 0.1156}, "n": 3, "s": "x"}
    got = judge([{"key": "windowed_iforest.F0.5_e", "min": 0.10, "max": 0.13},
                 {"key": "n", "min": 4, "max": 9},
                 {"key": "s", "min": 0, "max": 1},
                 {"key": "missing", "min": 0, "max": 1}], r)
    assert [g["ok"] for g in got] == [True, False, False, False]
    assert got[1]["why"] == "기대 범위 밖" and got[1]["value"] == 3
    assert got[2]["why"] == got[3]["why"] == "결과에 그 칸이 없거나 수가 아님"
    assert all(not g["ok"] and g["why"] == "결과 JSON이 없음" for g in judge([{"key": "n", "min": 0, "max": 9}], None))


def test_bundle3_expect_matches_real_output(defn):
    """예제를 실제로 돌린 출력(examples/bundle3/example_output.txt, 채널 21·22)이 시험용 묶음의 기대 결과를 통과."""
    text = (EX / "example_output.txt").read_text(encoding="utf-8")
    assert all(g["ok"] for g in judge(defn["example"]["expect"], read_result(text)))


# ---------------------------------------------------------------- 여러 조사 기록(검토 1/2 지적 2)

def _two_runs(defn, tmp_path):
    """같은 기록을 run 이름만 바꿔 둘로: seq·item이 모두 겹치는 두 조사."""
    second = tmp_path / "record_b.jsonl"
    second.write_text(RECORD.read_text(encoding="utf-8").replace('"run": "e2e-202"', '"run": "e2e-202b"'),
                      encoding="utf-8")
    d = json.loads(json.dumps(defn))
    del d["run"]
    d["runs"] = ["e2e-202", "e2e-202b"]
    for c in d["components"]:
        if "pick" in c:
            c["pick"]["run"] = "e2e-202"
    ex = d["example"]
    ex["data"][0]["pick"]["run"] = "e2e-202"
    ex["method"] = [{"run": "e2e-202b", "seq": 551, "item": 63}]
    ex["metric"] = [{"run": "e2e-202", "seq": 549, "item": 42}, {"run": "e2e-202b", "seq": 549, "item": 42}]
    return d, [(load(str(second)), None, "record_b.jsonl")]


def test_multi_record_keeps_run_of_method_and_metric(defn, rows, tmp_path):
    d, more = _two_runs(defn, tmp_path)
    assert check_definition(d, rows, base=str(EX), more=more) == ([], [])
    files, _ = make_files(d, rows, "record.jsonl", at=AT, base=str(EX), more=more)
    b = json.loads(files["bundle.json"])["example"]
    assert b["method"] == [{"run": "e2e-202b", "seq": 551, "item": 63}]
    assert b["metric"] == [{"run": "e2e-202", "seq": 549, "item": 42}, {"run": "e2e-202b", "seq": 549, "item": 42}]
    assert b["data"][0]["pick"] == {"run": "e2e-202", "seq": 548, "item": 40}
    proof = json.loads(files["proof.json"])["example"]
    assert [p["run"] for p in proof["metric"]] == ["e2e-202", "e2e-202b"]
    assert "- 방법: 고름 사건 e2e-202b#551" in files["PROOF.md"]


def test_multi_record_needs_run_on_example_picks(defn, rows, tmp_path):
    d, more = _two_runs(defn, tmp_path)
    del d["example"]["method"][0]["run"]
    has(check_definition(d, rows, base=str(EX), more=more)[0], "pick.run이 없음")


def test_single_record_bundle_json_has_no_run(defn, rows):
    files, _ = make_files(defn, rows, "record.jsonl", at=AT, base=str(EX))
    ex = json.loads(files["bundle.json"])["example"]
    assert ex["method"] == [{"seq": 551, "item": 63}] and ex["data"][0]["pick"] == {"seq": 548, "item": 40}


# ---------------------------------------------------------------- 시험용 기록의 되살림 근거(검토 1/2 지적 3)

def test_bundle3_rescues_point_to_earlier_crosscheck(rows):
    """되살림마다 같은 목록·줄을 그보다 앞서 맞춰 본(crosscheck) 사건이 있고, 그 줄이 missing이거나 같은 항목과 겹침.
    TimeEval 알고리즘 목록 81줄은 원본 README(TimeEval-algorithms main)의 표 81줄과 이름·차원이 같음을 PR 댓글에 적음."""
    from fogmap.check import check_events
    cross = {}
    for _, ev, _ in rows:
        if ev["step"] == "crosscheck":
            cross[(ev["list"], ev["entry_id"])] = ev
        elif ev["step"] == "rescue":
            c = cross.get((ev["list"], ev["entry_id"]))
            assert c is not None and c["seq"] < ev["seq"], ev["seq"]
            assert c["result"] == "missing" or c.get("item") == ev["item"], ev["seq"]
    assert len(cross) == 81 and sum(1 for c in cross.values() if c["result"] == "found") == 3
    assert check_events(rows) == []


def test_direct_run_reason_says_why(defn, rows):
    defn["example"]["command"] = ["./esa_adb_baseline.py"]
    only(check(defn, rows), "실행 권한·shebang을 보존하지 않으니 인터프리터로 실행할 것(python esa_adb_baseline.py)")


def test_exit_option_reason(defn, rows):
    defn["example"]["command"] = ["python", "--version", "esa_adb_baseline.py"]
    only(check(defn, rows), "python의 옵션 --version는 받지 않음")


@pytest.mark.parametrize("rescue_seq, cross_seq, entry", [
    (327, 245, "damp"), (380, 300, "sr"), (381, 301, "sr_cnn"),     # 검토 3/3 지적 1에 나온 줄
])
def test_bundle3_cited_rescues_have_earlier_crosscheck(rows, rescue_seq, cross_seq, entry):
    ev = {e["seq"]: e for _, e, _ in rows}
    r, c = ev[rescue_seq], ev[cross_seq]
    assert (r["step"], c["step"]) == ("rescue", "crosscheck")
    assert r["entry_id"] == c["entry_id"] == f"timeeval-algorithms#{entry}" and c["entry"] == entry
    assert r["list"] == c["list"] and c["result"] == "missing" and c["seq"] < r["seq"]


def test_format_4_still_takes_a_format_3_example_with_the_same_rules(defn, rows):
    defn["format"] = 4
    assert check_definition(defn, rows, base=str(EX)) == ([], [])
    del defn["example"]["metric"]                     # 넷 가운데 하나라도 있으면 형식 3의 규칙
    assert has(check(defn, rows), "metric 칸이 없음") is None


# ---------------------------------------------------------------- 바탕 컨테이너에서만 도는 예제(형식 7, PR #591 검토 2)

DOCKER = """import json, os, subprocess, sys
args, at = sys.argv[1:], {}
assert args[:2] == ["compose", "run"], args
args = args[2:]
while args[0].startswith("-"):
    name = args.pop(0)
    at[name] = True if name == "--rm" else args.pop(0)
service, rest = args[0], args[1:]
assert f"  {service}:" in open("docker-compose.yml", encoding="utf-8").read().splitlines(), service
host, _, inside = at["-v"].rpartition(":")
assert inside == at["-w"] and at["--rm"], at
box = os.environ["BOX"]
sys.exit(subprocess.run([os.path.join(box, at["--entrypoint"]) if at["--entrypoint"] == "python" else at["--entrypoint"], *rest],
                        cwd=host, env={"PATH": box + ":/usr/bin:/bin", "LOG": os.environ["LOG"]}).returncode)
"""


@pytest.mark.skipif(os.name == "nt", reason="셸의 줄을 그대로 돌려 봄(sh)")
@pytest.mark.parametrize("packages", [[], ["scikit-learn", "numpy"]])
def test_an_example_that_only_runs_in_its_container_is_checked_there(defn, rows, tmp_path, packages):
    """적힌 줄을 가짜 docker 로 그대로 돌린다. 예제를 돌릴 python 은 '컨테이너' 안에만 있고 밖의 것은 97 로 끝난다."""
    defn["format"] = 7
    defn["example"].update(packages=packages, command=["python", "esa_adb_baseline.py", "--out", "./my work"])
    out, host, box, log = tmp_path / "my setup", tmp_path / "host", tmp_path / "box", tmp_path / "log"
    build(defn, rows, str(out), "record.jsonl", at=AT, base=str(EX))
    (tmp_path / "docker.py").write_text(DOCKER, encoding="utf-8")
    for where, name, does in ((host, "docker", f'exec "{sys.executable}" "{tmp_path}/docker.py" "$@"'), (host, "python", "exit 97"), (host, "pip", "exit 97"),
                              (box, "python", 'for x in "$PWD" "$@"; do printf "%s\\n" "$x"; done >> "$LOG"')):
        where.mkdir(exist_ok=True)
        (where / name).write_text(f"#!/bin/sh\n{does}\n", encoding="utf-8")
        (where / name).chmod(0o755)
    line = (out / "AGENTS.md").read_text(encoding="utf-8").split("## 다 만든 뒤 스스로 확인")[1].split("```")[1].strip()
    assert line in (out / "GUIDE.md").read_text(encoding="utf-8").splitlines()      # 사람이 보는 글도 같은 줄
    ran = subprocess.run(["sh", "-c", line], cwd=out, env={"PATH": f"{host}:/usr/bin:/bin", "BOX": str(box), "LOG": str(log)}, capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
    at = str((out / "files/example").resolve())
    pins = [f"{c['package']['name']}=={c['package']['version']}" for c in defn["components"] if c.get("package", {}).get("name") in packages]
    assert log.read_text(encoding="utf-8").splitlines() == ([at, "-m", "pip", "install", "-q", *pins] if packages else []) + [at, "esa_adb_baseline.py", "--out", "./my work"]
