"""총괄이 방에서 돌리는 scripts/trial_net_check.py 를 가짜 방에서 끝까지 돌려 본다."""
import sys
from pathlib import Path

import pytest
from test_trials import room  # noqa: F401  픽스처

from fogmap_web.integrations import k8s

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
import trial_net_check as check  # noqa: E402


@pytest.mark.parametrize("internet, code", [(0, []), (1, ["돌리는 단계에서 바깥 인터넷 막힘"])])
def test_the_script_walks_the_whole_way(room, monkeypatch, internet, code):  # noqa: F811
    def later(_):  # 시간이 흐르면: 다 깔고 기다리다가, 문이 열리면 끝난다
        for name in room.jobs:
            room.gate.add(name)
            if name in room.maps:
                room.jobs[name] = "done"

    monkeypatch.setattr(check, "bad", [])
    monkeypatch.setattr(check.time, "sleep", later)
    monkeypatch.setattr(check, "kubectl", lambda *_: "")
    monkeypatch.setattr(k8s, "logs", lambda name, box, _: "" if box != "run-pypi" or name not in room.maps else
                        f'six 1.17.0: 설치하고 불러옴\n{{"internet": {internet}, "api": 0, "web": 0, "names": 0}}')
    check.run(blank=False)
    assert check.bad == code
    assert not room.jobs and not room.rules and not room.maps and not room.pods


def test_it_cleans_only_its_own(capsys):
    assert check.main(["--clean", "fogmap-trial-1"]) == 2
