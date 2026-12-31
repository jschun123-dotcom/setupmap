"""계정을 만드는 명령 (research R-18). 임시 비밀번호는 화면에 한 번만 보이고 어디에도 적히지 않는다.

    python -m fogmap_web.admin_user create --login ops1 --role operator [--name 이름]      첫 운영자
    python -m fogmap_web.admin_user create --login hana --role user --by ops1              그 뒤로는 누가 만드는지
    python -m fogmap_web.admin_user reset  --login hana --by ops1                          임시 비밀번호 새로
    python -m fogmap_web.admin_user reset  --user 900000001 --login gaon --by ops1         시연 계정. 몇 번이든 새 비밀번호
    python -m fogmap_web.admin_user attach --user 900000001 --login gaon --by ops1         로그인 없는 계정에 붙이기

reset --user 와 attach 는 시연 자료의 사람(가온 900000001·누리 900000002·다온 900000011·라온 900000012)으로 들어가 볼 때 쓴다.
저장소에 비밀번호를 적어 두지 않으려고 시연 자료에는 로그인 정보가 없다.
"""
import argparse
import sys

from .api.errors import ApiError, Conflict, Invalid
from .db import tx
from .modules.m01_accounts import guest, users


def operator_of(db, login_id: str | None) -> int | None:
    if login_id is None:
        return None
    found = users.by_login_id(db, login_id)
    if found is None or found["user_role"] != "operator":
        raise Conflict("--by 에는 운영자의 아이디를 적습니다.")
    return found["user_id"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m fogmap_web.admin_user")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create", help="계정 만들기")
    create.add_argument("--role", choices=("user", "operator"), required=True)
    create.add_argument("--name", help="화면에 보일 이름. 없으면 아이디")
    reset = commands.add_parser("reset", help="임시 비밀번호 새로 내기")
    reset.add_argument("--user", type=int, help="시연 계정 번호. 아직 아이디가 없으면 --login 을 붙이고 비밀번호를 낸다")
    attach = commands.add_parser("attach", help="로그인 정보가 없는 계정(시연 자료)에 아이디 붙이기")
    attach.add_argument("--user", type=int, required=True)
    for one in (create, reset, attach):
        one.add_argument("--login", required=True)
        one.add_argument("--by", help="만드는 운영자의 아이디. 첫 운영자를 만들 때만 뺀다", required=one is not create)
    args = parser.parse_args(argv)
    try:
        with tx() as db:
            actor = operator_of(db, args.by)
            if args.command == "create":
                user_id, password = users.create(db, args.login, args.name or args.login, args.role, actor)
            elif args.command == "attach":
                user_id, password = args.user, users.attach(db, args.user, args.login, actor)
            else:
                found = users.by_login_id(db, args.login)
                if found is None and args.user is not None:
                    user_id, password = args.user, users.attach(db, args.user, args.login, actor)
                elif found is None:
                    raise Conflict("없는 아이디입니다. 시연 계정이면 --user 에 계정 번호를 함께 적습니다.")
                elif args.user not in (None, found["user_id"]):
                    raise Conflict("그 아이디는 다른 계정의 것입니다.")
                elif guest.is_guest(db, found["user_id"]):
                    raise Conflict("공개 체험 계정입니다. python -m fogmap_web.guest_user renew 를 씁니다.")
                else:
                    user_id, password = found["user_id"], users.reset_password(db, found["user_id"], actor)
    except ApiError as e:
        detail = "; ".join(f"{f['field'].removeprefix('body.')}: {f['reason']}" for f in e.fields) \
            if isinstance(e, Invalid) else ""
        print(" ".join(filter(None, (e.message, detail))), file=sys.stderr)
        return 1
    print(f"계정 번호: {user_id}\n임시 비밀번호(지금 한 번만 보임): {password}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
