"""scripts/secret_scan.sh 계약 시험. 값은 모두 지어낸 것이고, 이 파일이 검사에 걸리지 않게 이어 붙여 만든다.

DB는 임시 SQLite다. 가짜 pymysql 모듈이 접속 자리를 대신한다(팀 DB에 접속하지 않음).
"""
import io
import json
import os
import pathlib
import re
import sqlite3
import subprocess
import tarfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "secret_scan.sh"

NAMED = "지어낸값+/ab" + "c9Zq"          # 이름으로 넘기는 환경 변수의 값
SHAPES = {
    "sk": "sk" + "-" + "proj-Ab3dEf6hIj9kLmNoPqRs",
    "akia": "AK" + "IA" + "ABCDEFGH12345678",
    "pem": "-----BEGIN " + "RSA PRIVATE KEY-----\n" + "MIIEabcdEFGH0123" * 4,
    "password": "pass" + "word=" + "hunter2xyz",
}
ALL = {**SHAPES, "named": NAMED}


def scan(*args, cwd=None, env=None):
    full = {k: v for k, v in os.environ.items() if not k.startswith("FOGMAP_")}
    full.update({"MY_TOKEN": NAMED, **(env or {})})
    done = subprocess.run(["bash", str(SCRIPT), *map(str, args)], cwd=cwd, env=full, capture_output=True,
                          text=True, timeout=120)
    done.all = done.stdout + done.stderr
    # 어떤 경우에도 값을 찍지 않는다
    for value in [*ALL.values(), SHAPES["pem"].split("\n")[1], "hunter2xyz"]:
        assert value not in done.all
    return done


# ── 받은 파일·폴더 ──

@pytest.mark.parametrize("kind", ALL)
def test_파일에서_찾고_줄_번호만_알린다(tmp_path, kind):
    log = tmp_path / "pod.log"
    log.write_text(f"첫 줄\n둘째 줄\n앞 {ALL[kind]} 뒤\n")
    done = scan("--env", "MY_TOKEN", "files", log)
    assert done.returncode == 1, done.all
    assert f"{log}:3 " in done.stdout


def test_폴더_안까지_본다(tmp_path):
    (tmp_path / "a" / "b").mkdir(parents=True)
    (tmp_path / "a" / "b" / "응답.json").write_text(json.dumps({"x": SHAPES["sk"]}))
    done = scan("files", tmp_path)
    assert done.returncode == 1
    assert "a/b/응답.json:1" in done.stdout


def test_JSON과_주소에서_모양이_바뀐_값도_찾는다(tmp_path):
    value = 'q"t\\한+/=9'
    (tmp_path / "r.json").write_text(json.dumps({"x": value}))
    (tmp_path / "u.log").write_text("mysql://u:q%22t%5C%ED%95%9C%2B%2F%3D9@db\n")
    done = scan("--env", "ODD", "files", tmp_path, env={"ODD": value})
    assert done.returncode == 1
    assert "r.json:1" in done.stdout and "u.log:1" in done.stdout


def test_파일_이름에_든_값은_찾되_가린다(tmp_path):
    (tmp_path / f"{SHAPES['akia']}.txt").write_text("빈 말")
    done = scan("files", tmp_path)
    assert done.returncode == 1
    assert "[가림]" in done.stdout


def test_비밀이_아닌_것은_세지_않는다(tmp_path):
    (tmp_path / "a.txt").write_text("\n".join([
        "task-management-dashboard-2026 sk-estimator-doc-link-icon",
        "-----BEGIN CERTIFICATE-----\n" + "MIIEabcdEFGH0123" * 4,
        "`-----BEGIN` · `password=` 꼴", "password=$DB_PASSWORD", "password=${X}", "password=<비밀번호>", "password=%s",
        'password=os.environ["X"]']))
    (tmp_path / "b.py").write_text("connect(password=db_password)\n"
                                   'HEAD = b"-----BEGIN OPENSSH ' + 'PRIVATE KEY-----"\n')
    done = scan("files", tmp_path)
    assert done.returncode == 0, done.all


def test_코드에_박힌_비밀번호는_찾는다(tmp_path):
    (tmp_path / "b.py").write_text("x = 1\nconnect(pass" + "word='hunter2xyz')\n")
    done = scan("files", tmp_path)
    assert done.returncode == 1 and "b.py:2" in done.stdout


def test_라이브러리_폴더에서는_password_꼴만_뺀다(tmp_path):
    folder = tmp_path / "site-packages" / "x"
    folder.mkdir(parents=True)
    (folder / "README").write_text(f"{SHAPES['password']}\n\n{SHAPES['password']}\n")
    done = scan("--env", "MY_TOKEN", "files", tmp_path)
    assert done.returncode == 0
    # 건너뛴 것을 파일 이름과 건수로 보인다
    assert "site-packages/x/README" in done.stderr and "2건" in done.stderr
    for kind in ("sk", "akia", "pem", "named"):
        (folder / "README").write_text(ALL[kind])
        assert scan("--env", "MY_TOKEN", "files", tmp_path).returncode == 1, kind


