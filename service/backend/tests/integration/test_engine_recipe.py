"""조사 엔진 판을 바꾸면 조사 방법이 함께 바뀐다 (결정 067)."""
import hashlib
import io
import shutil
import subprocess
import tarfile
import tomllib

import pytest
from research_kit import FULL, one, rows, run

from fogmap_web.integrations import engine_home, engine_recipe
from fogmap_web.integrations.llm import provider
from fogmap_web.integrations.llm.fake import FakeProvider
from fogmap_web.modules.m02_cases import clarify
from fogmap_web.modules.m03_scope import draft, field_places
from fogmap_web.modules.m15_release import engine
from fogmap_web.worker import research_loop

# 이 파일이 생기기 전의 판이 쓰는 값. 고치면 관문을 거치지 않고 옛 판의 조사 방법이 바뀐다. 고칠 것은 fogmap/recipe.toml 이다
BASE_SHA = "af7d414a18aa4676440e8b84b9c2ddda41a0f30aaf17cb3521c03b6997441fea"


def test_old_versions_keep_what_they_had():
    assert hashlib.sha256(engine_recipe.BASE.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == BASE_SHA


def test_repository_recipe_is_valid():
    got = engine_recipe.of_label("sd@repo")
    assert got.open_per_slot and "aliases" in got.prompts.search


def test_every_material_we_send_is_explained_in_the_recipe():
    """지시문을 고칠 자리는 엔진 판의 파일 하나다. 웹이 새 자료를 보내기 시작하면 여기에도 그 뜻이 있어야 한다."""
    prompts = engine_recipe.of_label("sd@repo").prompts
    assert "examples" in prompts.clarify
    assert [k for k in ("slots", "known_places", "field_places", "examples") if k not in prompts.scope] == []


@pytest.fixture
def engines(tmp_path, monkeypatch):
    """이미지의 /app/engines 처럼 판마다 폴더 하나. 옛 판에는 recipe.toml 이 없다."""
    def pack(commit, change=None):
        home = tmp_path / commit
        shutil.copytree(engine_home.REPO / "fogmap", home / "fogmap", ignore=shutil.ignore_patterns("__pycache__"))
        recipe = home / "fogmap" / "recipe.toml"
        recipe.write_text(change(recipe.read_text(encoding="utf-8")), encoding="utf-8") if change else recipe.unlink()
    monkeypatch.setattr(engine_home, "HOME", tmp_path)
    return pack


def champion(db, number, label):
    with db.tx() as t:
        t.insert("engine_version", engine_version_id=number, kind="engine", version_label=label, status="promoted", created_at=db.now())
        t.run("UPDATE champion SET engine_version_id = %s WHERE kind = 'engine'", number)


def go(me, limit=None):
    n = me.post("/cases", {**FULL, "research_mode": "all"}).json()["case_id"]
    items = me.get(f"/cases/{n}/scope").json()["items"]
    me.patch(f"/cases/{n}/scope", {"items": [{"item_no": i["item_no"], "included": i is items[8]} for i in items]})
    assert me.post(f"/cases/{n}/scope/approve").status_code == 200
    return n


def test_case_follows_its_own_version(me, web, db, engines, monkeypatch):
    engines("old")
    engines("new", lambda t: t.replace("open_per_slot = 4", "open_per_slot = 1").replace("judge = '''\n", "judge = '''\n새 판의 지시문\n"))
    seen, real = [], FakeProvider._complete

    def watch(self, task, system, *rest):
        seen.append((task, system))
        return real(self, task, system, *rest)
    monkeypatch.setattr(FakeProvider, "_complete", watch)
    champion(db, 70, "sd@old")
    before = go(me)
    champion(db, 71, "sd@new")  # 진행 중인 조사는 시작한 판으로 끝난다
    after = go(me)
    run(research_loop)

    def opened(n):
        return one(db, "SELECT COUNT(*) FROM research_event WHERE case_id = %s AND event_kind = 'discard' AND reason LIKE %s", n, "%몫 1개%")
    assert opened(before) == 0 < opened(after)
    judged = [s.startswith("새 판의 지시문") for t, s in seen if t == "judge_candidates"]
    assert True in judged and False in judged
    assert {r["status"] for r in rows(db, "SELECT status FROM research_case")} == {"shelf"}


@pytest.mark.parametrize("change", [lambda t: t.replace("open_per_slot", "open_per_slots"), lambda t: t.replace("max_questions = 5", "max_questions = 9"),
                                    lambda t: t + "\n["])
def test_broken_recipe_is_refused(engines, change):
    engines("bad", change)
    with pytest.raises(engine_recipe.BadRecipe):
        engine_recipe.of_label("sd@bad")


SMALL = engine_recipe.SMALL.read_text(encoding="utf-8")


@pytest.mark.parametrize("change", [
                                    lambda t: t.replace('question = "누가 쓰나요?"', 'question = "지금 가진 것이 있나요?"'),
                                    lambda t: t.replace('field = "have"', 'field = "who_where"'),
                                    lambda t: t.split("[[split.cards]]")[0]])
def test_broken_split_of_a_version_is_refused(engines, change):
    engines("bad", lambda t: t + change(SMALL))
    with pytest.raises(engine_recipe.BadRecipe):
        engine_recipe.of_label("sd@bad")


def test_split_comes_from_the_web_unless_the_version_has_its_own(engines):
    """지시문은 판의 것, 작은 모델에게 묻는 법은 웹의 것. 판이 제 것을 가지면 그것이 앞선다."""
    engines("old")
    engines("own", lambda t: t + SMALL.replace("per_slot = 3", "per_slot = 2"))
    old, own = engine_recipe.of_label("sd@old"), engine_recipe.of_label("sd@own")
    assert old.split == engine_recipe.Split.model_validate(tomllib.loads(SMALL)["split"]) and old.split.clarify_pick and old.split.scope_pick
    assert own.split.per_slot == 2 < old.split.per_slot
    assert old.prompts == engine_recipe.Recipe.model_validate(tomllib.loads(engine_recipe.BASE.read_text(encoding="utf-8"))).prompts


def test_the_image_as_it_ships_turns_these_on(tmp_path, monkeypatch):
    """engines.txt 의 판들만 든 이미지에서, 처음부터 쓰던 판으로도 작은 모델의 새 길과 새 볼 곳이 켜진다."""
    root, listed = engine_home.REPO, engine.packed_lines("engines.txt")
    for commit in listed:
        done = subprocess.run(["git", "archive", commit, "fogmap"], cwd=root, capture_output=True, check=True)
        with tarfile.open(fileobj=io.BytesIO(done.stdout)) as tar:
            tar.extractall(tmp_path / commit, filter="data")
    monkeypatch.setattr(engine_home, "HOME", tmp_path)
    monkeypatch.setattr(engine_home, "LISTED", root / "service/deploy/web/engines.txt")
    monkeypatch.setenv("FOGMAP_LLM_SPLIT", "on")
    first = engine_recipe.of_label(f"sd@{listed[0]}")
    seen, real = [], FakeProvider._complete
    monkeypatch.setattr(FakeProvider, "_complete", lambda self, task, system, *rest: (seen.append(system), real(self, task, system, *rest))[1])
    got = clarify.plan({"want": "달"}, first)
    slots = [{"slot_id": n, "slot_name": f"자리{n}"} for n in range(1, 13)]
    made = draft.make(first, {"want": "달"}, [], slots)
    assert {q for q, _ in got.questions} <= {c.question for c in first.split.cards} and any(s.startswith(first.split.scope_pick) for s in seen)
    places = field_places.general(set(range(1, 13)))
    assert {i["link_url"] for i in made.items if i["included"]} <= {p["link_url"] for p in places}
    assert all(p["fits"] for p in places) and min(sum(p["slot_id"] == n for p in places) for n in range(1, 13)) >= 3


def test_version_can_name_its_model(monkeypatch):
    for key, value in {"FOGMAP_LLM_PROVIDER": "ollama", "FOGMAP_LLM_MODEL": "set-by-deploy", "FOGMAP_LLM_BASE_URL": "http://x"}.items():
        monkeypatch.setenv(key, value)
    assert provider({"ollama": "by-version"}).model == "by-version"
    assert provider({"claude": "other"}).model == provider().model == "set-by-deploy"
