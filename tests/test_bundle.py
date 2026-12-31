"""환경 묶음 계약(이슈 #57, 설계 SD_01 P7·SD_03 7절).

예시 기록 examples/bundle/record.jsonl(지어낸 것)에서 손으로 센 값
- 후보 4(1~4), 1단계에서 4 버림 → 범위 안 3, 셋 다 읽음 → ① 3 / 3
- 검증 목록 W 두 줄 중 한 줄 찾음 → ② 1 / 2
- 이름만 아는 곳: 학회 발표 자료 → ③ 1곳
- 고름 사건: seq 18(항목 1), seq 19(항목 2). seq 15는 판정(judge), seq 2는 모으기
예시 저장소 examples/bundle/repo(지어낸 것): skills/example-skill, docs/research/분야부품_예시.md
"""

import copy
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from fogmap.bundle import REPO, BundleError, build, check_definition, check_folder, main, parse_compose
from fogmap.check import check_events
from fogmap.count import count_file
from fogmap.record import load

EX = Path(__file__).resolve().parent.parent / "examples" / "bundle"
RECORD, DEFN, OUT, FAKE = EX / "record.jsonl", EX / "definition.json", EX / "out", EX / "repo"
AT = "2026-12-16T09:00:00+09:00"


@pytest.fixture
def defn():
    return json.loads(DEFN.read_text(encoding="utf-8"))


@pytest.fixture
def rows():
    return load(str(RECORD))


def check(d, r):
    return check_definition(d, r, repo=FAKE)


def write_defn(tmp_path, d):
    p = tmp_path / "def.json"
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return str(p)


def add_event(rows, **ev):
    """기록 끝(멈춤 앞)에 사건 하나를 더하고 seq를 다시 붙인다."""
    rows = copy.deepcopy(rows)
    last = rows[-1][1]
    new = {"run": last["run"], "by": "human:tester", "source": "https://example.org/tools", "at": last["at"], **ev}
    rows.insert(len(rows) - 1, (0, new, None))
    for n, (_, e, _) in enumerate(rows, 1):
        e["seq"] = n
    return [(n, e, None) for n, (_, e, _) in enumerate(rows, 1)]


def one(problems, why):
    assert len(problems) == 1 and why in problems[0], problems


# ---------------------------------------------------------------- 증명 관문: 고름 사건과 면제

def test_example_passes(defn, rows):
    assert check(defn, rows) == ([], [])
    assert main(["check", str(RECORD), str(DEFN), str(OUT), "--repo", str(FAKE)]) == 0


def test_tool_without_pick_is_rejected(defn, rows, tmp_path):
    del defn["components"][0]["pick"]
    one(check(defn, rows)[0], "고름 사건(pick)이 없음")
    assert main(["check", str(RECORD), write_defn(tmp_path, defn), "--repo", str(FAKE)]) == 1


@pytest.mark.parametrize("kind", ["domain_pack", "general_skill"])
def test_kind_alone_does_not_exempt(defn, rows, kind):
    c = defn["components"][0]          # 이미지·명령을 그대로 두고 종류만 바꿈
    del c["pick"], c["form"]
    c["kind"] = kind
    one(check(defn, rows)[0], "고름 사건(pick)이 없음")


@pytest.mark.parametrize("kind, path, why", [
    ("tool", "skills/example-skill", "범용 스킬(general_skill)·분야 부품(domain_pack)만"),
    ("general_skill", "skills/none", "skills/ 아래의 스킬 폴더"),
    ("general_skill", "docs/research/분야부품_예시.md", "skills/ 아래의 스킬 폴더"),
    ("general_skill", "skills/../skills/example-skill", "빈 칸·.·.."),
    ("general_skill", "/skills/example-skill", "상대 경로"),
    ("domain_pack", "docs/research/정답목록_분야부품.md", "분야 부품 문서"),
    ("domain_pack", "docs/research/없음.md", "분야 부품 문서"),
    ("domain_pack", "skills/example-skill", "분야 부품 문서"),
])
def test_repo_path_must_be_this_repos_skill_or_pack(defn, rows, kind, path, why):
    c = defn["components"][2]
    c["kind"], c["repo_path"] = kind, path
    if kind == "tool":
        c["form"] = "skill"
    problems = check(defn, rows)[0]
    assert any(why in p for p in problems), problems


@pytest.fixture
def repo(tmp_path):
    """예시 저장소를 고쳐 볼 수 있게 복사."""
    r = tmp_path / "repo"
    shutil.copytree(FAKE, r)
    return r


def _link_dir(link, target):
    """폴더 링크: 심볼릭 링크, 안 되면(윈도 권한 없음) 정션. 둘 다 안 되면 건너뜀."""
    try:
        os.symlink(target, link, target_is_directory=True)
    except OSError:
        if os.name != "nt" or subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                                             capture_output=True).returncode != 0:
            pytest.skip("이 PC에서 폴더 링크를 만들 수 없음")


