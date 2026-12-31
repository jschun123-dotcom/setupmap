# 시험용 묶음: 형식 3(첫 작업 예제 칸)

이슈 #202 끝까지 잇기에서 실제로 돌린 조사(위성 원격 측정 이상 탐지)와 예제를 형식 3으로 옮긴 것.

- `definition.json`: 묶음 정의. 맨 위 `"format": 3`, 맨 아래 `example` 칸이 새로 생긴 자리
- `example/`: 예제 파일(ESA-ADB 자료 일부를 받아 창 단위 Isolation Forest로 보정 사건 단위 F0.5를 냄)
- `record.jsonl`: #202 조사 기록(e2e-202). 고름 사건 548(자료)·549·550(지표)·551(방법)이 예제에 이어짐
- `out/`: `python -m fogmap.bundle build`로 만든 묶음. 사람이 볼 곳은 `out/GUIDE.md` 맨 앞 '처음 해 볼 것'
- `repo/`: 묶음이 담은 조사 스킬의 그때 글. 지금 도는 글은 `plugin/`에 있고 이것은 다시 만들기에만 씀. 고치지 않음
- `example_output.txt`: 예제를 실제로 돌린 출력(채널 21·22, 창 전체가 정상인 것만 학습한 판). 기대 결과 범위를 정한 근거

다시 만들기·검사:
```
python -m fogmap.bundle build examples/bundle3/record.jsonl examples/bundle3/definition.json examples/bundle3/out --at 2026-12-22T10:00:00+09:00 --repo examples/bundle3/repo
python -m fogmap.bundle check examples/bundle3/record.jsonl examples/bundle3/definition.json examples/bundle3/out --repo examples/bundle3/repo
```
