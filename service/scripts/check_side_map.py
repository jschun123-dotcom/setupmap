"""지은 스킬 묶음만으로 옆 지도판이 붙는지 (이슈 #573). 저장소의 폴더가 아니라 임시 폴더에 푼 묶음을 본다.

사용: python service/scripts/check_side_map.py <스킬 묶음 zip>        Claude Code(claude)가 있어야 한다. 언어 모델은 부르지 않는다
서버 전체 시험의 파드에는 claude 가 없어 이 PC 에서 돌린다. 파드에서는 tests/test_install_files.py 가 묶음에 든 파일이 plugin-map/ 과 같은지 본다.
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

TEST = pathlib.Path(__file__).resolve().parents[2] / "plugin-map/hooks/map.test.tsx"


def main(pack):
    claude = shutil.which("claude")
    if not claude:
        sys.exit("claude 가 없어 보지 못함")
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(pack) as z:
            z.extractall(tmp)
        shutil.copy(TEST, pathlib.Path(tmp, "hooks"))  # 시험은 묶음에 들어 있지 않다
        for what in ("validate", "test"):
            subprocess.run([claude, "plugin", what, tmp], check=True, cwd=tmp)


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except subprocess.CalledProcessError as e:
        sys.exit(e.returncode)
