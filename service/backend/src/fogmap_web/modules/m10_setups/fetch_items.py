"""안개지도 셋업에서 '명령 한 번으로 받음'이라고 적힌 저장소, 자료, 논문을 이 컴퓨터로 받는다.

    python fetch.py

- 받을 것은 옆의 fetch.json 에 있고, 받은 것은 work/downloads/ 에 들어간다. 받은 것과 못 받은 것(까닭)은 그 안의 received.md 에 남는다.
- 다시 실행하면 이미 받은 것은 건너뛰고 못 받은 것만 다시 받는다. 하나가 실패해도 나머지는 이어 간다.
- 저장소는 커밋의 파일 목록, 자료는 해시가 적힌 것과 같은지 본다. 다르면 두지 않고 실패로 적는다.
- 해시가 없는 논문은 처음 받았을 때의 해시를 received.json 에 적어 두고 다음부터 견준다. 그 기록이 없어지면 '검증 못 함'이라고 적는다.
- 받은 것을 실행하지 않는다. 로그인하지 않는다. 정한 네 곳의 https 주소만 연다.
- 다른 프로그램을 부르지 않는다(git 도). 저장소는 묶음 파일에서 목록에 있는 파일의 내용만 읽어 쓴다. 이력은 받지 않는다.
- 지우는 것은 이번 실행이 만든 임시 폴더(work/.fogmap-fetch-…)뿐이다. 받는 도중에 컴퓨터가 꺼져 남았으면 직접 지운다.
- 파이썬(3.8 이상)만 있으면 돈다.
"""
import hashlib
import http.client
import io
import ipaddress
import json
import os
import re
import shutil
import socket
import ssl
import sys
import tarfile
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request
import zlib
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote, urlsplit

HOSTS = ("huggingface.co", "zenodo.org", "arxiv.org")  # 받을 목록에 적힌 주소로 여는 곳
GITHUB = ("api.github.com", "codeload.github.com", "raw.githubusercontent.com")  # 저장소는 이름과 커밋만 적혀 있고 주소는 여기서 짓는다
CDN = {"huggingface.co": ".hf.co"}  # 큰 파일을 나눠 주는 곳. 지역마다 이름이 달라(us.aws.cdn.hf.co 등) 끝만 본다. 나머지 세 곳은 다른 호스트로 넘기지 않음 [확인 2026-12-24]
PAUSE = {"arxiv.org": 15}  # 초. arXiv 의 robots.txt 가 바라는 간격
MOST_SINGLE = 200  # 묶음에 없어 하나씩 받는 파일 수. 시작값 [추론]
AGENT = {"User-Agent": "setup-fetch/1.0"}
GOT, HAVE, NOHASH, UNSURE, FAILED, MANUAL = "받음", "이미 있음", "받음(견줄 기록 없음)", "검증 못 함", "실패", "직접 받아야 함"
_last = {}  # 곳마다 마지막으로 연 때


class Stop(Exception):
    """그 항목을 받지 못한 까닭."""


class Unsure(Exception):
    """파일은 있지만 받은 그대로인지 견줄 것이 없는 까닭."""


def plain(text):
    """화면과 표를 어지럽힐 글자를 뺀 한 줄."""
    return " ".join("".join(c if c.isprintable() else " " for c in str(text)).split()).replace("|", "/")


def checked_url(url, hosts=HOSTS):
    parts = urlsplit(str(url))
    if parts.scheme != "https" or parts.netloc not in hosts or not re.fullmatch(r"[!-~]+", str(url)):
        raise Stop("정해 둔 곳의 https 주소가 아님")
    return url


def checked_folder(name):
    if not re.fullmatch(r"(github|huggingface|zenodo|arxiv)-[A-Za-z0-9._-]*[A-Za-z0-9_]", str(name)):
        raise Stop("폴더 이름이 규칙에 맞지 않음")
    return name


