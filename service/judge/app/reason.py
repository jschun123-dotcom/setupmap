"""고른 까닭: 어느 피처가 이 후보의 점수를 얼마나 올리거나 내렸나(R2).

피처 하나를 학습 자료의 평균으로 바꿨을 때 점수가 달라지는 만큼을 셈. 로지스틱 회귀에서는 계수 × 값과 똑같고, 다른 분류기에도 그대로 쓸 수 있음.
모델 파일과 app/model.py 를 바꾸지 않으므로 다시 학습하지 않음.
"""
from app.model import FEATURES, FROM_RECORD, owners

SHOWN = 2      # 크게 움직인 것부터 몇 개
LEAST = 0.005  # 이보다 작게 움직인 것은 적지 않음
RECORD = "비슷한 연구의 사용 기록"  # 기록에서 온 피처를 둘 넘게 쓰면 '없음' 칸을 나눠 써서 하나로 묶어 말함


def reasons(predictor, x):
    """x: predictor.table 의 줄들 → 줄마다 '유사 연구 사용률 +0.82, 이름 유사도 -0.10' 꼴의 글"""
    own, base = owners(predictor.features), predictor.scores(x)
    moved = {}
    for g in dict.fromkeys(own):
        flat = x.copy()
        flat[:, [i for i, o in enumerate(own) if o == g]] = 0.0  # 칸은 평균 0 으로 맞춰져 있음
        moved[g] = base - predictor.scores(flat)
    past = [f for f in predictor.features if f in FROM_RECORD]
    names = {g: FEATURES[g] if g != "record" else FEATURES[past[0]] if len(past) == 1 else RECORD for g in moved}
    out = []
    for i in range(len(x)):
        top = sorted(((float(v[i]), g) for g, v in moved.items() if abs(v[i]) >= LEAST), key=lambda t: -abs(t[0]))[:SHOWN]
        out.append(", ".join(f"{names[g]} {v:+.2f}" for v, g in top) or "평균과 비슷함")
    return out
