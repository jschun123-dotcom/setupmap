"""방에 내리는 명령은 worker 만, 셋만 (결정 056, FR-063·096·121)."""
import ast
import subprocess
import sys
from pathlib import Path

import fogmap_web

SRC = Path(fogmap_web.__file__).parent


def importers(name: str) -> set[str]:
    found = set()
    for p in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, (ast.Import, ast.ImportFrom)) else []
            if isinstance(node, ast.ImportFrom):
                names += [f"{node.module or ''}.{a}" for a in names] + [node.module or ""]
            if any(n.split(".")[-1] == name for n in names):
                found.add(p.relative_to(SRC).as_posix())
    return found


def test_only_the_worker_imports_it():
    assert importers("k8s") and all(p.startswith("worker/") for p in importers("k8s"))


def test_the_web_process_never_loads_it():
    code = "import sys, fogmap_web.main; sys.exit(any(m.endswith('.k8s') for m in sys.modules))"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


def test_only_these_change_the_room():
    """바꾸는 요청(POST·PATCH·DELETE)을 보내는 함수. 셋은 결정 056, 네트워크 규칙 둘은 결정 071."""
    tree = ast.parse((SRC / "integrations/k8s.py").read_text(encoding="utf-8"))
    changing = {f.name for f in ast.walk(tree) if isinstance(f, ast.FunctionDef) for c in ast.walk(f)
                if isinstance(c, ast.Constant) and c.value in ("POST", "PATCH", "PUT", "DELETE")}
    assert changing == {"create_job", "delete_job", "rollback_judge", "create_policy", "close_and_go"}


def test_no_other_file_talks_to_the_room():
    words = ("kubernetes.default", "serviceaccount", "kubectl")
    bad = [p.relative_to(SRC).as_posix() for p in SRC.rglob("*.py")
           if p.name not in ("k8s.py", "rollback.py") and any(w in p.read_text(encoding="utf-8") for w in words)]
    assert bad == []