def test_폴더_안을_가리키는_링크는_한_번만_본다(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "x.log").write_text("깨끗함")
    (tmp_path / "링크").symlink_to("a", target_is_directory=True)
    (tmp_path / "a" / "맴돎").symlink_to(tmp_path, target_is_directory=True)
    done = scan("files", tmp_path)
    assert done.returncode == 0, done.all
    (tmp_path / "a" / "x.log").write_text(SHAPES["sk"])
    done = scan("files", tmp_path)
    assert done.returncode == 1 and done.stdout.count("찾음:") == 1


@pytest.mark.parametrize("target", ["밖/폴더", "밖/폴더/x.log", "없는곳"])
def test_밖을_가리키거나_끊긴_링크가_섞이면_2(tmp_path, target):
    (tmp_path / "밖" / "폴더").mkdir(parents=True)
    (tmp_path / "밖" / "폴더" / "x.log").write_text(SHAPES["sk"])
    inside = tmp_path / "안"
    inside.mkdir()
    (inside / "ok.log").write_text("깨끗함")
    (inside / "링크").symlink_to(tmp_path / target)
    done = scan("files", inside)
    assert done.returncode == 2 and "안/링크" in done.stderr


def test_깨끗한_빈_로그는_0(tmp_path):
    (tmp_path / "pod.log").write_text("")
    assert scan("--env", "MY_TOKEN", "files", tmp_path / "pod.log").returncode == 0


@pytest.mark.parametrize("args", [
    [], ["모르는곳"], ["files"], ["files", "{tmp}/없음.log"], ["files", "{tmp}"],
    ["--env", "NO_SUCH_NAME", "files", "{tmp}"], ["--env", "NOT=NAME", "files", "{tmp}"], ["db"],
])
def test_볼_수_없으면_2(tmp_path, args):
    assert scan(*[a.replace("{tmp}", str(tmp_path)) for a in args]).returncode == 2


def test_못_본_것이_있어도_찾았으면_1(tmp_path):
    (tmp_path / "a.log").write_text(SHAPES["akia"])
    done = scan("files", tmp_path / "없음.log", tmp_path / "a.log")
    assert done.returncode == 1 and "볼 수 없음" in done.stderr


def test_검사_도구와_이_시험은_스스로_걸리지_않는다():
    done = scan("files", SCRIPT, pathlib.Path(__file__))
    assert done.returncode == 0, done.all


# ── 저장소 ──

