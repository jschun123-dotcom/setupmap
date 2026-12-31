"""판정 모델에 묻는 토큰(이슈 #607). 사람이 만들거나 넣지 않는다: 처음 물을 때 도구가 서버에서 기기 토큰을 받아 사용자 폴더에 둔다.

기기 토큰으로 되는 것은 읽을 차례를 묻는 것뿐이고, 받는 데 로그인이 없으며, 사람과 이어지지 않는다.
자리는 ~/.fogmap/device-<서버 주소의 sha256 앞 12자>.json(FOGMAP_HOME 이 있으면 그 폴더). 받은 서버의 주소를 함께 적어 두고, 부르는 서버와 글자까지 같을 때만 다시 쓴다. 맥과 리눅스에서는 나만 읽게(600) 만들고, 윈도에서는 내 사용자 폴더의 권한을 따른다.
로그인한 사람의 토큰이 환경 변수 FOGMAP_AGENT_TOKEN 에 있으면 그것이 먼저다. 값은 화면, 기록, 오류 글에 적지 않는다.

FOGMAP_JUDGE  비움 = 보내기 전에 묻는다 · on = 보내도 된다고 미리 답해 둔 것(화면 없는 실행) · off = 묻지도 보내지도 않는다
"""
import hashlib
import json
import os
import re

SHAPE = re.compile(r"fgm_device_[A-Za-z0-9_-]{20,200}")


def login(env):
    """로그인한 사람의 토큰. 링크 올리기는 이것으로만 된다."""
    return (env.get("FOGMAP_AGENT_TOKEN") or "").strip()


def choice(env):
    said = (env.get("FOGMAP_JUDGE") or "").strip().lower()
    return said if said in ("on", "off") else "ask"


def path(env, server):
    """그 서버에서 받은 기기 토큰의 자리. 사용자 폴더를 모르면 None."""
    home = env.get("FOGMAP_HOME") or next((os.path.join(env[k], ".fogmap") for k in ("USERPROFILE", "HOME") if env.get(k)), None)
    return home and os.path.join(home, f"device-{hashlib.sha256(server.encode()).hexdigest()[:12]}.json")


def kept(env, server):
    """이 서버에서 받아 둔 토큰. 다른 서버에서 받은 것이거나 읽을 수 없으면 빈 글."""
    try:
        with open(path(env, server) or "", encoding="utf-8") as f:
            found = json.loads(f.read(2000))
        same = found["server"] == server and isinstance(found["token"], str)
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    return found["token"] if same and SHAPE.fullmatch(found["token"]) else ""


def token(env, web, server):
    """(토큰, 없으면 까닭). 이어 둔 것이 없으면 서버에서 받는다. 사람이 보내도 된다고 한 뒤에만 부른다."""
    if have := login(env) or kept(env, server):
        return have, None
    status, got = web("POST", f"{server}/api/v1/agent/devices", {}, None)
    raw = got.get("token") if status == 201 and isinstance(got, dict) else None
    if not isinstance(raw, str) or not SHAPE.fullmatch(raw):
        return "", "서버에 닿지 않음" if status == 0 else "오늘 새로 이을 수 있는 수를 다 씀" if status == 429 else f"기기 토큰을 받지 못함(답 {status})"
    try:
        _save(env, server, raw)
    except (OSError, TypeError):
        pass                                         # 둘 곳이 없으면 이번에만 쓴다
    return raw, None


def _save(env, server, raw):
    where = path(env, server)
    os.makedirs(os.path.dirname(where), mode=0o700, exist_ok=True)
    new = f"{where}.{os.getpid()}"                   # 두 창이 함께 받아도 섞이지 않게
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        f.write(json.dumps({"server": server, "token": raw}) + "\n")
    os.replace(new, where)
