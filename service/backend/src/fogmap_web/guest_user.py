"""공개 체험 계정을 켜고 끄는 명령 (결정 073). 웹 파드 안에서 운영자가 한 번 돌린다.

    python -m fogmap_web.guest_user on    --by ops1 [--login guest]   계정을 만들고 로그인 화면에 적는다
    python -m fogmap_web.guest_user renew --by ops1                   비밀번호를 새로. 열려 있던 화면은 다시 로그인한다
    python -m fogmap_web.guest_user off   --by ops1                   로그인 화면에서 지우고 들어오지 못하게 한다

횟수는 운영 콘솔의 설정 값(guest.max_running, guest.per_day)에서 바꾼다.
"""
import argparse
import sys

from .admin_user import operator_of
from .api.errors import ApiError
from .db import tx
from .modules.m01_accounts import guest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m fogmap_web.guest_user")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("on", "켜기"), ("renew", "비밀번호 새로"), ("off", "끄기")):
        one = commands.add_parser(name, help=text)
        one.add_argument("--by", required=True, help="돌리는 운영자의 아이디")
        if name == "on":
            one.add_argument("--login", default="guest", help="체험 계정의 아이디")
    args = parser.parse_args(argv)
    try:
        with tx() as db:
            actor = operator_of(db, args.by)
            if args.command == "off":
                guest.turn_off(db, actor)
                said = "껐습니다. 로그인 화면에 나오지 않고, 알려진 비밀번호로 들어올 수 없습니다."
            else:
                login_id, password = guest.renew(db, actor) if args.command == "renew" else (args.login, guest.turn_on(db, args.login, actor))
                said = f"켰습니다. 로그인 화면에 나옵니다.\n아이디: {login_id}\n비밀번호: {password}"
    except ApiError as e:
        print(" ".join([e.message, *(f["reason"] for f in getattr(e, "fields", []))]), file=sys.stderr)
        return 1
    print(said)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
