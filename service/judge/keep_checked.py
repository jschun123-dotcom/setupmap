"""점검까지 통과했을 때만 모델을 남김. Dockerfile 이 `make check` 바로 다음에 부름.

    python keep_checked.py <JUDGE_OUT> <make check 의 끝 코드>

- 학습은 끝났는데 점검이 강제로 죽으면(메모리 부족 같은 것) stage.json 은 '성공'이고 model.json 도 남아 있음. 여기서 그것을 막음
- 통과: 끝 코드 0, checked.txt, 통과라고 적힌 reports/checks.json, 성공한 stage.json, 카드와 같은 모델 파일이 모두 있을 때
- 아니면 model.json 과 card.json 을 지우고(없으면 최종 이미지가 만들어지지 않음) stage.json 에 까닭을 적음. 먼저 적힌 실패의 까닭은 그대로 둠
- 끝 코드는 늘 0: 여기서 멈추면 stage.json 을 꺼낼 수 없음. 이 파일이 죽으면 이미지 짓기가 멈춤
"""
import hashlib
import json
import sys
from pathlib import Path

HELD = 2


def read(path):
    """JSON 객체. 없거나 쓰다 만 것이면 빈 것"""
    try:
        got = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def missing(out, code):
    """통과하지 못한 까닭. 통과면 None"""
    report, card, model = read(out / "reports" / "checks.json"), read(out / "card.json"), out / "model.json"
    if code != 0:
        return f"학습이나 점검이 끝나지 않음(make 끝 코드 {code})"
    if read(out / "stage.json").get("exit_code") != 0:
        return "학습이 성공했다는 기록이 없음"
    if not (out / "checked.txt").exists() or report.get("result") != "pass" or report.get("exit_code") != 0 or not report.get("checks"):
        return "점검을 통과했다는 보고서가 없음"
    if not model.exists() or hashlib.sha256(model.read_bytes()).hexdigest() != card.get("model_sha256"):
        return "모델 파일이 카드와 다름"
    return None


def main(out, code):
    out = Path(out)
    why = missing(out, int(code))
    if why is None:
        print("점검을 통과한 모델을 남김")
        return 0
    for name in ("model.json", "card.json", "checked.txt"):
        (out / name).unlink(missing_ok=True)
    stage = {"stage_reached": "train", "leak_overlap": None, "mlflow_run_id": None, "reasons": [], **read(out / "stage.json")}
    if not stage.get("exit_code"):
        stage.update(exit_code=HELD, reasons=[*stage["reasons"], why])
    (out / "stage.json").write_text(json.dumps(stage, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"모델을 지움: {why}")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main(*sys.argv[1:]))
