"""진짜 판정 서버(judge/app)를 작은 고정 기록으로 띄운다. test_same_order.py 가 판정 모델의 의존성으로 따로 돌린다(웹의 시험 환경에는 numpy 가 없음).

    python real_judge.py <logreg|lgbm>     # 첫 줄에 포트를 찍고, 멈추거나 표준 입력이 닫힐 때까지 답함

기록과 계수는 모두 이 시험을 위해 지어낸 것이다(정답 목록, 비교 묶음, 배포한 모델과 상관없음). 지어낸 것은 기록, 계수, 글을 벡터로 바꾸는 것뿐이고
기록 찾기, 피처, 점수, 순서, 입력 검사는 진짜 코드가 한다.
"""
import os
import socket
import sys
import threading
from pathlib import Path

SERVICE = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(SERVICE / "judge"), str(SERVICE / "tests" / "judge")]

import numpy as np  # noqa: E402
import uvicorn  # noqa: E402
from app import main, model  # noqa: E402
from judgekit import FakeEncoder  # noqa: E402

# (목적, 나온 달, 도메인, 쓴 것). '구름 도구0'은 도구로는 많이, 방법으로는 한 번 쓰였다: 종류를 잘못 보내면 다른 기록을 찾는다
STUDIES = [
    ("구름 사진 지도 만들기", "2023-05", "space", [("package", "구름 도구0"), ("package", "그림 도구2"), ("method", "가리기 방법1")]),
    ("구름 지우고 맑은 지도", "2022-11", "space", [("package", "구름 도구0"), ("package", "바다 도구3"), ("method", "겹치기 방법3")]),
    ("맑은 사진 고르기", "2021-03", "space", [("package", "구름 도구0"), ("package", "그림 도구2"), ("method", "가리기 방법1"), ("task", "구름 찾기")]),
    ("세포 사진 세기", "2023-09", "bio", [("package", "세포 도구1"), ("method", "겹치기 방법3"), ("method", "구름 도구0")]),
    ("단백질 접기", "2019-02", "bio", [("package", "세포 도구1"), ("method", "나무 방법2")]),
    ("도로 사진 속 차 찾기", "2020-07", "traffic", [("package", "바다 도구3"), ("method", "나무 방법2")]),
]
WEIGHT = {"name": 1.3, "near20r": 2.1, "broad_task": 0.4, "broad_data": 0.3, "line3": 0.9, "broad_result": 0.2, "popular": 0.7, "recent": 0.5, "desc": 0.6,
          "users_mean": 0.8, "users_max": 1.1}


def stumps(columns, weights):
    """칸마다 경계 여럿인 작은 나무들(train.py 의 flat_trees 가 내는 꼴): 경계를 하나 넘을 때마다 무게/200 만큼 더해, 합이 무게 × 값에 가까움"""
    out = {k: [] for k in ("col", "cut", "flag", "flag_cut", "gone_left", "left", "right", "value", "root")}
    for col in range(columns):
        for step in range(-200, 201):
            at = len(out["col"])
            out["root"].append(at)
            for i, (left, right, value) in enumerate(((at + 1, at + 2, 0.0), (at + 1, at + 1, 0.0), (at + 2, at + 2, weights[col] / 200))):
                for k, v in (("col", col), ("cut", step / 200 if i == 0 else 0.0), ("flag", col), ("flag_cut", 1e30), ("gone_left", 0.0),
                             ("left", left), ("right", right), ("value", value)):
                    out[k].append(v)
    return out


def predictor(learner):
    enc, features = FakeEncoder(), list(WEIGHT)
    used = [[(k, model.name_key(n)) for k, n in u] for *_, u in STUDIES]
    keys = sorted({k for u in used for k in u})
    record = model.Record(used, enc.encode([p for p, *_ in STUDIES]), [m for _, m, *_ in STUDIES], {k: model.tags_of(k[1]) for k in keys},
                          dict(zip(keys, enc.encode([f"{n} 사진" for _, n in keys]), strict=True)), [d for *_, d, _ in STUDIES])
    own = model.owners(features)
    flags = [i for i, g in enumerate(own) if g != "name" and own.index(g) == i]  # 묶음마다 첫 칸은 '없음' 표시
    values = iter(WEIGHT[f] for _, at in model.groups_of(features) for f in (features[j] for j in at))
    w = [-0.3 if i in flags else next(values) for i in range(len(own))]
    params = {"w": np.array(w), "b": -0.5} if learner == "logreg" else stumps(len(own), w)
    data = model.model_bytes(learner, features, params, np.zeros(len(own)), np.ones(len(own)), enc.ident, record)
    p = model.Predictor(data, enc)
    return p, {"model_version": p.version, "data_hash": "fixture"}


def leave_with_parent():
    """띄운 시험이 어떻게 끝나든(강제로 꺼져도) 이어 둔 표준 입력이 닫히므로, 그때 스스로 끝남"""
    while os.read(0, 1):
        pass
    os._exit(0)


if __name__ == "__main__":
    threading.Thread(target=leave_with_parent, daemon=True).start()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    print(sock.getsockname()[1], flush=True)
    uvicorn.Server(uvicorn.Config(main.create_app(lambda: predictor(sys.argv[1])), log_level="error")).run(sockets=[sock])
