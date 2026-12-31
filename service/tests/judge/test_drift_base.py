"""scripts/drift_base.py: 드리프트의 기준을 그 모델 파일로 잰다 (이슈 #635)."""
import importlib.util
import json

import judgekit as kit
import pytest
import train

SPEC = importlib.util.spec_from_file_location("drift_base", kit.JUDGE.parent / "scripts/drift_base.py")
drift_base = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(drift_base)


@pytest.fixture
def one(trained, loader):
    predictor, card = loader()
    pairs = drift_base.pairs_of((trained.pack / "pairs.jsonl").read_bytes(), card)
    return predictor, card, pairs


def test_every_taught_row_gets_one_answer_and_no_exam_is_opened(trained, monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(drift_base, "E5Small", lambda *_, **__: kit.FakeEncoder())
    (tmp_path / "pairs.jsonl").write_bytes((trained.pack / "pairs.jsonl").read_bytes())  # 시험 묶음이 없는 폴더
    drift_base.main(trained.out, tmp_path, "x")
    told = json.loads(capsys.readouterr().out)
    card = json.loads((trained.out / "card.json").read_text(encoding="utf-8"))
    assert (told["model_version"], told["data_hash"]) == (card["model_version"], card["data_hash"])
    assert told["use"] + told["unclear"] + told["irrelevant"] == 96 and told["unsure"] <= told["unclear"]  # 48편 × 쓴 것 하나와 모르는 것 하나. fit_alt 는 가르치지 않음


def test_a_study_does_not_see_its_own_record(one):
    """후보 이름이 논문마다 달라, 자기 기록만 가리면 쓴 연구가 없는 것과 같다. 기록이 보이면 답이 달라진다."""
    predictor, _, pairs = one
    predictor.params["w"] = predictor.params["w"] * 0 + 0.1  # 가짜 자료에서는 쓴 기록이 늘 없어 그 계수가 0 이다. 모든 칸이 답에 닿게
    folds, rows = drift_base.folds_of(pairs, predictor.record), [r for r, _ in train.learned(pairs)]
    used = [r for r in rows if r["label"] == 1]
    got = drift_base.confidences(predictor, used, folds, predictor.encoder)
    blind = [predictor.confidence(r["purpose"], [r["candidate"]], [None])[0]  # 종류를 안 주면 쓴 기록은 '없음'
             for r in used]
    assert got == pytest.approx(blind)
    seen = [predictor.confidence(r["purpose"], [r["candidate"]], [r["kind"]])[0] for r in used]
    assert all(abs(a - b) > 1e-6 for a, b in zip(got, seen, strict=True))


def test_an_earlier_study_of_the_same_fold_is_hidden_too(one):
    """저장소를 함께 쓰는 논문은 한 묶음이다. 학습 때처럼 묶음째 가린다."""
    predictor, _, pairs = one
    predictor.params["w"] = predictor.params["w"] * 0 + 0.1
    folds, used = drift_base.folds_of(pairs, predictor.record), [r for r, y in train.learned(pairs) if y]
    asked = [{**used[n], "candidate": used[0]["candidate"]} for n in (5, 11)]  # 0번 연구(묶음 0, 2010년)가 쓴 것을 묶음 0 과 1 의 뒤 연구가 물음
    same, other = drift_base.confidences(predictor, asked, folds, predictor.encoder)
    blind = [predictor.confidence(r["purpose"], [r["candidate"]], [None])[0] for r in asked]
    assert same == pytest.approx(blind[0]) and abs(other - blind[1]) > 1e-6


def test_another_models_data_is_refused(one):
    predictor, card, pairs = one
    with pytest.raises(SystemExit):
        drift_base.pairs_of(b"{}\n", card)
    with pytest.raises(SystemExit):  # 연구 하나가 빠져 묶음의 차례가 밀림
        drift_base.folds_of(pairs[3:], predictor.record)
