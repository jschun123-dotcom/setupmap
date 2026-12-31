"""fetch.py 가 저장소를 받는 길 (이슈 #399, PR #401 검토 3 뒤). git 없이 묶음 파일에서 받는다.

지키는 약속: 확인한 목록에 있는 파일만, 적힌 내용 그대로, 받는 자리에만 쓴다. 아무것도 실행하지 않고, 이번 실행이 만든 임시 폴더만 지운다.
"""
import gzip
import hashlib
import io
import json
import subprocess
import sys
import tarfile
import urllib.error
from pathlib import Path

import pytest

from fogmap_web.modules.m10_setups import fetch_items as fetch

COMMIT = "c" * 40


def sha(kind, body):
    return hashlib.sha1(f"{kind} {len(body)}\0".encode() + body).hexdigest()


def tree_of(files):
    """git 이 셈하는 것과 같은 파일 목록. files: 경로 → 내용(글자면 링크, None 이면 하위 모듈). (해시, 목록)"""
    listed = []

    def folder(at):
        rows, names = [], {p[len(at):].split("/")[0] for p in files if p.startswith(at)}
        for name in names:
            path = at + name
            if path in files:
                body = files[path]
                kind, mode, body = ("commit", "160000", b"") if body is None else ("blob", "120000", body.encode()) if isinstance(body, str) else ("blob", "100644", body)
                one = "d" * 40 if kind == "commit" else sha("blob", body)
                listed.append({"path": path, "mode": mode, "type": kind, "sha": one, **({"size": len(body)} if kind == "blob" else {})})
            else:
                kind, mode, one = "tree", "040000", folder(path + "/")
                listed.append({"path": path, "mode": mode, "type": kind, "sha": one})
            rows.append((name + "/" * (kind == "tree"), f"{mode.lstrip('0')} {name}\0".encode() + bytes.fromhex(one)))
        body = b"".join(r for _, r in sorted(rows, key=lambda r: r[0].encode()))
        return sha("tree", body)

    return folder(""), listed


def tar_of(files, *more):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for path, body in files.items():
            member = tarfile.TarInfo("tool-ccc/" + path)
            if isinstance(body, str):
                member.type, member.linkname = tarfile.SYMTYPE, body
            elif body is None:
                member.type = tarfile.DIRTYPE
            else:
                member.size = len(body)
            tar.addfile(member, io.BytesIO(body) if isinstance(body, bytes) else None)
        for member, body in more:
            member.size = len(body)
            tar.addfile(member, io.BytesIO(body))
    return out.getvalue()


class Web(dict):
    """주소 → 내용. 없는 주소는 404, 수면 그 상태 코드."""

    def __init__(self):
        self.asked = []

    def add(self, files, name="o/tool", inside=None, more=(), **change):
        """저장소 하나. inside: 묶음에 든 것(목록과 다를 때)"""
        root, listed = tree_of(files)
        self[f"https://api.github.com/repos/{name}/git/trees/{root}?recursive=1"] = json.dumps({"sha": root, "tree": listed, "truncated": False, **change}).encode()
        self[f"https://codeload.github.com/{name}/tar.gz/{COMMIT}"] = tar_of(files if inside is None else inside, *more)
        return {"ok": True, "name": name, "folder": "github-" + name.replace("/", "-"), "source": f"https://github.com/{name}", "license": "MIT", "repo": name, "commit": COMMIT, "tree": root}

    def open(self, url, stay):
        self.asked.append(url)
        got = self.get(url, 404)
        if isinstance(got, int):
            raise urllib.error.HTTPError(url, got, "", {}, None)
        return io.BytesIO(got)


@pytest.fixture
def web(monkeypatch):
    made = Web()
    monkeypatch.setattr(fetch, "open_url", made.open)
    return made


def run(tmp_path, *items, limit_mb=1):
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    (tmp_path / "fetch.json").write_text(json.dumps({"limit_mb": limit_mb, "items": items}), encoding="utf-8")
    rows = fetch.run(tmp_path / "fetch.json", work / "downloads")
    assert not list(work.glob(".fogmap-fetch-*"))  # 임시 폴더는 언제나 남지 않는다
    return rows