def test_link_dir_in_skill_is_rejected(defn, rows, repo, tmp_path):
    """검토 2/2 높음: 스킬 폴더 안 링크로 바깥 파일을 묶음에 복사하던 길."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "notes.md").write_text("바깥 글\n", encoding="utf-8")
    _link_dir(repo / "skills" / "example-skill" / "more", outside)
    problems = check_definition(defn, rows, repo=repo)[0]
    one(problems, "more가 링크")
    with pytest.raises(BundleError):
        build(defn, rows, str(tmp_path / "out"), at=AT, repo=repo)
    assert not (tmp_path / "out").exists()


def test_linked_skill_folder_is_rejected(defn, rows, repo, tmp_path):
    shutil.move(str(repo / "skills" / "example-skill"), str(tmp_path / "real-skill"))
    _link_dir(repo / "skills" / "example-skill", tmp_path / "real-skill")
    problems = check_definition(defn, rows, repo=repo)[0]
    assert any("링크" in p or "밖" in p for p in problems), problems


def test_link_file_in_skill_is_rejected(defn, rows, repo, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("바깥 파일\n", encoding="utf-8")
    try:
        os.symlink(secret, repo / "skills" / "example-skill" / "notes.md")
    except OSError:
        pytest.skip("이 PC에서 파일 링크를 만들 수 없음(윈도 권한)")
    one(check_definition(defn, rows, repo=repo)[0], "notes.md가 링크")


@pytest.mark.parametrize("name", [".env", ".env.local", ".env.example", "deploy.pem", "id_rsa", ".npmrc", ".pgpass",
                                  ".netrc", "credentials", "app.conf", "db.ini", "logo.bin"])
def test_file_not_in_copy_list_is_not_copied(defn, rows, repo, tmp_path, name):
    """검토 3/3 높음: 막는 목록(.env·키 파일)에 없던 .pgpass가 복사되던 길 → 받는 종류만 복사."""
    (repo / "skills" / "example-skill" / name).write_text("localhost:5432:app:user:abc123\n", encoding="utf-8")
    problems, warnings = check_definition(defn, rows, repo=repo)
    assert problems == [] and any(name in w and "복사하지 않음" in w for w in warnings), (problems, warnings)
    build(defn, rows, str(tmp_path / "out"), at=AT, repo=repo)
    made = [p.name for p in (tmp_path / "out" / "files").rglob("*")]   # 묶음이 만드는 .env.example은 맨 위에
    assert name not in made and "SKILL.md" in made
    assert all("abc123" not in p.read_text(encoding="utf-8") for p in (tmp_path / "out").rglob("*") if p.is_file())


def test_dot_folder_in_skill_is_not_copied(defn, rows, repo, tmp_path):
    (repo / "skills" / "example-skill" / ".secrets").mkdir()
    (repo / "skills" / "example-skill" / ".secrets" / "notes.md").write_text("abc123\n", encoding="utf-8")
    problems, warnings = check_definition(defn, rows, repo=repo)
    assert problems == [] and any(".secrets/" in w for w in warnings), (problems, warnings)
    build(defn, rows, str(tmp_path / "out"), at=AT, repo=repo)
    assert not any(p.name == "notes.md" for p in (tmp_path / "out").rglob("*"))


@pytest.mark.parametrize("name", ["notes.md", "get.py", "run.sh", "data.json", "table.csv"])
def test_listed_file_in_skill_is_copied(defn, rows, repo, tmp_path, name):
    (repo / "skills" / "example-skill" / name).write_text("쓰는 법\n", encoding="utf-8")
    assert check_definition(defn, rows, repo=repo) == ([], [])
    build(defn, rows, str(tmp_path / "out"), at=AT, repo=repo)
    assert any(p.name == name for p in (tmp_path / "out").rglob("*"))


def test_non_text_file_in_skill_is_rejected(defn, rows, repo):
    (repo / "skills" / "example-skill" / "notes.txt").write_bytes(b"\xff\xfe\x00binary")
    one(check_definition(defn, rows, repo=repo)[0], "UTF-8 글 파일이 아님")


def test_repo_component_cannot_run_container(defn, rows):
    defn["components"][3]["run"] = {"service": "pack", "image": "ghcr.io/x/pack:1"}
    defn["components"][3]["source"] = {"url": "https://example.org/p", "grade": "official"}
    one(check(defn, rows)[0], "run)를 가질 수 없음")


def test_real_repo_skill_is_accepted(defn, rows):
    assert (REPO / "skills" / "fogmap-research" / "SKILL.md").is_file()
    defn["components"] = defn["components"][:2] + [{"name": "조사 스킬", "kind": "general_skill",
                                                     "repo_path": "skills/fogmap-research",
                                                     "source": {"grade": "unverified"}}]
    assert check_definition(defn, rows) == ([], [])


@pytest.mark.parametrize("pick, why", [
    ({"seq": 15, "item": 1}, "judge/A"), ({"seq": 99, "item": 2}, "seq 99 사건이 없음"),
    ({"seq": 18, "item": 2}, "항목은 1인데 정의는 항목 2"), ({"seq": 19}, "꼴"),
])
def test_pick_must_be_this_items_pick(defn, rows, pick, why):
    defn["components"][1]["pick"] = pick
    problems = check(defn, rows)[0]
    assert problems and all("구성 2" in p for p in problems) and why in problems[0], problems


def test_one_pick_cannot_serve_two_components(defn, rows):
    defn["components"][1]["pick"] = {"seq": 18, "item": 1}
    defn["components"][1]["source"]["url"] = defn["components"][0]["source"]["url"]   # 출처 대조는 맞추고 겹침만 봄
    one(check(defn, rows)[0], "구성 1도 씀")


def test_other_items_pick_cannot_be_substituted(defn, rows):
    """검토 2/2 높음: 첫 구성을 빼고 검색 MCP의 고름을 seq 18·항목 1로 바꾸면 중복도 불일치도 없던 길."""
    defn["components"] = defn["components"][1:]
    defn["components"][0]["pick"] = {"seq": 18, "item": 1}
    one(check(defn, rows)[0], "항목 1의 기록")


def test_picked_component_needs_url(defn, rows):
    c = defn["components"][1]
    del c["run"]
    c["source"] = {"grade": "unverified"}
    one(check(defn, rows)[0], "고른 구성은 출처 주소(source.url)가 있어야 함")


def test_url_shared_by_items_is_rejected(defn, rows):
    defn["components"][0]["source"]["url"] = "https://example.org/tools"     # 항목 1~4 모두의 모으기 출처
    one(check(defn, rows)[0], "다른 항목(2, 3, 4)")


def test_later_unpick_is_rejected(defn, rows):
    r = add_event(rows, step="pick", result="unpicked", item=1, reason="다시 보니 안 씀")
    defn["components"][0]["pick"]["seq"] = 18
    problems = check(defn, r)[0]
    assert any("항목 1의 마지막 고름 결정" in p and "unpicked" in p for p in problems), problems


def test_build_refuses_and_writes_nothing(defn, rows, tmp_path):
    del defn["components"][1]["pick"]
    out = tmp_path / "out"
    with pytest.raises(BundleError):
        build(defn, rows, str(out), at=AT, repo=FAKE)
    assert not out.exists()
    assert main(["build", str(RECORD), write_defn(tmp_path, defn), str(out), "--repo", str(FAKE)]) == 1
    assert not out.exists()


def test_record_failing_check_is_rejected(defn, rows):
    bad = copy.deepcopy(rows)
    del bad[-1][1]["reason"]                              # 멈춤 이유 없음 → 기록 검사 문제
    one(check(defn, bad)[0], "기록 검사")
    with pytest.raises(BundleError):
        build(defn, bad, "unused", at=AT, repo=FAKE)


def test_empty_record_is_rejected(defn, rows, tmp_path):
    """같은 종류 구멍: 빈 기록은 기록 검사 문제가 0개라 증명 재료 없이 지나가던 길."""
    defn["components"] = defn["components"][2:]                 # 고름 없는 저장소 구성만
    assert check(defn, rows)[0] == []
    one(check(defn, [])[0], "사건이 없음")
    with pytest.raises(BundleError):
        build(defn, [], str(tmp_path / "out"), at=AT, repo=FAKE)
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("key", ["run", "command", "profile", "ports", "env"])
def test_null_value_is_not_treated_as_missing(defn, rows, key):
    c = defn["components"][0]
    if key == "run":
        c["run"] = None
    else:
        c["run"][key] = None
    assert any("null" in p or "객체가 아님" in p for p in check(defn, rows)[0])


def test_run_name_must_match_record(defn, rows):
    defn["run"] = "other-run"
    one(check(defn, rows)[0], "other-run")


# ---------------------------------------------------------------- 이미지, 출처, 포트

@pytest.mark.parametrize("image, warned", [
    ("ghcr.io/x/y:latest", True), ("ghcr.io/x/y", True), ("localhost:5000/y", True),
    ("ghcr.io/x/y:1.0", False), ("ghcr.io/x/y@sha256:" + "a" * 64, False), ("y:1@sha256:" + "b" * 64, False),
])
def test_image_without_version_warns_not_rejects(defn, rows, image, warned):
    defn["components"][0]["run"]["image"] = image
    problems, warnings = check(defn, rows)
    assert problems == []
    assert bool(warnings) == warned


@pytest.mark.parametrize("image", ["repo:", "repo@sha256:abc", "Repo/Upper:1", "x/y:1 2", "x//y", ":1", "x/y:-a"])
def test_bad_image_reference_is_rejected(defn, rows, image):
    defn["components"][0]["run"]["image"] = image
    one(check(defn, rows)[0], "이미지 참조 꼴")


def test_container_needs_source_url(defn, rows):
    defn["components"][0]["source"] = {"grade": "unverified"}
    one(check(defn, rows)[0], "출처 주소(source.url)가 없음")


def test_host_port_conflict_is_rejected(defn, rows):
    defn["components"][0]["run"]["ports"] = ["9000:80", "8765:1"]
    one(check(defn, rows)[0], "8765")


def test_host_port_compared_as_number(defn, rows):
    defn["components"][0]["run"]["ports"] = ["08765:81"]
    one(check(defn, rows)[0], "호스트 포트 8765이")


def test_service_name_conflict_is_rejected(defn, rows):
    defn["components"][1]["run"]["service"] = "obs-fetch"
    one(check(defn, rows)[0], "서비스 이름 obs-fetch이 구성 1과 겹침")


@pytest.mark.parametrize("port", ["0:80", "70000:80", "80:", "a:b", 8080])
def test_bad_port_is_rejected(defn, rows, port):
    defn["components"][1]["run"]["ports"] = [port]
    assert len(check(defn, rows)[0]) == 1


# ---------------------------------------------------------------- 비밀값

@pytest.mark.parametrize("where, value, why", [
    ("use", "키는 ghp_" + "A" * 30, "GitHub 토큰"),
    ("use", "x_ghp_" + "A" * 30, "GitHub 토큰"),                 # 밑줄 뒤도 잡음
    ("use", "실행 전 TOKEN=abc123", "값 대입"),
    ("use", "api_key: abc123", "값 대입"),
    ("url", "https://user:pw@example.org/x", "http(s) 주소가 아님"),
    ("use", "받는 곳 https://user:pw@example.org/x", "사용자 정보"),
])
def test_secret_value_in_definition_is_rejected(defn, rows, where, value, why):
    c = defn["components"][0]
    if where == "url":
        c["source"]["url"] = value
    else:
        c[where] = value
    problems = check(defn, rows)[0]
    assert any(why in p for p in problems), problems
    assert all("A" * 30 not in p and "abc123" not in p and "pw@" not in p for p in problems)


@pytest.mark.parametrize("cmd", [["app", "--password", "abc123"], ["app", "--db-token=abc"], ["app", "-api-key", "x"]])
def test_secret_flag_in_command_is_rejected(defn, rows, cmd):
    defn["components"][0]["run"]["command"] = cmd
    problems = check(defn, rows)[0]
    assert any("비밀값 인자" in p for p in problems), problems


@pytest.mark.parametrize("cmd", [
    ["sh", "-c", "app --password abc123"], ["/bin/bash", "-lc", "run"], ["cmd", "/c", "run"], ["CMD.EXE", "/K", "run"],
    ["pwsh", "-Command", "run"], ["powershell.exe", "-enc", "cgB1AG4A"], ["env", "sh", "-c", "run"],
    ["busybox", "sh", "-c", "run"], ["C:\\Windows\\System32\\cmd.exe", "/c", "run"],
])
def test_shell_inline_command_is_rejected(defn, rows, cmd):
    """검토 2/2 높음: sh -c 글 안의 비밀 인자는 인자 검사를 비켜 감 → 셸을 거치는 꼴 자체를 막음."""
    defn["components"][0]["run"]["command"] = cmd
    problems = check(defn, rows)[0]
    assert any("셸(" in p for p in problems), problems
    assert all("abc123" not in p for p in problems)


@pytest.mark.parametrize("cmd", [["bash", "run.sh"], ["python", "fetch.py", "--out", "/data"], ["shellcheck", "-c", "x"]])
def test_plain_commands_still_pass(defn, rows, cmd):
    defn["components"][0]["run"]["command"] = cmd
    assert check(defn, rows) == ([], [])


@pytest.mark.parametrize("cmd", [
    ["python", "-c", "import subprocess; subprocess.run(['app','--password','abc123'])"],
    ["python3.12", "-u", "-c", "run()"], ["py", "-Ic", "run()"], ["python", "-Werror", "-c", "run()"],
    ["/usr/bin/env", "python", "-c", "run()"], ["node", "-e", "run()"], ["node", "--eval=run()"],
    ["nodejs", "-r", "dotenv/config", "-p", "run()"], ["bun", "--print", "run()"], ["deno", "eval", "run()"],
    ["perl", "-e", "run()"], ["perl", "-lne", "print"], ["perl", "-E", "say 1"], ["ruby", "-e", "run"],
    ["php", "-r", "run();"], ["lua", "-e", "run()"], ["Rscript", "-e", "run()"], ["awk", "BEGIN{system(\"x\")}"],
])
def test_interpreter_inline_code_is_rejected(defn, rows, cmd):
    """검토 3/3 높음: python -c 글 안의 ['--password','abc123']는 낱말 나누기로도 못 봄 → 한 줄 실행 꼴 자체를 막음."""
    defn["components"][0]["run"]["command"] = cmd
    problems = check(defn, rows)[0]
    assert any("코드 글을 인자로" in p for p in problems), problems
    assert all("abc123" not in p for p in problems)


@pytest.mark.parametrize("cmd", [["python", "get.py", "-c", "config.yaml"], ["python", "-m", "pytest", "-c", "x.ini"],
                                 ["node", "server.js", "-e", "prod"], ["perl", "run.pl"], ["deno", "run", "main.ts"],
                                 ["awk", "-f", "prog.awk", "data.txt"], ["python", "-u", "/app/get.py"]])
def test_interpreter_with_script_file_passes(defn, rows, cmd):
    defn["components"][0]["run"]["command"] = cmd
    assert check(defn, rows) == ([], [])


def test_guide_notes_limit_of_command_check(defn, rows, tmp_path):
    build(defn, rows, str(tmp_path / "out"), at=AT, repo=FAKE)
    assert "실행 명령 인자 안의 글은 검사에 한계가 있음" in (tmp_path / "out" / "GUIDE.md").read_text(encoding="utf-8")


def test_secret_flag_inside_one_argument_is_rejected(defn, rows):
    defn["components"][0]["run"]["command"] = ["python", "-c", "import app; app.main() --password abc123"]
    problems = check(defn, rows)[0]
    assert any("비밀값 인자 --password" in p for p in problems) and all("abc123" not in p for p in problems), problems


@pytest.mark.parametrize("image", ["ghcr.io/org/tokenizer:1.0", "ghcr.io/org/secret-manager:2.1",
                                   "ghcr.io/org/passwordless:1", "ghcr.io/org/auth-token-proxy:3"])
def test_normal_image_name_is_not_secret(defn, rows, tmp_path, image):
    """검토 2/2 중간: 이미지 이름 tokenizer:1.0 을 비밀 이름 대입으로 오인하던 것(회귀)."""
    defn["components"][0]["run"]["image"] = image
    assert check(defn, rows) == ([], [])
    build(defn, rows, str(tmp_path), at=AT, repo=FAKE)
    assert image in (tmp_path / "docker-compose.yml").read_text(encoding="utf-8")


@pytest.mark.parametrize("text", ["tokenizer: 1.0", "passwordless: true", "secretary=김"])
def test_word_with_secret_prefix_is_not_secret(defn, rows, text):
    """낱말 경계: 비밀 낱말로 시작하는 다른 낱말(tokenizer, passwordless)은 대입으로 보지 않음."""
    defn["components"][0]["use"] = "설정 " + text
    assert check(defn, rows) == ([], [])


@pytest.mark.parametrize("text", ["TOKEN=abc123", "SEARCH_TOKEN=abc123", "mytoken=abc123", "api_key: abc123",
                                  "https://e.org/x?token=abc123", "auth_token_file: abc123", "password=abc123"])
def test_secret_assignment_still_caught(defn, rows, text):
    defn["components"][0]["use"] = "실행 전 " + text
    problems = check(defn, rows)[0]
    assert any("값 대입" in p for p in problems) and all("abc123" not in p for p in problems), problems


def test_env_value_is_rejected(defn, rows):
    d = copy.deepcopy(defn)
    d["components"][0]["run"]["environment"] = {"OBS_API_KEY": "abc"}     # 값을 넣으려는 칸
    assert any("모르는 칸 environment" in p for p in check(d, rows)[0])
    d = copy.deepcopy(defn)
    d["components"][0]["run"]["env"] = ["OBS_API_KEY=abc"]
    assert any("설정 이름" in p for p in check(d, rows)[0])


@pytest.mark.parametrize("reason", ["토큰 sk-" + "x" * 30, "password=hunter2"])
def test_secret_from_record_writes_no_file(defn, rows, tmp_path, reason):
    r = copy.deepcopy(rows)
    next(e for _, e, _ in r if e["seq"] == 18)["reason"] = reason
    out = tmp_path / "out"
    with pytest.raises(BundleError) as e:
        build(defn, r, str(out), at=AT, repo=FAKE)
    assert any("GUIDE.md" in p for p in e.value.args[0]) and any("proof.json" in p for p in e.value.args[0])
    assert not out.exists()


def test_bad_at_is_rejected(defn, rows, tmp_path):
    with pytest.raises(BundleError, match="센 시각"):
        build(defn, rows, str(tmp_path / "o"), at="2026-12-16 token=abc", repo=FAKE)
    assert not (tmp_path / "o").exists()


# ---------------------------------------------------------------- 줄바꿈·제어 글자, 이스케이프

@pytest.mark.parametrize("path", [("bundle",), ("components", 0, "name"), ("components", 1, "use")])
def test_newline_in_definition_is_rejected(defn, rows, path):
    obj = defn
    for k in path[:-1]:
        obj = obj[k]
    obj[path[-1]] += "\nTOKEN_NAME_ONLY:\n  x: 1"
    assert any("줄바꿈·제어 글자" in p for p in check(defn, rows)[0])


def test_newline_in_record_is_rejected(defn, rows):
    r = copy.deepcopy(rows)
    next(e for _, e, _ in r if e["seq"] == 19)["reason"] = "검색\n## 가짜 제목"
    assert any("조사 기록의 글에 줄바꿈" in p for p in check(defn, r)[0])


def test_markdown_and_compose_escaped(defn, rows, tmp_path):
    defn["components"][0]["name"] = "a|b [x](http://e) *c* $HOME"
    defn["components"][1]["run"]["command"] = ["echo", "${SECRET_NAME}"]
    build(defn, rows, str(tmp_path), at=AT, repo=FAKE)
    guide = (tmp_path / "GUIDE.md").read_text(encoding="utf-8")
    assert "| a\\|b \\[x\\]\\(http://e\\) \\*c\\* $HOME |" in guide
    doc = parse_compose((tmp_path / "docker-compose.yml").read_text(encoding="utf-8"))
    assert doc["services"]["obs-fetch"]["labels"]["fogmap.component"] == "a|b [x](http://e) *c* $$HOME"
    assert doc["services"]["search-mcp"]["command"] == ["echo", "$${SECRET_NAME}"]


# ---------------------------------------------------------------- 만든 폴더

def test_committed_example_is_what_build_makes(defn, rows, tmp_path):
    build(defn, rows, str(tmp_path), RECORD.name, at=AT, repo=FAKE)
    made = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file())
    have = sorted(p.relative_to(OUT).as_posix() for p in OUT.rglob("*") if p.is_file())
    assert made == have
    for name in have:
        assert (tmp_path / name).read_text(encoding="utf-8") == (OUT / name).read_text(encoding="utf-8"), name
    assert "files/skills/example-skill/SKILL.md" in have and "files/packs/분야부품_예시.md" in have


def test_numbers_come_from_count(defn, rows, tmp_path):
    build(defn, rows, str(tmp_path), RECORD.name, at=AT, repo=FAKE)
    c = count_file(str(RECORD))
    proof = json.loads((tmp_path / "proof.json").read_text(encoding="utf-8"))
    assert proof["count"] == json.loads(json.dumps(c))
    assert proof["proof_counted_at"] == AT
    s, ov, un = c["three"]["seen"], c["three"]["overlap"]["W"], c["three"]["unexplored"]
    assert (s["read"], s["in_scope"], ov["found"], ov["entries"], un["count"]) == (3, 3, 1, 2, 1)   # 손으로 센 값
    for name in ("GUIDE.md", "PROOF.md"):
        text = (tmp_path / name).read_text(encoding="utf-8")
        assert "① 범위 안에서 본 수: 3 / 3 (100.0%)" in text
        assert "② 다른 목록과 겹침(W): 1 / 2 (50.0%)" in text
        assert "③ 어느 목록에도 없는 곳(이름만 앎): 1곳(학회 발표 자료)" in text
    picks = {x["name"]: x.get("picked") for x in proof["components"]}
    assert picks["관측 자료 받는 스크립트"]["seq"] == 18 and picks["자료 검색 MCP 서버"]["seq"] == 19
    assert picks["출처 기록 스킬"] is None
    assert json.loads((tmp_path / "bundle.json").read_text(encoding="utf-8"))["status"] == "draft"


def test_guide_lists_key_names_only(defn, rows, tmp_path):
    build(defn, rows, str(tmp_path), at=AT, repo=FAKE)
    guide = (tmp_path / "GUIDE.md").read_text(encoding="utf-8")
    assert "`OBS_API_KEY`" in guide and "`SEARCH_TOKEN`" in guide
    env = (tmp_path / ".env.example").read_text(encoding="utf-8").split("\n")
    assert [x for x in env if x and not x.startswith("#")] == ["OBS_API_KEY=", "SEARCH_TOKEN="]


def test_compose_parses_to_definition(defn, rows, tmp_path):
    build(defn, rows, str(tmp_path), at=AT, repo=FAKE)
    doc = parse_compose((tmp_path / "docker-compose.yml").read_text(encoding="utf-8"))
    assert set(doc["services"]) == {"obs-fetch", "search-mcp"}
    s = doc["services"]["search-mcp"]
    assert s["image"] == "ghcr.io/example/search-mcp:0.9.0" and s["ports"] == ["8765:8765"]
    assert s["environment"] == {"SEARCH_TOKEN": "${SEARCH_TOKEN}"}
    assert s["profiles"] == ["search"]
    assert "ports" not in doc["services"]["obs-fetch"]


@pytest.mark.parametrize("text, why", [
    ('a:\n  b: "1"\n    c: "2"\n', "들여쓰기가 맞지 않음"),     # 값이 있는 키 아래 더 들여씀
    ('a:\n    b: "1"\n', "2칸 들여써야"),                      # 부모보다 네 칸
    ('a:\n  b:\n  c: "1"\n', "b 아래 줄은 4칸"),
    ('a:\n  - "1"\n   - "2"\n', "두 칸 단위"),
])
def test_bad_indentation_is_rejected(text, why):
    with pytest.raises(ValueError, match=why):
        parse_compose(text)


@pytest.fixture
def folder(tmp_path):
    out = tmp_path / "out"
    shutil.copytree(OUT, out)
    return out


def folder_problems(folder, defn, rows):
    return check_folder(str(folder), defn, rows, RECORD.name, repo=FAKE)[0]


def test_committed_folder_passes(defn, rows, folder):
    assert folder_problems(folder, defn, rows) == []


def before_missed(folder):
    """넷째 숫자가 없던 이전 판(이슈 #234 전) 묶음으로 되돌림: proof.json의 missed 칸과 PROOF.md의 ④ 두 줄을 뺌."""
    p, md = folder / "proof.json", folder / "PROOF.md"
    proof = json.loads(p.read_text(encoding="utf-8"))
    for c in [x["count"] for x in proof.get("counts", [proof])]:
        del c["missed"]
    p.write_text(json.dumps(proof, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    lines = md.read_text(encoding="utf-8").split("\n")
    kept = [x for x in lines if not x.startswith(("④", "   우리가 모은 것"))]
    assert len(lines) - len(kept) == 2 * len(proof.get("counts", [proof]))
    md.write_text("\n".join(kept), encoding="utf-8", newline="\n")


def test_folder_before_missed_passes_and_says_so(defn, rows, folder, capsys):
    before_missed(folder)
    problems, warnings = check_folder(str(folder), defn, rows, RECORD.name, repo=FAKE)
    assert problems == [] and len(warnings) == 1 and "넷째 숫자 없음(이전 판)" in warnings[0]
    assert main(["check", str(RECORD), str(DEFN), str(folder), "--repo", str(FAKE)]) == 0
    assert "넷째 숫자 없음(이전 판)" in capsys.readouterr().out


def test_multi_folder_before_missed_passes(multi, rows, rows2, tmp_path):
    more = [(rows2, None, RECORD2.name)]
    build(multi, rows, str(tmp_path), RECORD.name, at=AT, repo=FAKE, more=more)
    assert check_folder(str(tmp_path), multi, rows, RECORD.name, repo=FAKE, more=more) == ([], [])     # 새 판은 표시 없음
    before_missed(tmp_path)
    problems, warnings = check_folder(str(tmp_path), multi, rows, RECORD.name, repo=FAKE, more=more)
    assert problems == [] and len(warnings) == 1 and "넷째 숫자 없음(이전 판)" in warnings[0]


@pytest.mark.parametrize("name, old, new", [("proof.json", '"read": 3', '"read": 30'), ("PROOF.md", "3 / 3", "4 / 3"),
                                            ("PROOF.md", "1 / 2", "2 / 2"), ("proof.json", '"count": 1,', '"count": 2,')])
def test_folder_before_missed_still_checks_three_numbers(defn, rows, folder, name, old, new):
    before_missed(folder)
    p = folder / name
    text = p.read_text(encoding="utf-8")
    assert old in text
    p.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")
    one(folder_problems(folder, defn, rows), f"{name}이 기록과 정의로 다시 만든 것과 다름")


def test_missed_removed_from_one_file_only_is_rejected(defn, rows, folder):
    """proof.json에서만 넷째 숫자를 지우면 이전 판이 아니라 고친 것: PROOF.md와 어긋나 거부."""
    md = (folder / "PROOF.md").read_text(encoding="utf-8")
    before_missed(folder)
    (folder / "PROOF.md").write_text(md, encoding="utf-8", newline="\n")
    one(folder_problems(folder, defn, rows), "PROOF.md이 기록과 정의로 다시 만든 것과 다름")


@pytest.mark.parametrize("name, edit, why", [
    ("docker-compose.yml", lambda t: t.replace("    image:", "\timage:", 1), "문법"),
    ("docker-compose.yml", lambda t: t.replace('    command:', '      command:', 1), "문법"),
    ("docker-compose.yml", lambda t: t + '  extra:\n    image: "ghcr.io/x/y:1"\n', "다시 만든 것과 다름"),
    ("docker-compose.yml", lambda t: t.replace("    labels:", "    privileged: true\n    labels:", 1), "다시 만든 것과 다름"),
    ("docker-compose.yml", lambda t: t.replace("    labels:", '    volumes: ["/:/host"]\n    labels:', 1), "다시 만든 것과 다름"),
    ("docker-compose.yml", lambda t: t.replace('"/data"]', '"/etc"]'), "다시 만든 것과 다름"),
    ("docker-compose.yml", lambda t: t.replace('obs-fetch:1.4.2', 'obs-fetch:9.9.9'), "다시 만든 것과 다름"),
    ("proof.json", lambda t: t.replace('"read": 3', '"read": 30', 1), "다시 만든 것과 다름"),
    ("proof.json", lambda t: t.replace('"seq": 19', '"seq": 18', 1), "다시 만든 것과 다름"),
    ("bundle.json", lambda t: t.replace('"obs-fetch"', '"obs-x"', 1), "다시 만든 것과 다름"),
    ("PROOF.md", lambda t: t.replace("3 / 3", "4 / 3", 1), "다시 만든 것과 다름"),
    ("files/packs/분야부품_예시.md", lambda t: t + "더함\n", "다시 만든 것과 다름"),
])
def test_tampered_folder_is_rejected(defn, rows, folder, name, edit, why):
    p = folder / name
    p.write_text(edit(p.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    problems = folder_problems(folder, defn, rows)
    assert any(why in x for x in problems), problems


def test_compose_value_tamper_also_reports_secret(defn, rows, folder):
    p = folder / "docker-compose.yml"
    p.write_text(p.read_text(encoding="utf-8").replace('"${SEARCH_TOKEN}"', '"real-value"'), encoding="utf-8",
                 newline="\n")
    problems = folder_problems(folder, defn, rows)
    assert any("값 대입" in x for x in problems) and any("다시 만든 것과 다름" in x for x in problems), problems


@pytest.mark.parametrize("name, text, why", [
    (".env.example", "OBS_API_KEY=abc\n", "다시 만든 것과 다름"),
    (".env", "OBS_API_KEY=\n", "만들 수 없는 파일 .env"),
    ("GUIDE.md", "키: sk-" + "x" * 30 + "\n", "비밀값"),
])
def test_secret_in_folder_is_rejected(defn, rows, folder, name, text, why):
    (folder / name).write_text(text, encoding="utf-8", newline="\n")
    problems = folder_problems(folder, defn, rows)
    assert any(why in x for x in problems), problems


def test_missing_file_is_rejected(defn, rows, folder):
    (folder / "PROOF.md").unlink()
    one(folder_problems(folder, defn, rows), "없는 파일: PROOF.md")


@pytest.mark.parametrize("at", [None, 12, "", "어제", "2026-02-30T09:00", "drop"])
def test_bad_proof_time_rejects_whole_folder(defn, rows, folder, at):
    """검토 2/2 높음: 센 시각을 null 등으로 바꾸고 컴포즈에 privileged를 더해도 통과하던 길."""
    p = folder / "proof.json"
    proof = json.loads(p.read_text(encoding="utf-8"))
    if at == "drop":
        del proof["proof_counted_at"]
    else:
        proof["proof_counted_at"] = at
    p.write_text(json.dumps(proof, ensure_ascii=False), encoding="utf-8", newline="\n")
    c = folder / "docker-compose.yml"
    c.write_text(c.read_text(encoding="utf-8").replace("    labels:", "    privileged: true\n    labels:", 1),
                 encoding="utf-8", newline="\n")
    problems = folder_problems(folder, defn, rows)
    assert any("센 시각" in x for x in problems), problems
    assert main(["check", str(RECORD), str(DEFN), str(folder), "--repo", str(FAKE)]) == 1


@pytest.mark.parametrize("name", ["proof.json", "docker-compose.yml", "bundle.json"])
def test_missing_required_file_rejected_even_without_time(defn, rows, folder, name):
    (folder / name).unlink()
    (folder / "PROOF.md").unlink()
    problems = folder_problems(folder, defn, rows)
    assert any("없는 파일" in x and name in x and "PROOF.md" in x for x in problems), problems


def test_docker_compose_config(defn, rows):
    if not shutil.which("docker"):
        pytest.skip("도커가 없어 docker compose config로는 확인 못 함")
    problems, warnings = check_folder(str(OUT), defn, rows, RECORD.name, docker=True, repo=FAKE)
    assert problems == [] and warnings == []


def test_cli_cannot_open(tmp_path):
    assert main(["check", str(tmp_path / "없음.jsonl"), str(DEFN)]) == 2
    assert main(["check", str(RECORD), str(tmp_path / "없음.json")]) == 2


# ---------------------------------------------------------------- 형식 2(이슈 #72): 출처 칸

ORIGIN = {"url": "https://ghcr.io/v2/example/obs-fetch/tags/list", "seen": "2026-12-16"}


def origin_for(image):
    """ghcr.io/<경로>:<판> 이미지의 공식 주소(태그 목록)."""
    return {"url": f"https://ghcr.io/v2/{image.split('/', 1)[1].split(':')[0]}/tags/list", "seen": "2026-12-16"}


@pytest.fixture
def defn2(defn):
    """예시 정의를 형식 2로: 컨테이너마다 출처 칸(확인한 공식 주소와 본 날짜). 이음의 근거는 기록의 설치 대상 확인 사건."""
    d = copy.deepcopy(defn)
    d["format"] = 2
    for c in d["components"]:
        if "run" in c:
            c["run"]["origin"] = origin_for(c["run"]["image"])
    return d


def test_format_2_with_origin_passes(defn2, rows, tmp_path):
    assert check(defn2, rows) == ([], [])
    build(defn2, rows, str(tmp_path), at=AT, repo=FAKE)
    guide = (tmp_path / "GUIDE.md").read_text(encoding="utf-8")
    assert "## 확인한 공식 주소" in guide
    assert "- 관측 자료 받는 스크립트: 이미지 `ghcr.io/example/obs-fetch:1.4.2`, " \
           "[확인한 곳](<https://ghcr.io/v2/example/obs-fetch/tags/list>), 본 날짜 2026-12-16" in guide
    assert json.loads((tmp_path / "bundle.json").read_text(encoding="utf-8"))["format"] == 2
    assert check_folder(str(tmp_path), defn2, rows, repo=FAKE)[0] == []


def test_format_1_output_has_no_origin_section(defn, rows, tmp_path):
    build(defn, rows, str(tmp_path), at=AT, repo=FAKE)
    assert "확인한 공식 주소" not in (tmp_path / "GUIDE.md").read_text(encoding="utf-8")
    assert "format" not in json.loads((tmp_path / "bundle.json").read_text(encoding="utf-8"))


def test_explicit_format_1_is_same_as_none(defn, rows):
    defn["format"] = 1
    assert check(defn, rows) == ([], [])


@pytest.mark.parametrize("fmt", [11, 0, "2", True, None])
def test_bad_format_is_rejected(defn, rows, fmt):
    defn["format"] = fmt          # 3은 이슈 #206에서 받는 형식이 됨(첫 작업 예제 칸, tests/test_bundle_example.py)
    assert any("format이 1·2·3·4·5·6·7·8·9·10 가운데 하나가 아님" in p for p in check(defn, rows)[0])


def test_container_without_origin_is_rejected_in_format_2(defn2, rows):
    del defn2["components"][0]["run"]["origin"]
    one(check(defn2, rows)[0], "출처 칸(run.origin)이 없음")


@pytest.mark.parametrize("origin, why", [
    ({"url": "https://example.org/x"}, "꼴이어야 함"),                       # 본 날짜 빠짐
    ({"seen": "2026-12-16"}, "꼴이어야 함"),                                 # 주소 빠짐
    ({"url": "https://example.org/x", "seen": "2026-12-16", "note": "x"}, "꼴이어야 함"),
    (None, "꼴이어야 함"),
    ({"url": "ftp://example.org/x", "seen": "2026-12-16"}, "origin.url이 http(s) 주소가 아님"),
    ({"url": "https://u:p@example.org/x", "seen": "2026-12-16"}, "origin.url이 http(s) 주소가 아님"),
    ({"url": "https://example.org/x", "seen": "2026-02-30"}, "본 날짜(YYYY-MM-DD)"),
    ({"url": "https://example.org/x", "seen": "2026-12-16T09:00"}, "본 날짜(YYYY-MM-DD)"),
    ({"url": "https://example.org/x", "seen": ""}, "본 날짜(YYYY-MM-DD)"),
])
def test_bad_origin_is_rejected(defn2, rows, origin, why):
    defn2["components"][0]["run"]["origin"] = origin
    problems = check(defn2, rows)[0]
    assert any(why in p for p in problems), problems


def test_origin_needs_format_2(defn, rows):
    defn["components"][0]["run"]["origin"] = dict(ORIGIN)
    one(check(defn, rows)[0], "origin 칸은 \"format\": 2 정의에서만")


def test_newline_and_secret_in_origin_are_rejected(defn2, rows):
    defn2["components"][0]["run"]["origin"]["seen"] = "2026-12-16\n  privileged: true"
    defn2["components"][1]["run"]["origin"]["url"] = "https://example.org/x?token=abc123"
    problems = check(defn2, rows)[0]
    assert any("줄바꿈·제어 글자" in p for p in problems) and any("값 대입" in p for p in problems), problems
    assert all("abc123" not in p for p in problems)


# ---------------------------------------------------------------- 형식 2: 라이브러리(패키지)

PKG = {"registry": "npm", "name": "obs-fetch", "version": "1.4.2",
       "origin": {"url": "https://registry.npmjs.org/obs-fetch/1.4.2", "seen": "2026-12-16"}}
PKG_ORIGIN = {"npm": "https://registry.npmjs.org/{}/latest", "pypi": "https://pypi.org/pypi/{}/json"}


def set_pkg(c, **kw):
    """패키지 칸을 바꾸고 origin 주소를 그 저장소 종류·이름의 공식 주소로 맞춤."""
    p = c["package"]
    p.update(kw)
    p["origin"]["url"] = PKG_ORIGIN[p["registry"]].format(p["name"])


@pytest.fixture
def lrows(rows):
    """예시 기록 + 항목 1의 패키지 설치 대상 확인 사건(npm obs-fetch, pypi obs-fetch·obs_fetch)."""
    for reg, name in (("npm", "obs-fetch"), ("pypi", "obs-fetch"), ("pypi", "obs_fetch")):
        rows = add_event(rows, step="target", result="confirmed", item=1, target=name,
                         source=PKG_ORIGIN[reg].format(name))
    return rows


@pytest.fixture
def lib2(defn2):
    """첫 구성(고름 seq 18, 항목 1)을 컨테이너 대신 코드에 넣어 쓰는 라이브러리로."""
    c = defn2["components"][0]
    del c["run"]
    c["form"] = "library"
    c["package"] = copy.deepcopy(PKG)
    return defn2


def test_library_passes_and_gets_install_line(lib2, lrows, tmp_path):
    assert check(lib2, lrows) == ([], [])
    build(lib2, lrows, str(tmp_path), at=AT, repo=FAKE)
    guide = (tmp_path / "GUIDE.md").read_text(encoding="utf-8")
    assert "| 관측 자료 받는 스크립트 | 고른 도구(라이브러리) |" in guide
    assert "npm `obs-fetch@1.4.2`" in guide
    assert "- 관측 자료 받는 스크립트: `npm install obs-fetch@1.4.2`" in guide
    assert "패키지 npm `obs-fetch@1.4.2`, [확인한 곳](<https://registry.npmjs.org/obs-fetch/1.4.2>), 본 날짜 2026-12-16" in guide
    doc = parse_compose((tmp_path / "docker-compose.yml").read_text(encoding="utf-8"))
    assert set(doc["services"]) == {"search-mcp"}                       # 라이브러리는 컴포즈에 없음
    proof = json.loads((tmp_path / "proof.json").read_text(encoding="utf-8"))
    assert proof["components"][0]["picked"]["seq"] == 18                # 고름 근거는 다른 구성과 같음
    assert check_folder(str(tmp_path), lib2, lrows, repo=FAKE)[0] == []


def test_pypi_package_install_line(lib2, lrows, tmp_path):
    set_pkg(lib2["components"][0], registry="pypi", name="obs_fetch", version="3.67.1")
    assert check(lib2, lrows) == ([], [])
    build(lib2, lrows, str(tmp_path), at=AT, repo=FAKE)
    guide = (tmp_path / "GUIDE.md").read_text(encoding="utf-8")
    assert "`pip install obs_fetch==3.67.1`" in guide
    assert "python -m venv .venv\n.venv\\Scripts\\python -m pip install obs_fetch==3.67.1\n" in guide


def test_guide_never_says_no_key_for_what_it_did_not_check(lib2, lrows, tmp_path):
    """가입해야 쓰는 웹 서비스가 든 셋업에 '키 없음'이라고 적혀 사용자가 막혔다(12-23 처음부터 끝까지 써 보기)."""
    def keys():
        build(lib2, lrows, str(tmp_path), at=AT, repo=FAKE)
        return (tmp_path / "GUIDE.md").read_text(encoding="utf-8").split("## 필요한 계정과 키")[1].split("\n## ")[0]
    with_env = keys()
    assert "확인하지 않음" in with_env and "- 없음" not in with_env and "- `" in with_env     # 컨테이너가 받는 이름은 그대로 적음
    lib2["components"] = lib2["components"][:1]
    assert "확인하지 않음" in keys() and "- 없음" not in keys() and "- `" not in keys()


@pytest.mark.parametrize("version", ["latest", "^1.4.2", "~1.4", "1.x", "*", ">=1.0", "1.4", "", 142, None, "1.4.2 || 2"])
def test_library_without_exact_version_is_rejected(lib2, lrows, version):
    lib2["components"][0]["package"]["version"] = version
    one(check(lib2, lrows)[0], "정확한 판 꼴이 아님")


def test_library_without_version_is_rejected(lib2, lrows):
    del lib2["components"][0]["package"]["version"]
    one(check(lib2, lrows)[0], "package.version이 없음(판은 필수")


@pytest.mark.parametrize("edit, why", [
    (lambda c: c.pop("package"), "패키지 칸(package"),
    (lambda c: c["package"].pop("origin"), "출처 칸(package.origin)이 없음"),
    (lambda c: c["package"]["origin"].pop("seen"), "package.origin은"),
    (lambda c: c["package"].update(registry="cargo"), "package.registry가 npm, pypi"),
    (lambda c: c["package"].update(name="../evil"), "npm 패키지 이름 꼴"),
    (lambda c: c["package"].update(name="Three"), "npm 패키지 이름 꼴"),
    (lambda c: c["package"].update(extra="x"), "package에 모르는 칸 extra"),
    (lambda c: c.update(package="three@1.0.0"), "package가 객체가 아님"),
    (lambda c: c.update(run={"service": "lib", "image": "ghcr.io/x/lib:1"}), "컨테이너(run)를 가질 수 없음"),
])
def test_bad_library_is_rejected(lib2, lrows, edit, why):
    edit(lib2["components"][0])
    problems = check(lib2, lrows)[0]
    assert any(why in p for p in problems), problems


def test_library_still_needs_pick_and_matching_source(lib2, lrows):
    """고름 관문과 출처 대조는 다른 구성과 같음: 고름 없음, 다른 항목의 고름 빌려 쓰기 모두 거부."""
    no_pick = copy.deepcopy(lib2)
    del no_pick["components"][0]["pick"]
    one(check(no_pick, lrows)[0], "고름 사건(pick)이 없음")
    borrow = copy.deepcopy(lib2)
    borrow["components"] = borrow["components"][:1]
    borrow["components"][0]["pick"] = {"seq": 19, "item": 2}       # 검색 MCP의 고름을 빌림
    assert any("항목 2의 기록" in p for p in check(borrow, lrows)[0])


def test_library_needs_format_2(defn, rows):
    c = defn["components"][0]
    del c["run"]
    c["form"] = "library"
    c["package"] = copy.deepcopy(PKG)
    problems = check(defn, rows)[0]
    assert any("form이 mcp_server, skill, data_script, app 중 하나가 아님" in p for p in problems), problems
    assert any("package 칸은 \"format\": 2 정의에서만" in p for p in problems), problems


def test_package_only_for_picked_tool(defn2, rows):
    defn2["components"][2]["package"] = copy.deepcopy(PKG)        # 범용 스킬에 패키지
    one(check(defn2, rows)[0], "고른 도구(tool)만")


def test_package_on_container_is_rejected(defn2, rows):
    defn2["components"][0]["package"] = copy.deepcopy(PKG)
    one(check(defn2, rows)[0], "함께 쓰지 않음")


def test_package_on_app_without_container_passes(lib2, lrows):
    lib2["components"][0]["form"] = "app"                          # pip로 까는 명령 도구
    assert check(lib2, lrows) == ([], [])


# ---------------------------------------------------------------- 형식 2: 이름 붙인 저장 공간

def test_named_volume_passes_and_is_declared(defn2, rows, tmp_path):
    defn2["components"][0]["run"]["volumes"] = [{"name": "obs-data", "target": "/data"}]
    defn2["components"][1]["run"]["volumes"] = [{"name": "obs-data", "target": "/srv/shared"},
                                                {"name": "search_index", "target": "/var/lib/search"}]
    assert check(defn2, rows) == ([], [])
    build(defn2, rows, str(tmp_path), at=AT, repo=FAKE)
    doc = parse_compose((tmp_path / "docker-compose.yml").read_text(encoding="utf-8"))
    assert doc["services"]["obs-fetch"]["volumes"] == ["obs-data:/data"]
    assert doc["services"]["search-mcp"]["volumes"] == ["obs-data:/srv/shared", "search_index:/var/lib/search"]
    assert doc["volumes"] == {"obs-data": {}, "search_index": {}}
    guide = (tmp_path / "GUIDE.md").read_text(encoding="utf-8")
    assert "- `obs-data` → `/data` (관측 자료 받는 스크립트)" in guide
    assert check_folder(str(tmp_path), defn2, rows, repo=FAKE)[0] == []
    if shutil.which("docker"):
        assert check_folder(str(tmp_path), defn2, rows, docker=True, repo=FAKE) == ([], [])


@pytest.mark.parametrize("name, why", [
    ("/var/run/docker.sock", "도커 소켓"), ("docker.sock", "도커 소켓"), ("//./pipe/docker_engine", "도커 소켓"),
    ("/home/me/data", "호스트 경로"), ("C:\\Users\\me", "호스트 경로"), ("C:/Users/me", "호스트 경로"),
    ("./data", "호스트 경로"), ("../data", "호스트 경로"), ("~/data", "호스트 경로"), (".", "호스트 경로"),
    ("${HOME}", "호스트 경로"), ("data:/etc", "호스트 경로"),
    ("Data", "소문자"), ("", "소문자"), ("-x", "소문자"), (None, "소문자"),
])
def test_host_path_socket_volume_is_rejected(defn2, rows, name, why):
    defn2["components"][0]["run"]["volumes"] = [{"name": name, "target": "/data"}]
    problems = check(defn2, rows)[0]
    assert any("저장 공간 이름" in p and why in p for p in problems), problems


@pytest.mark.parametrize("target", ["data", "/", "/data/../etc", "/./x", "/data:ro", "/da ta", "", "C:/data", "//x", "/x/"])
def test_bad_volume_target_is_rejected(defn2, rows, target):
    defn2["components"][0]["run"]["volumes"] = [{"name": "obs-data", "target": target}]
    one(check(defn2, rows)[0], "컨테이너 안 절대 경로")


@pytest.mark.parametrize("vols, why", [
    ("obs-data:/data", "하나 이상 든 목록"), ([], "하나 이상 든 목록"), (None, "null"),
    (["obs-data:/data"], "꼴이어야 함"), ([{"name": "obs-data"}], "꼴이어야 함"),
    ([{"name": "a", "target": "/d", "read_only": False}], "꼴이어야 함"),
    ([{"name": "a", "target": "/d"}, {"name": "b", "target": "/d"}], "두 번"),
])
def test_bad_volume_list_is_rejected(defn2, rows, vols, why):
    defn2["components"][0]["run"]["volumes"] = vols
    problems = check(defn2, rows)[0]
    assert any(why in p for p in problems), problems


def test_volume_needs_format_2(defn, rows):
    defn["components"][0]["run"]["volumes"] = [{"name": "obs-data", "target": "/data"}]
    one(check(defn, rows)[0], "volumes 칸은 \"format\": 2 정의에서만")


def test_volume_tamper_in_folder_is_rejected(defn2, rows, tmp_path):
    """만든 폴더의 저장 공간을 이 PC 폴더로 바꾸면 다시 만든 것과 달라 거부."""
    defn2["components"][0]["run"]["volumes"] = [{"name": "obs-data", "target": "/data"}]
    build(defn2, rows, str(tmp_path), at=AT, repo=FAKE)
    p = tmp_path / "docker-compose.yml"
    p.write_text(p.read_text(encoding="utf-8").replace('"obs-data:/data"', '"/:/data"'), encoding="utf-8", newline="\n")
    assert any("다시 만든 것과 다름" in x for x in check_folder(str(tmp_path), defn2, rows, repo=FAKE)[0])


# ---------------------------------------------------------------- 형식 2: 여러 조사 기록

RECORD2 = EX / "record2.jsonl"
STAR = {"name": "별 위치 계산 라이브러리", "kind": "tool", "form": "library",
        "pick": {"run": "example-bundle-2", "seq": 11, "item": 1},
        "source": {"url": "https://example.org/libs/star-calc", "grade": "official"},
        "package": {"registry": "npm", "name": "star-calc", "version": "2.1.0",
                    "origin": {"url": "https://registry.npmjs.org/star-calc/2.1.0", "seen": "2026-12-16"}}}


@pytest.fixture
def rows2():
    return load(str(RECORD2))


@pytest.fixture
def multi(defn2):
    """조사 기록 둘: example-bundle(seq 18·19)과 example-bundle-2(seq 11)."""
    d = copy.deepcopy(defn2)
    del d["run"]
    d["runs"] = ["example-bundle", "example-bundle-2"]
    for c in d["components"]:
        if "pick" in c:
            c["pick"]["run"] = "example-bundle"
    d["components"].insert(2, copy.deepcopy(STAR))
    return d


def mcheck(d, rows, rows2):
    return check_definition(d, rows, repo=FAKE, more=[(rows2, None, RECORD2.name)])


def test_two_records_pass_and_counts_stay_apart(multi, rows, rows2, tmp_path):
    assert mcheck(multi, rows, rows2) == ([], [])
    build(multi, rows, str(tmp_path), RECORD.name, at=AT, repo=FAKE, more=[(rows2, None, RECORD2.name)])
    proof = json.loads((tmp_path / "proof.json").read_text(encoding="utf-8"))
    assert "count" not in proof and proof["runs"] == ["example-bundle", "example-bundle-2"]
    assert [(x["run"], x["record_file"]) for x in proof["counts"]] == [("example-bundle", "record.jsonl"),
                                                                       ("example-bundle-2", "record2.jsonl")]
    assert proof["counts"][0]["count"] == json.loads(json.dumps(count_file(str(RECORD))))   # 기록마다 따로
    assert proof["counts"][1]["count"] == json.loads(json.dumps(count_file(str(RECORD2))))
    star = proof["components"][2]["picked"]
    assert (star["run"], star["seq"], star["item"]) == ("example-bundle-2", 11, 1)
    assert proof["components"][0]["picked"]["run"] == "example-bundle"
    for name in ("GUIDE.md", "PROOF.md"):
        text = (tmp_path / name).read_text(encoding="utf-8")
        assert "조사 기록마다 따로 센 숫자(합치지 않음)" in text
        assert "① 범위 안에서 본 수: 3 / 3 (100.0%)" in text and "① 범위 안에서 본 수: 2 / 2 (100.0%)" in text
        assert "5 / 5" not in text                                        # 합친 숫자는 없음
    proof_md = (tmp_path / "PROOF.md").read_text(encoding="utf-8")
    assert "고름 사건 example-bundle-2#11, 항목 1(별 위치 계산 라이브러리)" in proof_md
    assert "이 묶음을 만든 조사 기록: example-bundle (`record.jsonl`), example-bundle-2 (`record2.jsonl`)" in proof_md
    doc = parse_compose((tmp_path / "docker-compose.yml").read_text(encoding="utf-8"))
    assert doc["services"]["obs-fetch"]["labels"]["fogmap.pick"] == "example-bundle#18"
    folder = check_folder(str(tmp_path), multi, rows, RECORD.name, repo=FAKE, more=[(rows2, None, RECORD2.name)])
    assert folder == ([], [])


def test_two_records_cli(multi, tmp_path):
    d = write_defn(tmp_path, multi)
    out = tmp_path / "out"
    base = [str(RECORD), d, "--repo", str(FAKE), "--record", str(RECORD2)]
    assert main(["build", *base[:2], str(out), *base[2:], "--at", AT]) == 0
    assert main(["check", *base[:2], str(out), *base[2:]]) == 0
    assert main(["check", *base[:2], str(out), "--repo", str(FAKE)]) == 1            # 기록 하나를 빼면 거부
    assert main(["check", *base, "--record", str(tmp_path / "없음.jsonl")]) == 2


def test_pick_of_other_run_is_rejected(multi, rows, rows2):
    multi["components"][2]["pick"]["run"] = "other-run"
    one(mcheck(multi, rows, rows2)[0], "이 묶음의 조사(runs)가 아님(다른 조사의 고름")


def test_pick_pointing_to_wrong_run_is_rejected(multi, rows, rows2):
    """라이브러리의 고름(example-bundle-2 seq 11)을 다른 조사 example-bundle의 seq 11로 적으면 그 조사의 사건으로 봄."""
    multi["components"][2]["pick"]["run"] = "example-bundle"
    problems = mcheck(multi, rows, rows2)[0]
    assert any("seq 11 사건은 고름(pick/picked)이 아니라" in p for p in problems), problems


def _shift_pick_to_18(rows2):
    """둘째 기록의 고름(seq 11)을 seq 18로: 고름 앞에 후보 7개(항목 3~9)를 더함. 첫 기록의 고름도 seq 18."""
    evs = copy.deepcopy([e for _, e, _ in rows2])
    extra = [{"run": "example-bundle-2", "step": "collect", "result": "candidate", "by": "rule:test",
              "source": "https://example.org/libs", "at": "2026-12-16", "item": i, "name": f"다른 라이브러리 {i}",
              "from": ["L"]} for i in range(3, 10)]
    evs = evs[:10] + extra + evs[10:]
    for n, e in enumerate(evs, 1):
        e["seq"] = n
    return [(n, e, None) for n, e in enumerate(evs, 1)]


def test_same_seq_in_two_runs_is_not_a_clash(multi, rows, rows2):
    """검토 1/2 지적 5: 한 고름은 한 구성을 (조사, seq)로 셈. 두 조사에 실제로 같은 번호(18)의 고름이 있음."""
    r2 = _shift_pick_to_18(rows2)
    assert check_events(r2, None) == []
    assert next(e for _, e, _ in r2 if e["step"] == "pick")["seq"] == 18
    multi["components"][2]["pick"]["seq"] = 18
    assert multi["components"][0]["pick"] == {"run": "example-bundle", "seq": 18, "item": 1}
    assert mcheck(multi, rows, r2) == ([], [])


def test_same_seq_reused_in_one_run_is_rejected(multi, rows, rows2):
    """같은 조사의 같은 고름을 두 구성이 쓰면 거부(다른 조사의 같은 번호와는 구별)."""
    r2 = _shift_pick_to_18(rows2)
    multi["components"][2]["pick"]["seq"] = 18
    multi["components"].append(copy.deepcopy(multi["components"][2]))
    multi["components"][-1]["name"] = "같은 고름을 또 쓴 라이브러리"
    problems = mcheck(multi, rows, r2)[0]
    assert len(problems) == 1 and "seq 18 고름 사건을 구성 3도 씀" in problems[0], problems


def test_pick_without_run_is_rejected_when_many(multi, rows, rows2):
    del multi["components"][2]["pick"]["run"]
    one(mcheck(multi, rows, rows2)[0], "pick.run이 없음")


@pytest.mark.parametrize("edit, more, why", [
    (lambda d: None, [], "조사 example-bundle-2의 기록을 주지 않음"),
    (lambda d: d["runs"].pop(), None, "조사 기록 example-bundle-2이 정의의 runs에 없음"),
    (lambda d: d["runs"].append("example-bundle"), None, "같은 조사가 두 번"),
    (lambda d: d.update(runs=[]), None, "runs가 비어 있지 않은 글"),
    (lambda d: d.update(runs="example-bundle"), None, "runs가 비어 있지 않은 글"),
    (lambda d: d.update(run="example-bundle"), None, "run과 runs를 함께 쓰지 않음"),
])
def test_runs_and_records_must_match(multi, rows, rows2, edit, more, why):
    edit(multi)
    more = [(rows2, None, "r2")] if more is None else more
    problems = check_definition(multi, rows, repo=FAKE, more=more)[0]
    assert any(why in p for p in problems), problems


def test_same_record_twice_is_rejected(multi, rows, rows2):
    problems = check_definition(multi, rows, repo=FAKE, more=[(rows2, None), (rows2, None)])[0]
    assert any("example-bundle-2의 기록을 두 번" in p for p in problems), problems


def test_record_with_two_runs_is_rejected(multi, rows, rows2):
    mixed = copy.deepcopy(rows2)
    mixed[0][1]["run"] = "example-bundle"
    problems = mcheck(multi, rows, mixed)[0]
    assert any("run이 하나가 아님" in p for p in problems), problems


def test_each_record_is_checked(multi, rows, rows2, tmp_path):
    bad = copy.deepcopy(rows2)
    del bad[-1][1]["reason"]                              # 둘째 기록만 기록 검사 문제
    problems = mcheck(multi, rows, bad)[0]
    assert any("조사 기록 example-bundle-2이 기록 검사를 통과하지 못함" in p for p in problems), problems
    assert any("조사 기록 r9에 사건이 없음" in p or "사건이 없음" in p
               for p in check_definition(multi, rows, repo=FAKE, more=[([], None, "r9")])[0])
    nl = copy.deepcopy(rows2)
    nl[10][1]["reason"] = "계산\n## 가짜 제목"
    assert any("조사 기록 example-bundle-2의 글에 줄바꿈" in p for p in mcheck(multi, rows, nl)[0])
    with pytest.raises(BundleError):
        build(multi, rows, str(tmp_path / "o"), at=AT, repo=FAKE, more=[(bad, None, "r2")])
    assert not (tmp_path / "o").exists()


def test_secret_in_second_record_writes_no_file(multi, rows, rows2, tmp_path):
    r2 = copy.deepcopy(rows2)
    r2[10][1]["reason"] = "토큰 sk-" + "x" * 30
    with pytest.raises(BundleError) as e:
        build(multi, rows, str(tmp_path / "o"), at=AT, repo=FAKE, more=[(r2, None, "r2")])
    assert any("PROOF.md" in p for p in e.value.args[0])
    assert not (tmp_path / "o").exists()


def test_more_records_without_runs_is_rejected(defn, rows, rows2):
    problems = check_definition(defn, rows, repo=FAKE, more=[(rows2, None, "r2")])[0]
    assert any("정의에 runs(조사 기록 목록, format 2)가 없음" in p for p in problems), problems


def test_runs_needs_format_2(defn, rows, rows2):
    del defn["run"]
    defn["runs"] = ["example-bundle", "example-bundle-2"]
    problems = check_definition(defn, rows, repo=FAKE, more=[(rows2, None, "r2")])[0]
    assert any("runs 칸은 \"format\": 2 정의에서만" in p for p in problems), problems


def test_single_run_pick_run_must_match(defn2, rows):
    defn2["components"][0]["pick"]["run"] = "example-bundle"
    assert check(defn2, rows) == ([], [])
    defn2["components"][0]["pick"]["run"] = "other-run"
    one(check(defn2, rows)[0], "pick.run이 정의의 run과 다름")


def test_pick_run_needs_format_2(defn, rows):
    defn["components"][0]["pick"]["run"] = "example-bundle"
    one(check(defn, rows)[0], "pick.run 칸은 \"format\": 2 정의에서만")


def test_multi_folder_tamper_is_rejected(multi, rows, rows2, tmp_path):
    more = [(rows2, None, RECORD2.name)]
    build(multi, rows, str(tmp_path), RECORD.name, at=AT, repo=FAKE, more=more)
    p = tmp_path / "proof.json"
    p.write_text(p.read_text(encoding="utf-8").replace('"read": 2', '"read": 20', 1), encoding="utf-8", newline="\n")
    problems = check_folder(str(tmp_path), multi, rows, RECORD.name, repo=FAKE, more=more)[0]
    assert any("proof.json이 기록과 정의로 다시 만든 것과 다름" in x for x in problems), problems


# ---------------------------------------------------------------- 형식 2: 묶을 때 확인한 것

def test_confirmed_shown_apart_from_record_reason(defn2, rows, tmp_path):
    defn2["components"][0]["confirmed"] = "README에서 하루 한 번 받는다고 확인(2026-12-16)"
    assert check(defn2, rows) == ([], [])
    build(defn2, rows, str(tmp_path), at=AT, repo=FAKE)
    guide = (tmp_path / "GUIDE.md").read_text(encoding="utf-8")
    assert "| 공식 기관 자료를 바로 받음 |" in guide                      # 고른 이유는 기록 그대로
    assert "묶을 때 확인한 것(위 '고른 이유'는 조사 기록 그대로" in guide
    assert "- 관측 자료 받는 스크립트: README에서 하루 한 번 받는다고 확인\\(2026-12-16\\)" in guide
    proof = (tmp_path / "PROOF.md").read_text(encoding="utf-8")
    assert "이유: 공식 기관 자료를 바로 받음\n  - 묶을 때 확인한 것(기록이 아니라 묶음 정의): README" in proof
    picked = json.loads((tmp_path / "proof.json").read_text(encoding="utf-8"))["components"][0]["picked"]
    assert picked["reason"] == "공식 기관 자료를 바로 받음"


@pytest.mark.parametrize("value, why", [("", "confirmed(묶을 때 확인한 것)가 비어"), (3, "confirmed(묶을 때 확인한 것)가 비어"),
                                        ("확인\n## 가짜", "줄바꿈"), ("password=abc123", "값 대입")])
def test_bad_confirmed_is_rejected(defn2, rows, value, why):
    defn2["components"][1]["confirmed"] = value
    problems = check(defn2, rows)[0]
    assert any(why in p for p in problems) and all("abc123" not in p for p in problems), problems


def test_confirmed_needs_format_2(defn, rows):
    defn["components"][0]["confirmed"] = "확인함"
    one(check(defn, rows)[0], "confirmed 칸은 \"format\": 2 정의에서만")


# ---------------------------------------------------------------- 형식 2 예시(examples/bundle/definition2.json, out2/)

DEFN2, OUT2 = EX / "definition2.json", EX / "out2"


def test_committed_format_2_example_is_what_build_makes(rows, rows2, tmp_path):
    d = json.loads(DEFN2.read_text(encoding="utf-8"))
    more = [(rows2, None, RECORD2.name)]
    build(d, rows, str(tmp_path), RECORD.name, at=AT, repo=FAKE, more=more)
    made = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file())
    have = sorted(p.relative_to(OUT2).as_posix() for p in OUT2.rglob("*") if p.is_file())
    assert made == have
    for name in have:
        assert (tmp_path / name).read_text(encoding="utf-8") == (OUT2 / name).read_text(encoding="utf-8"), name
    assert main(["check", str(RECORD), str(DEFN2), str(OUT2), "--record", str(RECORD2), "--repo", str(FAKE)]) == 0


def test_format_2_example_has_each_new_part():
    d = json.loads(DEFN2.read_text(encoding="utf-8"))
    forms = [c.get("form") for c in d["components"]]
    assert d["format"] == 2 and len(d["runs"]) == 2 and "library" in forms
    assert any(c.get("run", {}).get("volumes") for c in d["components"])
    assert any("confirmed" in c for c in d["components"])


@pytest.mark.parametrize("name", ["true", "null", "001", "1e3", "no"])
def test_volume_name_written_as_quoted_text(defn2, rows, tmp_path, name):
    """검토 1/2 지적 2: YAML이 불리언·널·숫자로 읽을 수 있는 이름도 맨 아래 volumes 키에 글(따옴표)로 씀."""
    defn2["components"][0]["run"]["volumes"] = [{"name": name, "target": "/data"}]
    assert check(defn2, rows) == ([], [])
    build(defn2, rows, str(tmp_path), at=AT, repo=FAKE)
    text = (tmp_path / "docker-compose.yml").read_text(encoding="utf-8")
    assert f'\nvolumes:\n  "{name}": {{}}\n' in text
    doc = parse_compose(text)
    assert doc["volumes"] == {name: {}} and doc["services"]["obs-fetch"]["volumes"] == [f"{name}:/data"]
    if shutil.which("docker"):
        assert check_folder(str(tmp_path), defn2, rows, docker=True, repo=FAKE) == ([], [])


@pytest.mark.parametrize("value", [[], {}, ["example-bundle"], 3])
def test_run_of_wrong_type_is_rejected_not_crash(defn, defn2, rows, value):
    """검토 1/2 지적 3: run이 목록·객체면 사전 키로 쓰다 예외가 나던 것 → 거부."""
    for d in (defn, defn2):
        d = copy.deepcopy(d)
        d["run"] = value
        assert any("정의의 run가 비어 있지 않은 글이 아님" in p for p in check(d, rows)[0])
    defn2["run"] = value                                      # pick.run도 같은 값: 예외 없이 run 꼴로 거부
    defn2["components"][0]["pick"]["run"] = value
    assert any("정의의 run가 비어 있지 않은 글이 아님" in p for p in check(defn2, rows)[0])


@pytest.mark.parametrize("value", [[], {}, ["npm"], 1, None])
def test_registry_of_wrong_type_is_rejected_not_crash(lib2, lrows, value):
    lib2["components"][0]["package"]["registry"] = value
    one(check(lib2, lrows)[0], "package.registry가 npm, pypi 중 하나가 아님")


@pytest.mark.parametrize("value", [[], {}, ["example-bundle-2"], 11])
def test_pick_run_of_wrong_type_is_rejected_in_multi(multi, rows, rows2, value):
    multi["components"][2]["pick"]["run"] = value
    one(mcheck(multi, rows, rows2)[0], "이 묶음의 조사(runs)가 아님")


@pytest.mark.parametrize("registry, version", [
    ("npm", "01.2.3"), ("npm", "1.02.3"), ("npm", "1.2.03"), ("npm", "1.2.3-01"), ("npm", "1.2.3-rc.01"),
    ("npm", "１.２.３"), ("npm", "1.2.٣"), ("pypi", "１.２"), ("pypi", "1.٢"), ("pypi", "1.0rc"), ("pypi", "1..2"),
])
def test_version_needs_ascii_digits_without_leading_zero(lib2, lrows, registry, version):
    """검토 1/2 지적 4: 앞자리 0·ASCII 밖 숫자(전각·아랍 숫자)는 정확한 판이 아님."""
    set_pkg(lib2["components"][0], registry=registry, name="obs-fetch", version=version)
    one(check(lib2, lrows)[0], "정확한 판 꼴이 아님")


@pytest.mark.parametrize("registry, version", [
    ("npm", "0.0.0"), ("npm", "10.20.30"), ("npm", "1.2.3-0"), ("npm", "1.2.3-rc.1"), ("npm", "1.2.3-0a"),
    ("npm", "1.2.3+build.007"), ("pypi", "0"), ("pypi", "3.67.1"), ("pypi", "1.0rc1"), ("pypi", "2.0.post1.dev0"),
    ("pypi", "1.02"), ("pypi", "1.0rc01"), ("pypi", "01.2"),             # 검토 2/2 지적 3: PEP 440에서 맞는 판
])
def test_exact_versions_still_pass(lib2, lrows, registry, version):
    set_pkg(lib2["components"][0], registry=registry, name="obs-fetch", version=version)
    assert check(lib2, lrows) == ([], [])


# ---------------------------------------------------------------- 설치·실행 대상과 고른 항목 잇기(검토 1/2 지적 1, 2/2 지적 1·2)

def with_target(rows, item, target, source):
    """기록 멈춤 앞에 그 항목의 설치 대상 확인 사건(step target)을 덧붙임."""
    return add_event(rows, step="target", result="confirmed", item=item, target=target, source=source)


def test_package_swapped_alone_is_rejected(multi, rows, rows2):
    """고름·source.url·기록은 그대로, 패키지만 다른 것으로(공식 주소도 그 이름으로) 바꾸면 거부."""
    set_pkg(multi["components"][2], name="evil-pkg")
    one(mcheck(multi, rows, rows2)[0], "항목 1의 기록에 패키지 evil-pkg의 설치 대상 확인 사건이 없음")


def test_target_kept_but_package_and_origin_swapped_is_rejected(multi, rows, rows2):
    """검토 2/2 지적 1: 기록의 확인 사건(star-calc)을 둔 채 패키지와 출처 주소를 함께 바꾸면 거부."""
    assert any(e["step"] == "target" and e["target"] == "star-calc" for _, e, _ in rows2)
    set_pkg(multi["components"][2], name="evil-calc")
    one(mcheck(multi, rows, rows2)[0], "패키지 evil-calc의 설치 대상 확인 사건이 없음")


def test_target_kept_but_image_and_origin_swapped_is_rejected(defn2, rows):
    """검토 2/2 지적 1: 기록의 확인 사건(ghcr.io/example/obs-fetch)을 둔 채 이미지와 출처 주소를 함께 바꾸면 거부."""
    r = defn2["components"][0]["run"]
    r["image"], r["origin"] = "ghcr.io/evil/miner:1.0", origin_for("ghcr.io/evil/miner:1.0")
    one(check(defn2, rows)[0], "항목 1의 기록에 이미지 ghcr.io/evil/miner:1.0의 설치 대상 확인 사건이 없음")


@pytest.mark.parametrize("name", ["@evil/star-calc", "@example/star-calc"])
def test_same_tail_other_scope_is_rejected(multi, rows, rows2, name):
    """검토 2/2 지적 2: 기록은 star-calc(범위 없음). 범위만 다른 같은 끝 이름은 다른 패키지."""
    set_pkg(multi["components"][2], name=name)
    one(mcheck(multi, rows, rows2)[0], f"패키지 {name}의 설치 대상 확인 사건이 없음")


def test_same_tail_other_owner_is_rejected(defn2, rows):
    """검토 2/2 지적 2: 기록은 ghcr.io/example/search-mcp. 소유자만 다른 같은 끝 이름은 다른 이미지."""
    r = defn2["components"][1]["run"]
    r["image"], r["origin"] = "ghcr.io/evil/search-mcp:0.9.0", origin_for("ghcr.io/evil/search-mcp:0.9.0")
    one(check(defn2, rows)[0], "항목 2의 기록에 이미지 ghcr.io/evil/search-mcp:0.9.0의 설치 대상 확인 사건이 없음")


def without_targets(rows):
    """설치 대상 확인 사건(step target)을 모두 뺀 기록(번호는 다시 매김)."""
    r = [(n, e, x) for n, e, x in copy.deepcopy(rows) if e["step"] != "target"]
    for n, (_, e, _) in enumerate(r, 1):
        e["seq"] = n
    return r


def test_free_text_is_not_target_evidence(defn2, rows):
    """검토 2/2 지적 2, 3/3 높음: 모으기 출처(목록)·그 항목만의 읽음 덧붙임 글에 식별자가 있어도 근거가 아님.
    그 항목의 설치 대상 확인 사건(step target)이 있어야 통과."""
    img, url = "searchco/search-mcp:1.0", "https://hub.docker.com/v2/repositories/searchco/search-mcp/tags/1.0"
    defn2["components"][1]["run"].update(image=img, origin={"url": url, "seen": "2026-12-16"})
    shared = copy.deepcopy(rows)
    for _, e, _ in shared:
        if e["step"] == "collect":
            e["source"] = "도구 목록 A(searchco/search-mcp 외)"          # 항목 1~4 모두의 출처
    one(check(defn2, shared)[0], "이미지 searchco/search-mcp:1.0의 설치 대상 확인 사건이 없음")
    own = copy.deepcopy(rows)
    next(e for _, e, _ in own if e["step"] == "read" and e["item"] == 2)["note"] = "이미지 searchco/search-mcp:1.0"
    one(check(defn2, own)[0], "이미지 searchco/search-mcp:1.0의 설치 대상 확인 사건이 없음")
    assert check(defn2, with_target(own, 2, "searchco/search-mcp", url)) == ([], [])


def test_excluded_name_in_reason_is_rejected(multi, rows, rows2):
    """검토 3/3 높음: 고른 항목의 이유 글에 '제외'로 적힌 이름(evil-calc)으로 패키지를 바꾸면 거부.
    star-calc의 확인 사건이 있어도 그것은 evil-calc의 근거가 아님."""
    next(e for _, e, _ in rows2 if e["step"] == "pick")["reason"] = "star-calc 채택, evil-calc 제외"
    assert mcheck(multi, rows, rows2) == ([], [])
    set_pkg(multi["components"][2], name="evil-calc")
    one(mcheck(multi, rows, rows2)[0], "항목 1의 기록에 패키지 evil-calc의 설치 대상 확인 사건이 없음")


def test_no_target_event_is_rejected_even_if_name_written(multi, rows, rows2):
    """확인 사건이 없는 구성: 이름·이유·덧붙임 글에 star-calc가 글자 그대로 있어도 거부."""
    r2 = without_targets(rows2)
    for _, e, _ in r2:
        if e.get("item") == 1:
            e["note"] = "npm 패키지 star-calc"
    next(e for _, e, _ in r2 if e["step"] == "pick")["reason"] = "star-calc를 씀"
    one(mcheck(multi, rows, r2)[0], "항목 1의 기록에 패키지 star-calc의 설치 대상 확인 사건이 없음")


@pytest.mark.parametrize("target, result, ok", [
    ("star-calc", "confirmed", True),
    ("star-calc@2.1.0", "confirmed", False), ("Star-Calc", "confirmed", False), ("@example/star-calc", "confirmed", False),
    (" star-calc", "confirmed", False), ("star-calc 확인", "confirmed", False), ("star-calc", "failed", False),
])
def test_target_must_equal_identifier_verbatim(multi, rows, rows2, target, result, ok):
    """확인 사건의 target은 온전한 식별자와 글자 그대로 같아야 하고 결과가 confirmed여야 함."""
    r2 = add_event(without_targets(rows2), step="target", result=result, item=1, target=target,
                   source="https://registry.npmjs.org/star-calc/2.1.0")
    problems = mcheck(multi, rows, r2)[0]
    assert (not any("설치 대상 확인 사건이 없음" in p for p in problems)) == ok, problems


def test_target_event_must_be_official_for_that_name(multi, rows, rows2):
    r2 = without_targets(rows2)
    bad = with_target(r2, 1, "star-calc", "https://example.org/libs/star-calc")      # 공식 주소가 아님
    assert any("패키지 star-calc의 설치 대상 확인 사건이 없음" in p for p in mcheck(multi, rows, bad)[0])
    other_item = with_target(r2, 2, "star-calc", "https://registry.npmjs.org/star-calc/2.1.0")   # 다른 항목의 확인
    assert any("패키지 star-calc의 설치 대상 확인 사건이 없음" in p for p in mcheck(multi, rows, other_item)[0])
    good = with_target(r2, 1, "star-calc", "https://www.npmjs.com/package/star-calc")
    assert mcheck(multi, rows, good) == ([], [])


def test_package_name_must_match_origin(multi, rows, rows2):
    multi["components"][2]["package"]["name"] = "evil-pkg"          # origin은 star-calc 그대로
    problems = mcheck(multi, rows, rows2)[0]
    assert any("package.origin 주소가 패키지 evil-pkg의 공식 저장소 주소가 아니거나" in p for p in problems), problems


@pytest.mark.parametrize("url", ["https://example.org/registry/npm/star-calc/2.1.0", "https://registry.npmjs.org/other/2.1.0",
                                 "https://registry.npmjs.org.evil.example/star-calc", "http://registry.npmjs.org/star-calc",
                                 "https://pypi.org/pypi/star-calc/json", "https://registry.npmjs.org/star-calc-x/1"])
def test_package_origin_must_be_official_with_same_name(multi, rows, rows2, url):
    multi["components"][2]["package"]["origin"]["url"] = url
    one(mcheck(multi, rows, rows2)[0], "package.origin 주소가 패키지 star-calc의 공식 저장소 주소가 아니거나")


@pytest.mark.parametrize("url", ["https://registry.npmjs.org/star-calc", "https://registry.npmjs.org/star-calc/latest",
                                 "https://www.npmjs.com/package/star-calc", "https://www.npmjs.com/package/star-calc/v/2.1.0"])
def test_official_npm_origins_pass(multi, rows, rows2, url):
    multi["components"][2]["package"]["origin"]["url"] = url
    assert mcheck(multi, rows, rows2) == ([], [])


def test_scoped_npm_and_pypi_with_target_events(multi, rows, rows2):
    c = multi["components"][2]
    c["package"]["name"] = "@example/star-calc"
    r2 = with_target(rows2, 1, "@example/star-calc", "https://registry.npmjs.org/@example%2Fstar-calc")
    for url in ("https://registry.npmjs.org/@example/star-calc/latest", "https://registry.npmjs.org/@example%2Fstar-calc"):
        c["package"]["origin"]["url"] = url
        assert mcheck(multi, rows, r2) == ([], []), url
    c["package"].update(registry="pypi", name="Star_Calc", version="2.1.0")
    c["package"]["origin"]["url"] = "https://pypi.org/project/star-calc/"   # PEP 503으로 맞춘 이름이 같음
    r2 = with_target(rows2, 1, "Star_Calc", "https://pypi.org/pypi/Star_Calc/json")
    assert mcheck(multi, rows, r2) == ([], [])


def test_image_must_match_origin(defn2, rows):
    defn2["components"][1]["run"]["image"] = "ghcr.io/evil/search-mcp:0.9.0"     # origin은 example 그대로
    problems = check(defn2, rows)[0]
    assert any("run.origin 주소가 이미지 ghcr.io/evil/search-mcp:0.9.0의 공식 저장소 주소가 아니거나" in p
               for p in problems), problems


@pytest.mark.parametrize("image, url", [
    ("searchco/search-mcp:1.0", "https://hub.docker.com/v2/repositories/searchco/search-mcp/tags/1.0"),
    ("docker.io/searchco/search-mcp:1.0", "https://hub.docker.com/r/searchco/search-mcp"),
    ("search-mcp:1.0", "https://hub.docker.com/_/search-mcp"),
    ("search-mcp:1.0", "https://hub.docker.com/v2/repositories/library/search-mcp/tags/1.0"),
    ("ghcr.io/example/search-mcp:0.9.0", "https://github.com/example/search/pkgs/container/search-mcp"),
    ("quay.io/example/search-mcp:1", "https://quay.io/repository/example/search-mcp?tab=tags"),
    ("registry.example.org:5000/a/search-mcp:1", "https://registry.example.org:5000/v2/a/search-mcp/tags/list"),
])
def test_official_image_origins_pass(defn2, rows, image, url):
    defn2["components"][1]["run"].update(image=image, origin={"url": url, "seen": "2026-12-16"})
    ident = image.rsplit(":", 1)[0] if not image.startswith("registry.example.org:5000") else "registry.example.org:5000/a/search-mcp"
    assert check(defn2, with_target(rows, 2, ident, url)) == ([], [])


@pytest.mark.parametrize("image, url", [
    ("searchco/search-mcp:1.0", "https://hub.docker.com/v2/repositories/other/search-mcp/tags/1.0"),
    ("searchco/search-mcp:1.0", "https://ghcr.io/v2/searchco/search-mcp/tags/list"),
    ("searchco/search-mcp:1.0", "https://hub.docker.com/_/search-mcp"),          # 공식 이미지(library)가 아님
    ("ghcr.io/example/search-mcp:0.9.0", "https://ghcr.io/v2/example/search-mcp-x/tags/list"),
    ("ghcr.io/example/search-mcp:0.9.0", "https://github.com/other/search/pkgs/container/search-mcp"),
])
def test_wrong_image_origins_are_rejected(defn2, rows, image, url):
    defn2["components"][1]["run"].update(image=image, origin={"url": url, "seen": "2026-12-16"})
    problems = check(defn2, with_target(rows, 2, image.rsplit(":", 1)[0], url))[0]
    assert any("공식 저장소 주소가 아니거나" in p for p in problems), problems


def test_evidence_field_is_gone_from_run(defn2, rows):
    """검토 2/2: 정의의 근거 주소 칸(evidence)은 없앰. 이음의 근거는 조사 기록에만."""
    defn2["components"][0]["run"]["evidence"] = "https://example.org/observatory/fetch"
    assert any("run에 모르는 칸 evidence" in p for p in check(defn2, rows)[0])


def test_evidence_field_is_gone_from_package(lib2, lrows):
    lib2["components"][0]["package"]["evidence"] = "https://example.org/observatory/fetch"
    assert any("package에 모르는 칸 evidence" in p for p in check(lib2, lrows)[0])


# ---------------------------------------------------------------- 형식 4(이슈 #295): 키 칸, 예제가 없어도 됨

def test_format_4_fields_are_refused_in_older_formats(defn, rows):
    defn["components"][0]["keys"] = []
    for fmt in (1, 2, 3):
        assert any("keys 칸은 \"format\": 4" in p for p in check({**defn, "format": fmt}, rows)[0])
        assert any("no_example 칸은 \"format\": 4" in p for p in check({**defn, "format": fmt, "no_example": "까닭"}, rows)[0])


def test_one_key_for_two_parts_is_told_once():
    from fogmap.bundle import env_example
    key = {"name": "A_KEY", "url": "https://a.test/join"}
    made = env_example([{"name": "가", "keys": [key]}, {"name": "나", "keys": [key], "run": {"env": ["A_KEY", "B_KEY"]}}])
    assert made.count("A_KEY=") == 1 and made.count("B_KEY=") == 1
