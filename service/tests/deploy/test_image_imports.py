"""이미지와 같은 설치에서 모든 모듈이 불러와지는지. 시험 도구(dev 묶음)에 딸려 온 부품은 이미지에 없다.

0.1.15 에서 worker 가 packaging 을 못 찾아 뜨지 않았다. 시험하는 곳에는 pytest 가 데려온 것이 있어 다른 시험은 모두 통과했다.
"""
import os
import pathlib
import re
import shlex
import subprocess

SERVICE = pathlib.Path(__file__).resolve().parents[2]
REPO = SERVICE.parent
# 한 프로세스에서 하나씩. 하나가 안 되어도 끝까지 보고 모두 적는다
LOAD = """
import importlib, pathlib, pkgutil, runpy, sys
repo, service = map(pathlib.Path, sys.argv[1:])
sys.path.append(str(repo))  # 이미지에서는 engines/<커밋>
bad, names = [], []
def load(name, do):
    names.append(name)
    try:
        do()
    except BaseException as e:
        bad.append(f"{name}: {type(e).__name__}: {e}")
for top in ("fogmap_web", "fogmap"):
    home = importlib.import_module(top).__path__
    print(top, home[0])
    for m in pkgutil.walk_packages(home, top + ".", onerror=lambda name: None):
        load(m.name, lambda: importlib.import_module(m.name))
load("db/apply.py", lambda: runpy.run_path(str(service / "db" / "apply.py"), run_name="apply"))
print("\\n".join(["본 것", *names]))
sys.exit("\\n".join(["불러오지 못함", *bad]) if bad else 0)
"""


def clean_env(**more):
    drop = ("PYTHONPATH", "VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT")
    return {k: v for k, v in os.environ.items() if k not in drop and not k.startswith("FOGMAP_")} | more


def run(args, cwd, **env):
    return subprocess.run(args, cwd=cwd, env=clean_env(**env), capture_output=True, text=True, encoding="utf-8", timeout=300)


def test_every_module_loads_with_only_what_the_image_has(tmp_path):
    docker = (SERVICE / "deploy" / "web" / "Dockerfile").read_text(encoding="utf-8")
    installs = [shlex.split(line) for line in re.findall(r"^RUN (uv sync .+)$", docker, re.M)]
    assert installs and all("--no-dev" in i for i in installs)
    venv = tmp_path / "venv"
    for args in installs:
        done = run(args, SERVICE, UV_PROJECT_ENVIRONMENT=str(venv))
        assert done.returncode == 0, done.stderr
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    # 빈 폴더에서 -I 로. 저장소의 소스가 아니라 깔린 것을 본다
    got = run([str(python), "-I", "-X", "utf8", "-c", LOAD, str(REPO), str(SERVICE)], tmp_path)
    assert got.returncode == 0, got.stderr
    seen = got.stdout.split("본 것\n")[1].split()
    assert {"fogmap_web.main", "fogmap_web.worker.__main__", "fogmap_web.mcp.server", "fogmap_web.layers.fit", "fogmap.resolve", "db/apply.py"} <= set(seen)
    assert str(venv) in got.stdout.splitlines()[0]


def test_fit_loads_with_only_pip():
    """fit.py 는 빈 파이썬 이미지에서도 돈다(범용 이미지가 서버에 없을 때의 체험). 거기에는 pip 만 있다."""
    fit = SERVICE / "backend" / "src" / "fogmap_web" / "layers" / "fit.py"
    code = "import importlib.util, runpy, sys; assert not importlib.util.find_spec('packaging'); runpy.run_path(sys.argv[1], run_name='fit')"
    got = run(["uv", "run", "--isolated", "--no-project", "--python", "3.12", "--with", "pip", "python", "-I", "-X", "utf8", "-c", code, str(fit)], fit.parent)
    assert got.returncode == 0, got.stderr
