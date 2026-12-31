import sys
from argparse import Namespace
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "judge")]


@pytest.fixture(scope="session")
def trained(tmp_path_factory):
    """가짜 자료로 한 번 학습한 결과: pack·gate·out·code"""
    import judgekit as kit
    import train
    tmp = tmp_path_factory.mktemp("judge")
    pack, dev_sha = kit.write_pack(tmp / "data")
    gate = kit.write_gate(tmp / "gate.yaml", dev_sha)
    args = train.parse(["--data", str(pack), "--out", str(tmp / "out"), "--gate", str(gate), "--git-sha", "abc",
                        "--config", str(kit.write_config(tmp / "config.yaml"))])
    code = train.run(args, kit.FakeEncoder())
    return Namespace(pack=pack, gate=gate, out=tmp / "out", code=code, args=args)


@pytest.fixture
def loader(trained):
    import judgekit as kit
    from app import model
    return lambda: model.load(trained.out, kit.FakeEncoder())