@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "sub").mkdir()
    (tmp_path / "ok.txt").write_text("깨끗함\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    return tmp_path


def test_저장소는_git이_아는_파일만_본다(repo):
    (repo / "안_넣음.txt").write_text(SHAPES["sk"])
    assert scan("repo", cwd=repo).returncode == 0
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    done = scan("repo", cwd=repo / "sub")  # 아래 폴더에서 불러도 저장소 전체
    assert done.returncode == 1 and "안_넣음.txt:1" in done.stdout


def test_저장소가_아니면_2(tmp_path):
    assert scan("repo", cwd=tmp_path, env={"GIT_CEILING_DIRECTORIES": str(tmp_path.parent)}).returncode == 2


# ── 이미지 (가짜 docker) ──

FAKE_DOCKER = """#!/usr/bin/env bash
echo "$1" >> "$FAKE/calls"
case "$1" in
  image) [ -f "$FAKE/image.tar" ] || exit 1; cat "$FAKE/config" ;;
  history) cat "$FAKE/history" ;;
  create) echo box123 ;;
  export) cat "$FAKE/image.tar"; exit "$(cat "$FAKE/export_code")" ;;
  rm) ;;
esac
"""


@pytest.fixture
def docker(tmp_path):
    fake = tmp_path / "fake"
    fake.mkdir()
    (fake / "docker").write_text(FAKE_DOCKER)
    (fake / "docker").chmod(0o755)
    for name, text in {"config": "[]", "history": "", "export_code": "0", "calls": ""}.items():
        (fake / name).write_text(text)

    def build(files):
        with tarfile.open(fake / "image.tar", "w") as tar:
            for name, text in files.items():
                info = tarfile.TarInfo(name)
                info.size = len(text.encode())
                tar.addfile(info, io.BytesIO(text.encode()))
    env = {"FAKE": str(fake), "PATH": f"{fake}{os.pathsep}{os.environ['PATH']}"}
    return fake, build, lambda: scan("--env", "MY_TOKEN", "image", "web:1", env=env)


@pytest.mark.parametrize("kind", ALL)
def test_이미지_파일에서_찾고_컨테이너를_지운다(docker, kind):
    fake, build, run = docker
    build({"app/ok.txt": "깨끗함", "app/conf.txt": f"\n{ALL[kind]}\n"})
    done = run()
    assert done.returncode == 1 and "app/conf.txt:2" in done.stdout
    assert (fake / "calls").read_text().split() == ["image", "history", "create", "export", "rm"]


@pytest.mark.parametrize("place", ["config", "history"])
def test_이미지_설정과_지은_기록에서도_찾는다(docker, place):
    fake, build, run = docker
    build({"app/ok.txt": "깨끗함"})
    assert run().returncode == 0
    (fake / place).write_text(f"ENV TOKEN={NAMED}")
    assert run().returncode == 1


def test_없는_이미지는_받아_오지_않고_2(docker):
    fake, _, run = docker
    assert run().returncode == 2
    assert (fake / "calls").read_text().split() == ["image"]


@pytest.mark.parametrize("how", ["코드", "잘림", "빈_이미지"])
def test_이미지를_다_못_읽으면_2(docker, how):
    fake, build, run = docker
    build({} if how == "빈_이미지" else {"app/ok.txt": "깨끗함" * 5000})
    if how == "코드":
        (fake / "export_code").write_text("1")
    if how == "잘림":
        data = (fake / "image.tar").read_bytes()
        (fake / "image.tar").write_bytes(data[:3000])
    assert run().returncode == 2
    assert (fake / "calls").read_text().split()[-1] == "rm"


# ── DB (임시 SQLite) ──

FAKE_PYMYSQL = """
import os, sqlite3
def connect(**kw):
    if kw["password"] != "pw-for-test":
        raise RuntimeError("접속 거부 " + kw["password"])
    return sqlite3.connect(os.environ["FAKE_SQLITE"])
"""
COLUMNS = ["research_event.query_text", "research_event.title_line", "research_event.reason", "case_input.value",
           "clarify_question.question", "clarify_question.suggested_answer", "clarify_question.user_answer",
           "human_intervention.reason", "ops_notification.message"]


def base_table(name):
    """기준 DDL의 표. 다른 표를 가리키는 제약은 뺀다."""
    ddl = (ROOT / "db" / "fogmap_ddl.sql").read_text(encoding="utf-8")
    cols = re.search(rf"CREATE TABLE IF NOT EXISTS {name} \((.*?)\n\s*CONSTRAINT", ddl, re.S).group(1)
    return f"CREATE TABLE {name} ({cols.rstrip().rstrip(',').replace('NOT NULL', '')})"


@pytest.fixture
def db(tmp_path):
    (tmp_path / "pymysql.py").write_text(FAKE_PYMYSQL)
    path = tmp_path / "t.sqlite"
    conn = sqlite3.connect(path)
    for name in ("research_event", "human_intervention"):
        conn.execute(base_table(name))
    # 아래 셋은 data-model.md의 X05·X06·X28
    conn.execute("CREATE TABLE case_input (case_id INTEGER, field VARCHAR(20), value VARCHAR(1000), source VARCHAR(20))")
    conn.execute("CREATE TABLE clarify_question (question_id INTEGER, question TEXT, suggested_answer TEXT, user_answer TEXT)")
    conn.execute("CREATE TABLE ops_notification (note_id INTEGER, kind VARCHAR(20), message TEXT)")
    conn.commit()
    env = {"PYTHONPATH": str(tmp_path), "FAKE_SQLITE": str(path), "FOGMAP_DB_HOST": "db.invalid",
           "FOGMAP_DB_USER": "u", "FOGMAP_DB_PASSWORD": "pw-for-test", "FOGMAP_DB_NAME": "n"}
    yield conn, env
    conn.close()


KEYS = {"research_event": "event_id", "case_input": "case_id", "clarify_question": "question_id",
        "human_intervention": "hi_id", "ops_notification": "note_id"}


@pytest.mark.parametrize("column", COLUMNS)
def test_DB의_자유_글_칸마다_찾는다(db, column):
    conn, env = db
    table, col = column.split(".")
    conn.execute(f"INSERT INTO {table} ({KEYS[table]}, {col}) VALUES (41, '깨끗함'), (42, ?)", (f"앞\n{NAMED}",))
    conn.commit()
    done = scan("--env", "MY_TOKEN", "db", env=env)
    assert done.returncode == 1, done.all
    assert f"{column} {KEYS[table]}=42" in done.stdout
    assert "=41" not in done.stdout


def test_깨끗한_DB는_0(db):
    assert scan("--env", "MY_TOKEN", "db", env=db[1]).returncode == 0


def test_표가_없으면_2(db):
    conn, env = db
    conn.execute("DROP TABLE ops_notification")
    conn.commit()
    done = scan("db", env=env)
    assert done.returncode == 2 and "ops_notification" in done.stderr


def test_접속이_안_되면_2이고_접속값을_찍지_않는다(db):
    done = scan("db", env={**db[1], "FOGMAP_DB_PASSWORD": "wrong-pw-1"})
    assert done.returncode == 2
    assert "wrong-pw-1" not in done.all and "db.invalid" not in done.all