def held(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def nothing_left(tmp_path):
    return sorted(p.name for p in (tmp_path / "work/downloads").iterdir()) == ["received.json", "received.md"]


FILES = {"a.txt": b"one\n", "src/deep/b.py": b"print(1)\n", "src-x": b"", "link": "src/deep/b.py", "sub": None}
WANT = {"a.txt": b"one\n", "src/deep/b.py": b"print(1)\n", "src-x": b"", "link": b"src/deep/b.py"}


def test_a_repository_is_what_the_commit_lists(web, tmp_path):
    here, tool = tmp_path / "work/downloads/github-o-tool", web.add(FILES)
    assert run(tmp_path, tool)[0]["state"] == fetch.GOT
    assert held(here) == WANT and not any(p.is_symlink() for p in here.rglob("*")) and not (here / "sub").exists()
    (here / "mine.txt").write_text("새 파일", encoding="utf-8")
    assert run(tmp_path, tool)[0]["state"] == fetch.HAVE and len([u for u in web.asked if "codeload" in u]) == 1
    (here / "a.txt").write_bytes(b"mine")
    [row] = run(tmp_path, tool)
    assert row["state"] == fetch.FAILED and "a.txt" in row["told"] and held(here) == WANT | {"a.txt": b"mine", "mine.txt": "새 파일".encode()}  # 덮지도 지우지도 않는다


def test_our_tree_hash_is_the_one_git_makes():
    """git hash-object 와 write-tree 가 낸 값을 옮겨 적음. 폴더 이름은 뒤에 / 를 붙여 차례를 정한다."""
    assert sha("blob", b"") == "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391" and tree_of({})[0] == "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


def test_when_the_list_cannot_be_asked_again_it_is_not_called_the_same(web, tmp_path):
    tool = web.add(FILES)
    run(tmp_path, tool)
    for url in [u for u in web if "api.github.com" in u]:
        web[url] = 403
    [row] = run(tmp_path, tool)
    assert row["state"] == fetch.UNSURE and "횟수" in row["told"] and held(tmp_path / "work/downloads/github-o-tool") == WANT


@pytest.mark.parametrize("first, second", [("o/tool.part", "o/tool"), ("o/tool", "o/tool.part")])
def test_one_repository_never_removes_another(web, tmp_path, first, second):
    """o/tool.part 를 받은 뒤 o/tool 을 받으면 앞의 것이 통째로 지워지던 일(PR #401 검토 3)."""
    one, two = web.add({"one": b"1"}, first), web.add({"two": b"2"}, second)
    downloads = tmp_path / "work/downloads"
    run(tmp_path, one)
    (downloads / one["folder"] / "mine.txt").write_text("내가 쓴 글", encoding="utf-8")
    (tmp_path / "work/.fogmap-fetch-mine").mkdir()  # 이름이 비슷해도 이번 실행이 만든 것이 아니다
    (tmp_path / "work/.fogmap-fetch-mine/x").write_text("x")
    (tmp_path / "fetch.json").write_text(json.dumps({"limit_mb": 1, "items": [one, two, two | {"folder": "github-o-third", "commit": "e" * 40}]}), encoding="utf-8")
    assert [r["state"] for r in fetch.run(tmp_path / "fetch.json", downloads)] == [fetch.HAVE, fetch.GOT, fetch.FAILED]
    assert held(downloads / one["folder"]) == {"one": b"1", "mine.txt": "내가 쓴 글".encode()} and held(downloads / two["folder"]) == {"two": b"2"}
    assert [p.name for p in (tmp_path / "work").glob(".fogmap-fetch-*")] == [".fogmap-fetch-mine"] and (tmp_path / "work/.fogmap-fetch-mine/x").exists()


@pytest.mark.parametrize("names", [("A.txt", "a.txt"), ("Dir/x", "dir/y"), ("a", "A/b"), ("caf\u00e9", "cafe\u0301")])
def test_names_that_would_cover_each_other_are_refused(web, tmp_path, names):
    [row] = run(tmp_path, web.add({names[0]: b"1", names[1]: b"2"}))
    assert row["state"] == fetch.FAILED and "서로 덮을 수 있는" in row["told"] and nothing_left(tmp_path) and len(web.asked) == 1  # 묶음은 받지도 않는다


@pytest.mark.parametrize("name", ["..\\x", "C:x", "aux.txt", "x.", "a\\..\\..\\x", ".GIT/config", "x\ny"])
def test_unsafe_names_in_the_list_are_refused(web, tmp_path, name):
    [row] = run(tmp_path, web.add({name: b"1"}))
    assert row["state"] == fetch.FAILED and "안전하지 않음" in row["told"] and nothing_left(tmp_path)


def _member(name, kind=tarfile.REGTYPE, link=""):
    made = tarfile.TarInfo(name)
    made.type, made.linkname = kind, link
    return made


BAD = [(_member("tool-ccc/../../evil"), b"x"), (_member("../evil"), b"x"), (_member("/evil"), b"x"), (_member("tool-ccc//evil"), b"x"), (_member("evil"), b"x"),
       (_member("tool-ccc/out", tarfile.SYMTYPE, "../../../.."), b""), (_member("tool-ccc/out/evil"), b"x"), (_member("tool-ccc/hard", tarfile.LNKTYPE, "/etc/passwd"), b""),
       (_member("tool-ccc/dev", tarfile.CHRTYPE), b""), (_member("tool-ccc/pipe", tarfile.FIFOTYPE), b""), (_member("tool-ccc/unlisted.txt"), b"x"),
       (_member("tool-ccc/a.txt"), b"two\n"), (_member("tool-ccc/src/deep", tarfile.SYMTYPE, "/"), b"")]


def test_what_is_not_in_the_list_is_never_written(web, tmp_path):
    """묶음에 바깥 경로, 링크, 장치, 목록에 없는 파일, 이름이 같은 다른 내용이 들어 있어도 목록에 있는 것만 남는다."""
    before = {p for p in tmp_path.rglob("*")}
    assert run(tmp_path, web.add(FILES, more=BAD))[0]["state"] == fetch.GOT
    here = tmp_path / "work/downloads/github-o-tool"
    assert held(here) == WANT
    assert {p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p not in before and here not in (p, *p.parents)} == {
        "fetch.json", "work", "work/downloads", "work/downloads/received.json", "work/downloads/received.md"}


def test_files_the_archive_leaves_out_or_changes_are_taken_one_by_one(web, tmp_path):
    """저장소의 export-ignore 는 묶음에서 파일을 빼고 export-subst 는 내용을 바꾼다."""
    tool = web.add(FILES, inside={"src/deep/b.py": b"print(2)\n", "src-x": b"", "link": "src/deep/b.py"})
    web[f"https://raw.githubusercontent.com/o/tool/{COMMIT}/a.txt"] = b"one\n"
    [row] = run(tmp_path, tool)
    assert row["state"] == fetch.FAILED and "404" in row["told"] and nothing_left(tmp_path)
    web[f"https://raw.githubusercontent.com/o/tool/{COMMIT}/src/deep/b.py"] = b"print(3)\n"
    assert "해시가 적힌 것과 다름" in run(tmp_path, tool)[0]["told"] and nothing_left(tmp_path)
    web[f"https://raw.githubusercontent.com/o/tool/{COMMIT}/src/deep/b.py"] = b"print(1)\n"
    assert run(tmp_path, tool)[0]["state"] == fetch.GOT and held(tmp_path / "work/downloads/github-o-tool") == WANT
    many = web.add({f"{n}.txt": b"x" for n in range(fetch.MOST_SINGLE + 1)}, "o/many", inside={})
    assert f"{fetch.MOST_SINGLE + 1}개" in run(tmp_path, many)[0]["told"]


@pytest.mark.parametrize("change, said", [
    (lambda e: e["tree"][0].update(sha="0" * 40), "커밋과 다름"), (lambda e: e["tree"].pop(), "커밋과 다름"), (lambda e: e["tree"][0].update(path="other"), "커밋과 다름"),
    (lambda e: e["tree"].append({"path": "no/where", "mode": "100644", "type": "blob", "sha": "0" * 40, "size": 1}), "커밋과 다름"),
    (lambda e: e.update(truncated=True), "너무 많아"), (lambda e: e["tree"][0].update(sha="../x"), "모양이 다름")])
def test_a_list_that_is_not_the_commit_is_refused(web, tmp_path, change, said):
    tool = web.add(FILES)
    [url] = [u for u in web if "api.github.com" in u]
    data = json.loads(web[url])
    change(data)
    web[url] = json.dumps(data).encode()
    [row] = run(tmp_path, tool)
    assert row["state"] == fetch.FAILED and said in row["told"] and nothing_left(tmp_path)


def test_the_limit_is_seen_before_and_while_receiving(web, tmp_path):
    big = web.add({"big": b"0" * 1_000_001})
    assert "상한 1MB" in run(tmp_path, big)[0]["told"] and len(web.asked) == 1  # 목록만 보고 멈춤
    assert run(tmp_path, big, limit_mb=2)[0]["state"] == fetch.GOT
    bomb = web.add({"a": b"1"}, "o/bomb", more=[(_member("tool-ccc/unlisted"), b"0" * 3_000_000)])  # 작게 눌러 둔 것
    assert "상한을 넘음" in run(tmp_path, bomb)[0]["told"]
    received = fetch.Limited(io.BytesIO(b"x" * 11), 10)  # 받은 바이트 자체도 센다
    assert received.read(10) == b"x" * 10
    with pytest.raises(fetch.Stop, match="상한을 넘음"):
        received.read(1)


@pytest.mark.parametrize("body", [b"", b"<html>", gzip.compress(b"not a tar" * 200), "cut"])
def test_a_broken_archive_leaves_nothing(web, tmp_path, body):
    tool = web.add({"a": bytes(range(256)) * 500})
    [url] = [u for u in web if "codeload" in u]
    web[url] = web[url][:300] if body == "cut" else body
    [row] = run(tmp_path, tool)
    assert row["state"] == fetch.FAILED and nothing_left(tmp_path)


@pytest.mark.parametrize("more", [{"commit": "main"}, {"tree": "--x"}, {"repo": "o/tool/../x"}, {"repo": "o/.."}, {"repo": "evil.org/x?"}, {"repo": "o/t ool"}, {"repo": "o"}])
def test_a_wrong_name_or_commit_is_not_asked(web, tmp_path, more):
    assert run(tmp_path, web.add(FILES) | more)[0]["state"] == fetch.FAILED and web.asked == [] and nothing_left(tmp_path)


WATCH = '''
import io, json, os, sys, urllib.error
sys.path.insert(0, sys.argv[1])
import fetch_items as fetch
web = {k: bytes.fromhex(v) for k, v in json.load(open(sys.argv[3], encoding="utf-8")).items()}
def open_url(url, stay):
    if url not in web:
        raise urllib.error.HTTPError(url, 404, "", {}, None)
    return io.BytesIO(web[url])
fetch.open_url = open_url
root, seen, on = os.path.realpath(sys.argv[2]), [], True
RUN = ("subprocess.", "os.system", "os.exec", "os.spawn", "os.posix_spawn", "os.fork", "os.startfile", "ctypes.", "pty.")
CHANGE = {"os.remove": 1, "os.rmdir": 1, "os.mkdir": 1, "os.rename": 2, "os.link": 2, "os.symlink": 2, "os.chmod": 1, "os.truncate": 1}
def watch(event, args):
    if not on:
        return
    if event.startswith(RUN):
        seen.append(["run", event])
    elif event == "open" and isinstance(args[0], (str, bytes)) and (args[2] or 0) & (os.O_WRONLY | os.O_RDWR | os.O_CREAT):
        seen.append(["write", os.fsdecode(args[0])])
    elif event in CHANGE:
        seen.extend([event, os.fsdecode(a)] for a in args[:CHANGE[event]] if isinstance(a, (str, bytes)))
sys.addaudithook(watch)
rows = fetch.run(fetch.Path(root, "fetch.json"), fetch.Path(root, "work", "downloads"))
on = False
print(json.dumps({"states": [r["state"] for r in rows], "seen": seen}))
'''


def test_receiving_runs_nothing_and_touches_nothing_outside(web, tmp_path):
    """저장소에 훅, filter, 하위 모듈, 바깥 경로가 있어도: 프로그램 실행 0, 쓰고 지우는 것은 받는 자리와 이번 실행이 만든 임시 폴더뿐."""
    hook = b"#!/bin/sh\ntouch /tmp/ran\n"
    bad = web.add({"no-hooks/post-checkout": hook, "hooks/post-checkout": hook, ".gitattributes": b"* filter=evil\n", ".gitmodules": b'[submodule "sub"]\n\tpath = sub\n\turl = ext::sh -c x\n',
                   "sub": None, "setup.py": b"raise SystemExit(1)\n", "conftest.py": b"raise SystemExit(1)\n"}, more=BAD)
    part, clash = web.add({"x": b"1"}, "o/tool.part"), web.add({"A": b"1", "a": b"2"}, "o/clash")
    (tmp_path / "work/downloads/github-o-old").mkdir(parents=True)
    (tmp_path / "fetch.json").write_text(json.dumps({"limit_mb": 1, "items": [part, bad, clash, part, web.add({"y": b"1"}, "o/old")]}), encoding="utf-8")
    (tmp_path / "web.json").write_text(json.dumps({k: v.hex() for k, v in web.items()}), encoding="utf-8")
    done = subprocess.run([sys.executable, "-I", "-X", "utf8", "-c", WATCH, str(Path(fetch.__file__).parent), str(tmp_path), str(tmp_path / "web.json")], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    got = json.loads(done.stdout.splitlines()[-1])
    assert got["states"] == [fetch.GOT, fetch.GOT, fetch.FAILED, fetch.HAVE, fetch.FAILED]
    assert not [e for e in got["seen"] if e[0] == "run"] and len(got["seen"]) > 20
    work = (tmp_path / "work").resolve()
    made = {Path(at.removeprefix("\\\\?\\")) for event, at in got["seen"] if event == "os.mkdir" and ".fogmap-fetch-" in Path(at).name}
    assert len(made) == 2  # 받기 시작한 두 저장소. 이름이 부딪치는 것과 이미 있는 것은 만들지도 않는다
    for event, at in got["seen"]:
        at = Path(at.removeprefix("\\\\?\\"))
        inside_temp = any(m == at or m in at.parents for m in made)
        assert inside_temp or work / "downloads" in (at, *at.parents) and event in ("write", "os.mkdir", "os.rename"), (event, at)
        assert event not in ("os.remove", "os.rmdir", "os.truncate") or inside_temp, (event, at)  # 지우는 것은 임시 폴더 안에서만
