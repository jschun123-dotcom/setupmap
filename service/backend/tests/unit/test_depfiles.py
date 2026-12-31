"""의존성 파일 읽기 (점검 26·30번). 기대값은 파일마다 손으로 적은 것."""
import pytest

from fogmap_web.integrations.sources.depfiles import MAX_TEXT, parse


@pytest.mark.parametrize("name, text, languages, packages", [
    ("requirements.txt", "# 메모\nnumpy>=2\n-r other.txt\npandas[excel]==3.1 ; python_version>'3'\ngit+https://x.example/a.git\nfoo @ https://x.example/f.whl\n\nnumpy\n",
     ["Python"], ["numpy", "pandas"]),
    ("pyproject.toml", '[project]\nrequires-python = ">=3.12,<3.13"\ndependencies = ["fastapi>=0.1", "torch"]\n', ["Python 3.12"], ["fastapi", "torch"]),
    ("pyproject.toml", '[tool.poetry.dependencies]\npython = "^3.11"\ndjango = "^5"\n', ["Python 3.11"], ["django"]),
    ("environment.yml", "dependencies:\n  - python=3.10\n  - astropy\n  - pip\n  - pip:\n    - corner==2\n", ["Python 3.10"], ["astropy", "corner"]),
    ("Pipfile", '[packages]\nflask = "*"\n[requires]\npython_version = "3.12"\n', ["Python 3.12"], ["flask"]),
    ("setup.cfg", "[options]\npython_requires = >=3.9\ninstall_requires =\n    scipy>1\n    tqdm\nzip_safe = no\n", ["Python 3.9"], ["scipy", "tqdm"]),
    ("package.json", '{"dependencies": {"react": "19", "@angular/core": "1"}, "devDependencies": {"typescript": "5", "vite": "8"}}', ["TypeScript"], ["react", "@angular/core"]),
    ("package.json", '{"name": "x"}', ["JavaScript"], []), ("go.mod", "module x", ["Go"], [])])
def test_each_kind_of_file(name, text, languages, packages):
    got = parse({name: text})
    assert (got.languages, got.packages, got.read, got.broken) == (languages, packages, [name], [])


def test_together():
    got = parse({"requirements.txt": "fastapi\nnumpy", "pyproject.toml": '[project]\nrequires-python=">=3.12"\ndependencies=["numpy"]',
                 "package.json": '{"dependencies": {"next": "1", "react": "1"}}', "README.md": "읽지 않음"})
    assert got.languages == ["Python 3.12", "JavaScript"] and got.packages == ["numpy", "fastapi", "next", "react"]
    assert got.frameworks == ["FastAPI", "Next.js", "React"]


@pytest.mark.parametrize("name, text", [("package.json", "{"), ("package.json", "[]"), ("pyproject.toml", "= ="), ("environment.yml", "a: [")])
def test_broken_file_is_named_not_raised(name, text):
    got = parse({name: text, "go.mod": ""})
    assert got.broken == [name] and got.languages == ["Go"] and MAX_TEXT == 200_000
