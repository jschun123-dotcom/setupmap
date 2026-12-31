"""내려받는 셋업의 상자가 켜질 때 처음 도는 글: 편집 화면(JupyterLab)을 켠다. 표준 라이브러리만 쓴다.

내 컴퓨터의 work 폴더에 쓸 수 있어야 해서, 그 폴더의 주인과 같은 번호로 바꾼 뒤에 화면을 켠다.
- 리눅스: 상자 안에서도 폴더의 주인이 내 번호로 보인다. 1000 이 아닌 사람도 많아 번호를 고정하지 않는다.
- 맥과 윈도의 도커 데스크톱: 주인이 0 으로 보일 수 있지만 누구나 쓸 수 있다. 그때는 1000 으로 돈다.
- 주인이 0 이고 1000 이 쓸 수 없으면(관리자가 푼 폴더, 관리자 없이 도는 도커) 0 그대로 둔다.
"""
import os
import subprocess
import sys

WORK = "/setup/work"
USER = 1000
LAB = ["/opt/screen/bin/jupyter-lab", "--ip=0.0.0.0", "--port=8888", "--no-browser", "--allow-root", "--log-level=WARN",
       f"--ServerApp.root_dir={WORK}", "--LabApp.default_url=/lab/tree/start.ipynb",
       # 다른 이름으로 들어온 부름을 막는다. 상자 안에서는 0.0.0.0 으로 열어 저절로는 켜지지 않는다
       "--ServerApp.allow_remote_access=False"]


def can_write(number):
    return subprocess.call(["test", "-w", WORK], user=number, group=number, extra_groups=[]) == 0


def who(owner, group, can_write=can_write):
    """화면을 돌릴 (사용자, 묶음) 번호."""
    if owner:
        return owner, group
    return (USER, USER) if can_write(USER) else (0, 0)


def main():
    if os.getuid() == 0:
        at = os.stat(WORK)
        user, group = who(at.st_uid, at.st_gid)
        os.setgroups([])
        os.setgid(group)
        os.setuid(user)
    if not os.access(WORK, os.W_OK):
        print("work 폴더에 쓸 수 없어 저장이 안 됩니다. 폴더의 쓰기 권한을 확인해 주세요.", file=sys.stderr, flush=True)
    line = "=" * 72
    print(f"\n{line}\n몇 초 뒤 브라우저에서 이 주소를 엽니다 (끄기: Ctrl+C)\n\n  {os.environ.get('FOGMAP_OPEN', '')}\n{line}\n", flush=True)
    os.execv(LAB[0], LAB)


if __name__ == "__main__":
    main()
