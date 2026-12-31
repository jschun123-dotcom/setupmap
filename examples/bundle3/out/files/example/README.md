# 예제 한 번 돌리기 (ESA-ADB 기준선)

노트북(CPU, 파이썬 3.12 이상):
```
pip install -r requirements.txt
python esa_adb_baseline.py --mission 2 --channels 21 22 --out ./work
```
- 받는 양: 채널 둘 약 80MB와 표시 파일(미션 zip 전체 약 4GB를 받지 않음)
- 결과: 화면 마지막의 JSON과 `./work/result.json`(보정 사건 단위 F0.5, 비교용 '모두 이상' 답의 점수)

점수는 ESA-ADB 논문 식 1·2를 이 스크립트에서 다시 구현한 것이라 공식 평가 파이프라인과 다를 수 있음.
