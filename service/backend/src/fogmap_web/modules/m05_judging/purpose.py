"""판정 모델에게 보내는 목적 글. 물을 때와 학습 자료로 낼 때가 같은 글이어야 해서 한 곳에서 만든다."""

FIELDS = ("situation", "want", "outcome")  # 판정 모델이 배운 글의 줄 차례(judge/app/model.py lines_of): 상황, 하고 싶은 것, 바라는 결과


def lines(inputs: dict) -> str:
    """칸마다 한 줄. 모델은 셋째 줄에서 바라는 결과를 읽으므로 칸 안의 줄바꿈은 띄어쓰기로 바꾼다. 빈 칸은 줄을 만들지 않는다."""
    said = (" ".join((inputs.get(f) or "").split()) for f in FIELDS)
    return "\n".join(s for s in said if s)[:4000]
