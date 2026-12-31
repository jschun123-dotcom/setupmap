"""현행 판의 커밋과 지금 커밋 사이에 바뀐 judge/ 파일로 변화 종류를 정함(contracts/judge-api.md '변화 종류').

    python change_kind.py --base <현행 판의 code_commit, 없으면 빈 글> [--head HEAD] [--fault]

첫 줄에 종류 하나만 찍음. 정하지 못하면 끝 코드 2(짐작해서 학습을 건너뛰지 않음).
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PARTS = {  # 위에서부터 먼저 맞는 것
    # 임베딩·특징이 바뀌면 옛 모델을 읽지 못하므로(app/model.py 의 Predictor) app/ 안에서도 이 둘은 다시 학습함
    "model": ("train.py", "model_config.yaml", "requirements-train.txt", "app/encoder.py", "app/model.py"),
    "code": ("app/", "Dockerfile", "k8s/", "requirements-serve.txt"),
    "data": ("DATA_VERSION", "MANIFEST.json"),
    # 모델도 이미지도 바꾸지 않는 것: 판 번호, 검사 도구, 출처 기록
    None: ("VERSION", "evaluate.py", "check.py", "unseen.py", "unseen.Dockerfile", "table.py", "table.Dockerfile", "keep_checked.py", "change_kind.py", "prepare_exclude.py", "SOURCE_COMMIT", "Makefile", "RELEASE"),
}
# gate.yaml 은 바꾸지 않는 파일이다. R6 의 부분별 하락과 후보 200개의 응답 시간(결정 098, 101), 처음 보는 분야(결정 154) 하나만 받는다: (바꾸기 전 sha256, 바꾼 뒤 sha256)
GATE_ONCE = ("9b8d63e5c1be5f3d876f4cbfe2a48a86883b839e54d1c456ca8a66db4bf60daa",
             "8644ac9d04c3c02dff7420fe78c4f004cf243bee479ec382a6cfb91affda14ac")
NOTES = {"shape"}  # MANIFEST.json 에서 재서 적기만 하는 칸(#522). 이것만 다르면 자료가 바뀐 것이 아님
KINDS = ("baseline", "redeploy", "code", "data", "model", "mixed", "incident")
TRAIN_KINDS = ("baseline", "data", "model", "mixed")


class KindError(Exception):
    pass


def release_order(name):
    """릴리스 이름의 차례(견줄 수 있는 값). 정해 둔 이름만: R1~R4, R5a, R5b, 그 뒤는 R6, R7 … 아니면 None"""
    if not re.fullmatch(r"R(?:[1-4]|5[ab]|[6-9]|[1-9]\d+)", name or ""):
        return None
    return int(name[1:].rstrip("ab")), name[-1] if name[-1] in "ab" else ""


def part_of(path):
    for part, names in PARTS.items():
        if any(path.startswith(n) if n.endswith("/") else path == n for n in names):
            return part
    # gate.yaml 과 checks.yaml(점검의 문턱)도 여기로 옴: 한 번 커밋한 뒤 바꾸지 않는 파일
    raise KindError(f"어느 종류인지 정하지 않은 파일이 바뀜: {path}")


def kind_of(changed, fault=False):
    parts = {part_of(p) for p in changed} - {None}
    if fault:
        if parts:
            raise KindError("장애 연습 커밋에 다른 변화가 섞임")
        return "incident"
    return "mixed" if len(parts) > 1 else parts.pop() if parts else "redeploy"


def changed_files(base, head, folder=HERE):
    """folder 아래에서 바뀐 파일(folder 기준 경로). 이름을 바꾼 파일은 지움과 더함 둘로 셈"""
    p = subprocess.run(["git", "diff", "--name-only", "--no-renames", "--relative", "-z", "--end-of-options", base, head, "--", "."],
                       cwd=folder, capture_output=True, text=True, encoding="utf-8")
    if p.returncode:
        raise KindError("두 커밋을 견주지 못함(얕은 복제면 GIT_DEPTH 를 0 으로)")
    return [x for x in p.stdout.split("\0") if x]


def allowed_gate(base, head, folder=HERE):
    """gate.yaml 이 정해 둔 한 가지로만 바뀌었나"""
    shas = []
    for at in (base, head):
        p = subprocess.run(["git", "show", "--end-of-options", f"{at}:./gate.yaml"], cwd=folder, capture_output=True)
        shas.append(hashlib.sha256(p.stdout).hexdigest() if p.returncode == 0 else None)
    return tuple(shas) == GATE_ONCE


def only_notes(base, head, folder=HERE):
    """MANIFEST.json 이 재서 적는 칸(NOTES)에서만 다른가. 한쪽에 파일이 없거나 읽지 못하면 아니오(자료가 바뀐 것으로 봄)"""
    seen = []
    for at in (base, head):
        p = subprocess.run(["git", "show", "--end-of-options", f"{at}:./MANIFEST.json"], cwd=folder, capture_output=True)
        try:
            seen.append({k: v for k, v in json.loads(p.stdout).items() if k not in NOTES})
        except (ValueError, AttributeError):
            return False
    return seen[0] == seen[1]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base", required=True)
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--fault", action="store_true", help="수동 파이프라인의 R5_FAULT 가 있을 때")
    a = ap.parse_args(argv)
    try:
        if not a.base:
            if a.fault:
                raise KindError("현행 판이 없으면 장애 연습을 할 수 없음")
            print("baseline")
        else:
            files = changed_files(a.base, a.head)
            if "gate.yaml" in files and allowed_gate(a.base, a.head):
                files.remove("gate.yaml")
            if "MANIFEST.json" in files and only_notes(a.base, a.head):
                files.remove("MANIFEST.json")
            print(kind_of(files, a.fault))
    except (KindError, OSError) as e:
        print(f"멈춤: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