def checked_path(path):
    """폴더 밖으로 나가거나 윈도에서 다른 뜻이 되는 파일 이름을 막는다."""
    pieces = str(path).split("/")
    for piece in pieces:
        if (not piece or piece[-1] in ". " or re.search(r'[\x00-\x1f<>:"\\|?*]', piece)
                or re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?|\.git", piece, re.I)):
            raise Stop("파일 이름이 안전하지 않음: " + plain(path)[:80])
    return Path(*pieces)


def check_names(paths):
    """크고 작은 글자나 글자를 적는 법(한글 자모, 악센트)만 다른 이름이 함께 있으면 멈춘다. 윈도와 맥에서는 하나가 다른 하나를 덮는다.
    폴더 이름도 본다. 어느 컴퓨터에서나 같은 결과가 되게, 가리는 컴퓨터에서도 받지 않는다."""
    seen = {}

    def add(here, kind, again):
        key = unicodedata.normalize("NFC", unicodedata.normalize("NFC", here).casefold())
        before = seen.setdefault(key, (here, kind))
        if before != (here, kind) or again and key in files:
            raise Stop("이름이 거의 같아 서로 덮을 수 있는 파일이 있음: %s, %s" % (plain(before[0])[:80], plain(here)[:80]))
        return key

    files = set()
    for path in paths:
        for n in range(1, len(path.parts)):
            add("/".join(path.parts[:n]), "folder", False)
        files.add(add(path.as_posix(), "file", True))


@contextmanager
def workspace(into):
    """이번 실행만 쓰는 새 폴더. 받는 자리의 바깥(옆)에 두고, 이름은 겹치지 않게 그때 지어지며, 지우는 것은 이 폴더뿐이다."""
    made = Path(tempfile.mkdtemp(prefix=".fogmap-fetch-", dir=str(into.parent)))
    try:
        yield made
    finally:
        shutil.rmtree(str(made), ignore_errors=True)


def settle(made, folder):
    """다 받고 확인한 폴더를 제자리로 옮긴다. 이미 있는 것은 덮지 않는다."""
    if os.path.lexists(str(folder)):
        raise Stop("받는 사이에 같은 이름의 폴더가 생김. 옮기고 다시 실행")
    made.rename(folder)


# --- 파일 -------------------------------------------------------------------

class SameRules(urllib.request.HTTPRedirectHandler):
    """넘겨질 때마다 본다. https 이고, 처음 연 곳이거나 그곳의 CDN 이어야 한다. 견줄 해시가 없는 파일은 CDN 으로도 가지 못한다."""

    def __init__(self, host, stay):
        self.host, self.cdn = host, None if stay else CDN.get(host)

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = urlsplit(newurl)
        known = new.netloc == self.host or self.cdn and re.fullmatch(r"[a-z0-9.-]+", new.netloc) and new.netloc.endswith(self.cdn)
        if new.scheme != "https" or not known:
            raise Stop("정해 두지 않은 곳(%s)으로 넘겨져 받지 않음" % plain(new.netloc)[:80])
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def check_public(address):
    """사설망, 이 컴퓨터, 링크 로컬처럼 인터넷이 아닌 주소면 멈춘다."""
    ip = ipaddress.ip_address(address.partition("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    if not ip.is_global or ip.is_multicast:
        raise Stop("인터넷이 아닌 안쪽 주소(%s)로 이어져 열지 않음" % ip)


class PublicOnly(http.client.HTTPSConnection):
    """잇기 전에 이름이 가리키는 주소를 모두 보고, 이은 뒤 보내기 전에 실제 상대를 한 번 더 본다(그 사이에 이름이 다른 곳을 가리킬 수 있음).
    프록시를 쓰면 이름을 푸는 것이 프록시라 여기서는 볼 수 없다."""

    proxied = False

    def set_tunnel(self, *args, **more):
        self.proxied = True
        super().set_tunnel(*args, **more)

    def connect(self):
        if not self.proxied:
            for *_, at in socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM):
                check_public(at[0])
        super().connect()
        if not self.proxied:
            try:
                check_public(self.sock.getpeername()[0])
            except Stop:
                self.close()
                raise


class PublicHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(PublicOnly, req, context=ssl.create_default_context())


def open_url(url, stay):
    opener = urllib.request.build_opener(SameRules(urlsplit(url).netloc, stay), PublicHandler())
    return opener.open(urllib.request.Request(url, headers=AGENT), timeout=60)


def hasher(recorded, size):
    kind = (recorded or "sha256:").partition(":")[0]
    if kind == "git":  # git 이 파일에 붙이는 번호: 머리말과 내용의 sha1
        return hashlib.sha1(b"blob %d\0" % size)
    if kind not in ("sha256", "md5"):
        raise Stop("모르는 해시 종류")
    return hashlib.new(kind)


def hash_of(path, recorded):
    h = hasher(recorded, path.stat().st_size)
    with open(path, "rb") as f:
        for part in iter(lambda: f.read(1 << 20), b""):
            h.update(part)
    return h.hexdigest()


@contextmanager
def opening(url, stay):
    """주소를 열고, 열거나 읽다가 생긴 일을 까닭으로 바꾼다."""
    host = urlsplit(url).hostname
    try:
        with open_url(url, stay) as answer:
            yield answer
    except urllib.error.HTTPError as e:
        if host == "api.github.com" and e.code in (403, 429):
            raise Stop("GitHub 에 물을 수 있는 횟수를 넘었을 수 있음(%d). 한 시간 뒤 다시 실행" % e.code) from None
        raise Stop("로그인이나 허락이 필요하다고 함(%d)" % e.code if e.code in (401, 402, 403) else "사이트가 열어 주지 않음(%d)" % e.code) from None
    except (OSError, http.client.HTTPException) as e:
        raise Stop("받다가 끊김: " + plain(getattr(e, "reason", None) or e)[:120]) from None
    except (tarfile.TarError, EOFError, zlib.error) as e:
        raise Stop("묶음 파일이 깨짐: " + plain(e)[:120]) from None


def download(entry, target, limit, hosts=HOSTS):
    """한 파일. 상한과 적힌 크기를 넘으면 그 자리에서 멈춘다."""
    url, recorded, size = checked_url(entry["url"], hosts), entry.get("hash"), entry.get("size")
    host = urlsplit(url).hostname
    wait = _last.get(host, float("-inf")) + PAUSE.get(host, 0) - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    most, got = limit if size is None else min(size, limit), 0
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with opening(url, stay=not recorded) as answer, open(target, "xb") as out:
            for part in iter(lambda: answer.read(1 << 20), b""):
                got += len(part)
                if got > most:
                    raise Stop("적힌 크기보다 큼" if size is not None else "크기가 상한을 넘음")
                out.write(part)
    finally:
        _last[host] = time.monotonic()
    if size is not None and got != size:
        raise Stop("적힌 크기와 다름")
    if recorded:
        if hash_of(target, recorded) != recorded.partition(":")[2]:
            raise Stop("받은 파일의 해시가 적힌 것과 다름")
    elif target.suffix == ".pdf" and open_head(target) != b"%PDF-":
        raise Stop("논문 파일이 아니라 다른 것이 옴(안내 화면일 수 있음)")


def open_head(path):
    with open(path, "rb") as f:
        return f.read(5)


def compare(entries, folder, first):
    """폴더에 있는 파일이 모두 적힌 것과 같은지. entries: (자리, 줄) 들, first: 해시가 없는 것의 처음 받은 해시"""
    lost = None
    for path, entry in entries:
        recorded = entry.get("hash") or first.get(str(path))
        here = folder / path
        if not here.is_file():
            raise Stop("폴더는 있는데 파일이 빠짐: %s. 폴더를 지우고 다시 실행" % path.as_posix())
        if not recorded:
            lost = lost or path.as_posix()
        elif hash_of(here, recorded) != recorded.partition(":")[2]:
            raise Stop("있는 파일이 적힌 것과 다름: %s. 고친 적이 없으면 폴더를 지우고 다시 실행" % path.as_posix())
    if lost:
        raise Unsure("처음 받은 기록이 없어 받은 그대로인지 알 수 없음: %s. 폴더를 지우고 다시 실행하면 새로 받음" % lost)


def get_files(item, folder, limit, seen):
    entries = [(checked_path(e["path"]), e) for e in item["files"]]
    if not entries:
        raise Stop("받을 파일이 적혀 있지 않음")
    check_names([p for p, _ in entries])
    first = {str(p): seen.get(folder.name + "/" + p.as_posix()) for p, e in entries if not e.get("hash")}  # 처음 받았을 때의 해시
    if folder.exists():
        compare(entries, folder, first)
        return HAVE
    with workspace(folder.parent) as work:
        new, left = work / "new", limit
        for path, entry in entries:
            download(entry, new / path, left)
            left -= (new / path).stat().st_size
        now = {str(p): "sha256:" + hash_of(new / p, None) for p, e in entries if not e.get("hash")}
        compare(entries, new, now)  # 다 받은 뒤에 한 번 더. 하나가 다른 하나를 덮었으면 여기서 드러난다
        settle(new, folder)
    seen.update({folder.name + "/" + Path(p).as_posix(): h for p, h in now.items()})
    return GOT if not now else NOHASH


# --- 저장소 -----------------------------------------------------------------

def listing(repo, tree):
    """그 커밋의 파일 목록. 목록에서 폴더마다의 해시를 다시 셈해, 적어 둔 해시(tree)에서 이어지는 목록인지 본다."""
    with opening("https://api.github.com/repos/%s/git/trees/%s?recursive=1" % (repo, tree), stay=True) as answer:
        body = answer.read(50000001)
    if len(body) > 50000000:
        raise Stop("파일 목록이 너무 큼")
    data = json.loads(body.decode("utf-8"))
    if data.get("truncated"):
        raise Stop("파일이 너무 많아 목록을 다 받을 수 없음")
    known, inside = {"": tree}, {}
    for e in data["tree"]:
        if not re.fullmatch(r"[0-9a-f]{40}", e["sha"]) or not re.fullmatch(r"[0-7]{5,6}", e["mode"]):
            raise Stop("파일 목록의 모양이 다름")
        if e["type"] == "tree":
            known[e["path"]] = e["sha"]
        inside.setdefault(e["path"].rpartition("/")[0], []).append(e)
    if not set(inside) <= set(known):
        raise Stop("파일 목록이 커밋과 다름")
    for at, sha in known.items():
        rows = []
        for e in inside.get(at, ()):
            name = e["path"].rpartition("/")[2].encode("utf-8")
            rows.append((name + (b"/" if e["type"] == "tree" else b""), e["mode"].lstrip("0").encode() + b" " + name + b"\0" + bytes.fromhex(e["sha"])))
        held = b"".join(row for _, row in sorted(rows))
        if hashlib.sha1(b"tree %d\0" % len(held) + held).hexdigest() != sha:
            raise Stop("파일 목록이 커밋과 다름")
    # 하위 모듈(commit)은 다른 저장소라 받지 않는다
    return [(checked_path(e["path"]), {"path": e["path"], "hash": "git:" + e["sha"], "size": int(e["size"])}) for e in data["tree"] if e["type"] == "blob"]


class Limited:
    """묶음 파일을 읽는 자리. 받은 크기가 상한을 넘으면 멈춘다."""

    def __init__(self, answer, limit):
        self.answer, self.left = answer, limit

    def read(self, size=-1):
        part = self.answer.read(size)
        self.left -= len(part)
        if self.left < 0:
            raise Stop("묶음 파일이 상한을 넘음")
        return part


def keep(body, target, entry):
    """묶음에서 읽은 내용이 목록의 해시와 같을 때만 둔다."""
    h, left = hasher(entry["hash"], entry["size"]), entry["size"]
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "xb") as out:
        for part in iter(lambda: body.read(1 << 20), b""):
            left -= len(part)
            if left < 0:
                break
            h.update(part)
            out.write(part)
    if left == 0 and "git:" + h.hexdigest() == entry["hash"]:
        return True
    target.unlink()  # 방금 임시 폴더에 만든 것
    return False


def unpack(repo, commit, entries, new, limit):
    """묶음을 풀지 않는다. 확인한 목록에 있는 이름의 내용만 읽어 우리가 정한 자리에 쓴다. 묶음에 적힌 경로, 링크, 권한은 쓰지 않는다.
    남은 것(묶음에서 빼거나 바꾸도록 저장소가 정한 파일)을 돌려준다."""
    left, passed = {e["path"]: (p, e) for p, e in entries}, 0
    with opening("https://codeload.github.com/%s/tar.gz/%s" % (repo, commit), stay=True) as answer:
        with tarfile.open(fileobj=Limited(answer, limit + 10000000), mode="r|gz") as tar:
            for member in tar:
                passed += member.size
                if passed > limit * 2:
                    raise Stop("묶음 파일이 상한을 넘음")
                name = member.name.partition("/")[2]
                path, entry = left.get(name, (None, None))
                if entry and member.issym():  # 링크는 만들지 않고, 가리키는 글만 든 파일로 둔다
                    body = io.BytesIO(member.linkname.encode("utf-8", "surrogateescape"))
                elif entry and member.isreg() and member.size == entry["size"]:
                    body = tar.extractfile(member)
                else:
                    continue
                if keep(body, new / path, entry):
                    del left[name]
    return list(left.values())


def get_repo(item, folder, limit):
    repo, commit, tree = str(item["repo"]), str(item["commit"]), str(item["tree"])
    if not re.fullmatch(r"[A-Za-z0-9-]+/(?!\.{1,2}$)[A-Za-z0-9._-]+", repo) or not all(re.fullmatch(r"[0-9a-f]{40}", x) for x in (commit, tree)):
        raise Stop("저장소 이름이나 커밋이 규칙에 맞지 않음")
    have = folder.exists()
    try:
        entries = listing(repo, tree)
    except Stop as e:
        if have:
            raise Unsure("폴더는 있지만 견줄 파일 목록을 받지 못함: %s" % e) from None
        raise
    if have:
        compare(entries, folder, {})
        return HAVE
    if not entries:
        raise Stop("받을 파일이 없는 저장소")
    check_names([p for p, _ in entries])
    if sum(e["size"] for _, e in entries) > limit:
        raise Stop("크기가 상한 %dMB 를 넘어 받지 않음" % (limit // 1000000))
    with workspace(folder.parent) as work:
        new = work / "new"
        more = unpack(repo, commit, entries, new, limit)
        if len(more) > MOST_SINGLE:
            raise Stop("묶음에 없거나 내용이 다른 파일이 %d개라 받지 않음" % len(more))
        for path, entry in more:
            download(dict(entry, url="https://raw.githubusercontent.com/%s/%s/%s" % (repo, commit, quote(entry["path"]))), new / path, limit, GITHUB)
        compare(entries, new, {})
        settle(new, folder)
    return GOT


# --- 차례대로 ---------------------------------------------------------------

def get(item, into, limit, seen):
    """(상태, 까닭이나 폴더)"""
    if not item.get("ok"):
        return MANUAL, item.get("why") or "까닭이 적혀 있지 않음"
    try:
        folder = into / checked_folder(item.get("folder"))
        return (get_repo(item, folder, limit) if item.get("repo") else get_files(item, folder, limit, seen)), folder.name
    except Unsure as e:
        return UNSURE, str(e)
    except Stop as e:
        return FAILED, str(e)
    except (OSError, KeyError, TypeError, ValueError) as e:
        return FAILED, "%s: %s" % (type(e).__name__, plain(e)[:150])


def run(listed, into):
    data = json.loads(listed.read_text(encoding="utf-8"))
    into.mkdir(parents=True, exist_ok=True)
    into = into.resolve()
    if os.name == "nt" and not str(into).startswith("\\\\"):
        into = Path("\\\\?\\" + str(into))  # 윈도에서 260자가 넘는 경로도 쓰게
    kept = into / "received.json"
    try:
        seen = {k: v for k, v in json.loads(kept.read_text(encoding="utf-8"))["first_sha256"].items() if re.fullmatch(r"sha256:[0-9a-f]{64}", str(v))}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        seen = {}
    rows = []
    for item in data["items"]:
        name = plain(item.get("name"))
        if item.get("ok"):
            print("- %s 받는 중" % name, flush=True)
        state, told = get(item, into, int(data["limit_mb"]) * 1000000, seen)
        rows.append({"name": name, "state": state, "told": plain(told), "source": plain(item.get("source") or ""), "license": plain(item.get("license") or "")})
        kept.write_text(json.dumps({"items": rows, "first_sha256": seen}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    lines = ["# 받은 것과 못 받은 것", "", "| 이름 | 상태 | 폴더나 까닭 | 출처 | 라이선스 |", "|---|---|---|---|---|"]
    lines += ["| %s |" % " | ".join(r[k] or "-" for k in ("name", "state", "told", "source", "license")) for r in rows]
    (into / "received.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return rows


def main():
    for out in (sys.stdout, sys.stderr):
        out.reconfigure(errors="replace")
    here = Path(__file__).resolve().parent
    into = here / "work" / "downloads"
    rows = run(here / "fetch.json", into)
    print()
    for r in rows:
        print("[%s] %s: %s" % (r["state"], r["name"], r["told"]))
    failed, unsure = (sum(r["state"] == s for r in rows) for s in (FAILED, UNSURE))
    print("\n받은 것 %d, 검증 못 한 것 %d, 실패 %d, 직접 받아야 하는 것 %d. 목록: %s" % (
        sum(r["state"] in (GOT, HAVE, NOHASH) for r in rows), unsure, failed, sum(r["state"] == MANUAL for r in rows), into / "received.md"))
    return 1 if failed or unsure else 0


if __name__ == "__main__":
    sys.exit(main())
