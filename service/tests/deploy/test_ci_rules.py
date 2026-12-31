"""CI 규칙의 약속: 무엇이 언제 돌고, 무엇이 무엇을 막는가 (research R-14, FR-096·097·113·121)."""
import fnmatch
import pathlib
import re

import pytest
import yaml

REPO = pathlib.Path(__file__).resolve().parents[3]
ROOT = yaml.safe_load((REPO / ".gitlab-ci.yml").read_text(encoding="utf-8"))
CI = yaml.safe_load((REPO / "service/deploy/ci/service.gitlab-ci.yml").read_text(encoding="utf-8"))
CHAIN = ["web-check", "web-build", "web-smoke", "web-deploy"]
JUDGE = ["judge-validate", "judge-build", "judge-smoke", "judge-record", "judge-release"]
ENGINE = ["engine-eval", "engine-report"]
CHANGES_SERVER = {"web-deploy", "rollback", "judge-release"}


def job(name):
    """extends 를 펼친 작업. GitLab 처럼 사전은 합치고 나머지는 뒤의 것이 이긴다."""
    own = dict(CI[name])
    parents = own.pop("extends", [])
    out = {}
    for part in [job(p) for p in ([parents] if isinstance(parents, str) else parents)] + [own]:
        for key, value in part.items():
            out[key] = {**out[key], **value} if isinstance(value, dict) and isinstance(out.get(key), dict) else value
    return out


JOBS = {name: job(name) for name in CI if not name.startswith(".")}


def holds(cond, env):
    """$A == "글" / $A == $B / $A =~ /꼴/ / $A 를 && 로 이은 꼴만. 다른 꼴이면 실패."""
    for part in cond.split("&&"):
        if m := re.fullmatch(r"\s*\$(\w+) =~ /(.+)/\s*", part):
            if not re.search(m[2], env.get(m[1]) or ""):
                return False
            continue
        if m := re.fullmatch(r"\s*\$(\w+)\s*", part):
            if not env.get(m[1]):
                return False
            continue
        m = re.fullmatch(r'\s*\$(\w+) == (?:"([^"]*)"|\$(\w+))\s*', part)
        assert m, f"시험이 모르는 규칙 꼴: {part}"
        if env.get(m[1]) != (m[2] if m[2] is not None else env.get(m[3])):
            return False
    return True


def touched(patterns, files):
    return any(fnmatch.fnmatch(f, p.replace("**/*", "*")) for p in patterns for f in files)


def runs(source, branch="main", files=(), **extra):
    env = {"CI_PIPELINE_SOURCE": source, "CI_COMMIT_BRANCH": branch, "CI_DEFAULT_BRANCH": "main", **extra}
    if not any(holds(r["if"], env) for r in ROOT["workflow"]["rules"]):
        return set()
    # GitLab 은 push·병합 요청이 아니면 changes 를 늘 참으로 본다
    any_change = source not in ("push", "merge_request_event")
    return {name for name, j in JOBS.items()
            if any(holds(r["if"], env) and (any_change or "changes" not in r or touched(r["changes"], files))
                   for r in j["rules"])}


VERSION = "service/deploy/web/VERSION"
BASE = "service/deploy/base/VERSION"


@pytest.mark.parametrize("event, want", [
    (dict(source="push", files=[VERSION]), set(CHAIN)),
    (dict(source="push", files=["service/backend/src/fogmap_web/main.py"]), {"web-check"}),
    (dict(source="push", files=["service/deploy/web/Dockerfile", "service/judge/DATA_VERSION"]), {"web-check"}),
    (dict(source="push", files=["service/judge/VERSION"]), {"web-check", *JUDGE}),
    (dict(source="push", files=[BASE]), {"web-check", "base-build"}),
    (dict(source="push", files=["service/deploy/base/Dockerfile", "service/backend/src/fogmap_web/layers/general.json"]), {"web-check"}),
    (dict(source="push", files=[BASE, VERSION]), {*CHAIN, "base-build"}),
    (dict(source="push", branch="feat/x", files=[BASE]), set()),
    (dict(source="push", files=["service/judge/VERSION", VERSION]), {*CHAIN, *JUDGE}),
    (dict(source="push", files=["service/judge/app/main.py"], R5_FAULT="ready_fail"), {"web-check"}),
    (dict(source="merge_request_event", branch=None, files=["service/judge/VERSION"]), {"web-check"}),
    (dict(source="push", branch="feat/x", files=["service/judge/VERSION"]), set()),
    (dict(source="web", R5_FAULT="ready_fail"), set(JUDGE)),
    (dict(source="web", R5_FAULT="first_try_500"), set(JUDGE)),
    (dict(source="web", R5_FAULT="predict_500"), set(JUDGE)),
    (dict(source="web", R5_FAULT="other"), set()),
    (dict(source="web", branch="feat/x", R5_FAULT="ready_fail"), set()),
    (dict(source="web", ROLLBACK="judge"), {"rollback"}),
    (dict(source="push", files=["docs/PROGRESS.md"]), set()),
    (dict(source="push", files=["service/deploy/web/engines.txt"]), {"web-check", *ENGINE}),
    (dict(source="push", branch="feat/x", files=["service/deploy/web/engines.txt"]), set()),
    (dict(source="merge_request_event", branch=None, files=["service/deploy/web/engines.txt"]), {"web-check"}),
    (dict(source="web", ENGINE_EVAL="1"), set(ENGINE)),
    (dict(source="web", branch="feat/x", ENGINE_EVAL="1"), set()),
    (dict(source="push", files=["fogmap/count.py"]), set()),
    (dict(source="merge_request_event", branch=None, files=[VERSION]), {"web-check"}),
    (dict(source="push", branch="feat/x", files=[VERSION]), set()),
    (dict(source="web"), set()),
    (dict(source="web", ROLLBACK="web"), {"rollback"}),
    (dict(source="web", branch="feat/x", ROLLBACK="web"), set()),
    (dict(source="push", files=[VERSION], ROLLBACK="web"), set(CHAIN)),
    (dict(source="web", CHECK="token"), {"token-check"}),
    (dict(source="web", branch="feat/x", CHECK="token"), set()),
    (dict(source="push", files=[VERSION], CHECK="token"), set(CHAIN)),
    (dict(source="schedule", files=[VERSION]), set()),
    (dict(source="api", ROLLBACK="web"), set()),
    # 웹이 부른 것(#582): 다시 학습은 배포를 뺀 넷, 배포는 하나만
    (dict(source="trigger", JUDGE_DATA="0a1b2c3d", JUDGE_NEXT="0.1.10"), set(JUDGE[:4])),
    (dict(source="trigger", JUDGE_DEPLOY="0.1.10"), {"judge-release"}),
    (dict(source="trigger", branch="feat/x", JUDGE_DATA="0a1b2c3d", JUDGE_NEXT="0.1.10"), set()),
    (dict(source="trigger", branch="feat/x", JUDGE_DEPLOY="0.1.10"), set()),
    (dict(source="trigger"), set()),
    (dict(source="trigger", JUDGE_DATA="0a1b2c3d"), set()),
    (dict(source="trigger", JUDGE_DATA="0a1b2c3d; id", JUDGE_NEXT="0.1.10"), set()),
    (dict(source="trigger", JUDGE_DATA="0a1b2c3d", JUDGE_NEXT="0.1.10x"), set()),
    (dict(source="trigger", JUDGE_DEPLOY="latest"), set()),
    (dict(source="trigger", ROLLBACK="web", CHECK="token", R5_FAULT="ready_fail", ENGINE_EVAL="1"), set()),
    (dict(source="web", JUDGE_DATA="0a1b2c3d", JUDGE_NEXT="0.1.10"), set()),
    # 학습 데이터의 표만(#636): 사람이 부른 것에서 그 작업 하나만
    (dict(source="web", JUDGE_TABLE="base"), {"judge-table"}),
    (dict(source="web", JUDGE_TABLE="0a1b2c3d"), {"judge-table"}),
    (dict(source="web", JUDGE_TABLE="0a1b2c3d; id"), set()),
    (dict(source="web", branch="feat/x", JUDGE_TABLE="base"), set()),
    (dict(source="trigger", JUDGE_TABLE="base"), set()),
    (dict(source="push", files=["docs/PROGRESS.md"], JUDGE_DEPLOY="0.1.10"), set()),
])
def test_what_runs_when(event, want):
    assert runs(**event) == want


@pytest.mark.parametrize("name", ["check", "bundle-up"])
def test_root_jobs_stay_out_of_called_pipelines(name):
    """부른 파이프라인에서는 뿌리의 작업이 돌지 않고, 앞에서 돌던 곳에서는 그대로 돈다"""
    def on(source):
        env = {"CI_PIPELINE_SOURCE": source, "CI_COMMIT_BRANCH": "main", "CI_DEFAULT_BRANCH": "main", "JUDGE_DATA": "0a1b2c3d", "JUDGE_NEXT": "0.1.10"}
        found = next((r for r in ROOT[name]["rules"] if holds(r["if"], env)), {"when": "never"})
        return found.get("when") != "never"
    assert not on("trigger") and on("push") and on("web")


def test_root_includes_ours_and_keeps_its_jobs():
    assert ROOT["include"] == [{"local": "service/deploy/ci/service.gitlab-ci.yml"}]
    assert {"check", "bundle-up"} <= set(ROOT)
    assert not set(ROOT) & set(CI), "이름이 겹치면 뿌리의 작업이 바뀐다"
    # 기본 단계(build·test·deploy)를 바꾸면 뿌리 작업의 자리가 없어진다
    assert "stages" not in ROOT and "stages" not in CI


def test_each_step_waits_only_for_the_one_before():
    """배포는 앞의 셋이 모두 성공해야 시작하고, 뿌리의 check·bundle-up 은 기다리지 않는다."""
    needs = {name: j["needs"] for name, j in JOBS.items() if name not in (*JUDGE, *ENGINE)}
    assert needs == {"web-check": [], "base-build": ["web-check"], "web-build": ["web-check"], "web-smoke": ["web-build"],
                     "web-deploy": ["web-smoke"], "rollback": [], "token-check": [], "judge-table": []}
    for name in CHAIN:
        assert not JOBS[name].get("allow_failure"), name
        assert "when" not in JOBS[name], name  # 앞이 실패해도 도는 always 가 아님
        assert all("when" not in r and "allow_failure" not in r for r in JOBS[name]["rules"]), name
    assert {r["when"] for r in JOBS["rollback"]["rules"]} == {"manual"}


def test_judge_chain():
    needs = {name: JOBS[name]["needs"] for name in JUDGE}
    # 장애 연습(수동)에는 web-check 가 없으므로 있으면 기다린다
    assert needs == {"judge-validate": [{"job": "web-check", "optional": True}], "judge-build": ["judge-validate"],
                     "judge-smoke": ["judge-build"], "judge-record": ["judge-validate", "judge-build", "judge-smoke"],
                     "judge-release": [{"job": "judge-smoke", "optional": True}, {"job": "judge-record", "optional": True}]}
    when = {name: {r.get("when") for r in JOBS[name]["rules"]} for name in JUDGE}
    # 떨어진 판도 기록한다. 배포는 통과 10분 뒤 저절로, 장애 연습만 사람이 누른다(결정 068)
    assert when == {"judge-validate": {None}, "judge-build": {None}, "judge-smoke": {None},
                    "judge-record": {"always"}, "judge-release": {"delayed", "manual", None}}
    # 웹의 [배포]가 부른 것은 앞에서 사람이 이미 눌러 바로 돈다
    assert ["JUDGE_DEPLOY" in r["if"] and '"trigger"' in r["if"] for r in JOBS["judge-release"]["rules"] if "when" not in r] == [True]
    for rule in (r for r in JOBS["judge-release"]["rules"] if "when" in r):
        assert (rule["when"] == "delayed") is ('"push"' in rule["if"]) is ("start_in" in rule) and ("R5_FAULT" in rule["if"]) is (rule["when"] == "manual")
    for name in JUDGE:
        assert JOBS[name]["script"] == [f"python3 service/scripts/judge_ci.py {name.partition('-')[2]}"]
        assert not JOBS[name].get("allow_failure") and "services" not in JOBS[name]
        assert JOBS[name]["variables"]["JUDGE_OUT"] == "$CI_PROJECT_DIR/judge-out"
    for name in JUDGE[:4]:
        assert JOBS[name]["artifacts"]["when"] == "always" and "judge-out/" in JOBS[name]["artifacts"]["paths"]
    assert JOBS["judge-build"]["resource_group"] == "judge-build"
    assert JOBS["judge-validate"]["variables"]["GIT_DEPTH"] == JOBS["judge-build"]["variables"]["GIT_DEPTH"] == "0"


def test_judge_names_match_other_files():
    text = (REPO / "service/scripts/judge_ci.py").read_text(encoding="utf-8")
    web = (REPO / "service/deploy/web/k8s/deployment.yaml").read_text(encoding="utf-8")
    secret = re.search(r'(?m)^SECRET = "([^"]+)"', text)[1]
    assert f"name: {secret}, key: FOGMAP_JUDGE_TOKEN" in web  # 웹과 판정 모델이 같은 토큰을 본다
    uri = JOBS["judge-build"]["variables"]["FOGMAP_MLFLOW_URI"]
    assert uri == JOBS["judge-release"]["variables"]["FOGMAP_MLFLOW_URI"] == JOBS["rollback"]["variables"]["FOGMAP_MLFLOW_URI"]
    assert f'value: "{uri}"' in web


def test_server_changes_never_overlap_or_get_cancelled():
    for name, j in JOBS.items():
        assert j["interruptible"] is False, name
        assert (j.get("resource_group") == "my-namespace-deploy") is (name in CHANGES_SERVER), name


def lines(name, part="script"):
    text = "\n".join(JOBS[name].get(part, []))
    return "\n".join(ln for ln in text.splitlines() if not ln.strip().startswith("#"))


def test_check_covers_tests_and_repo_secrets():
    script = JOBS["web-check"]["script"]
    assert script == ["bash service/scripts/check.sh", "bash service/scripts/secret_scan.sh repo"]


def test_jobs_running_the_checks_get_the_whole_history():
    """백엔드 시험은 이 저장소에서 engines.txt 의 옛 커밋을 꺼낸다. 얕게 받으면 러너에 옛 객체가 남아 있을 때만 통과한다."""
    checking = {name for name, j in JOBS.items() if "service/scripts/check.sh" in "\n".join(j.get("script", []))}
    assert "web-check" in checking
    assert {name: JOBS[name].get("variables", {}).get("GIT_DEPTH") for name in checking} == dict.fromkeys(checking, "0")


def test_server_pretest_uses_the_same_image_and_packages():
    """미리 돌리는 시험(pretest.sh)이 GitLab 과 다른 환경이면 한쪽에서만 통과하거나 건너뛴다"""
    pretest = (REPO / "service/scripts/pretest.sh").read_text(encoding="utf-8")

    def packages(text):
        (found,) = re.findall(r"apt-get install -y -qq --no-install-recommends ([a-z0-9 .+-]+)", text)
        return set(found.split())
    assert packages(pretest) == packages(lines("web-check", "before_script")) >= {"git", "libgomp1", "make", "nginx-light"}
    assert re.findall(r"\bpod web ([^\s;)]+)", pretest) == [JOBS["web-check"]["image"]]


def test_image_gets_its_name_only_after_secret_scan():
    """FR-121: 비밀값이 나오면 배포에 쓰는 이름이 붙지 않고, 작업이 실패해 배포도 시작되지 않는다."""
    script = lines("web-build")
    assert script.lstrip().startswith("set -euo pipefail")
    final = 'docker tag "$image:build-$CI_PIPELINE_ID" "$image:$version"'
    build, scan, tag = (script.index(s) for s in ("docker build ", "secret_scan.sh image ", final))
    assert build < scan < tag and script.count(final) == 1
    # 이미 지어 둔 이미지를 다시 쓸 때도 건너뛰지 않는다: 어떤 if 안에도 있지 않다
    depth = 0
    for ln in script[:scan].splitlines():
        depth += bool(re.match(r"\s*if ", ln)) - bool(re.search(r"(^|; )fi$", ln.strip()))
    assert depth == 0
    scan_line = next(ln for ln in script.splitlines() if "secret_scan.sh image" in ln)
    assert "|| " not in scan_line and scan_line.strip().startswith('for image in "$BACK" "$FRONT"; do')
    assert '-t "$image:build-$CI_PIPELINE_ID"' in script and '-t "$image:$version"' not in script


def test_one_build_at_a_time():
    """같은 판 번호를 두 파이프라인이 함께 지으면 시험한 것과 다른 이미지가 나간다."""
    assert JOBS["web-build"]["resource_group"] == "web-build"


def test_build_uses_the_runner_docker_and_commits_only():
    for name in ("web-build", "web-smoke"):
        assert "services" not in JOBS[name], "docker-in-docker 에 지으면 클러스터가 이미지를 못 본다"
        assert "DOCKER_HOST" not in JOBS[name]["variables"]
    assert JOBS["web-build"]["variables"]["GIT_DEPTH"] == "0"  # 엔진의 옛 커밋을 꺼내야 함
    assert "git archive HEAD:service |" in lines("web-build")


def test_public_install_files_are_built_from_tool_code_only():
    """결정 075: 누구나 받는 파일을 짓는 자리에 조사 기록·평가 자료가 든 폴더를 넘기지 않는다."""
    script = lines("web-build")
    assert 'git archive HEAD pyproject.toml fogmap plugin plugin-map | tar -x -C "$engine"' in script
    assert 'build "$FRONT" front.Dockerfile --build-context engine="$engine"' in script
    docker = (REPO / "service/deploy/web/front.Dockerfile").read_text(encoding="utf-8")
    assert docker.index("install_files.py /engine /install") < docker.index("secret_scan.sh files /unpacked") < docker.index("COPY --from=install /install ")


def test_smoke_cleans_up():
    after = lines("web-smoke", "after_script")
    # MariaDB 는 스스로 만든 관리자 비밀번호를 로그에 적는다. 로그를 찍는 줄은 모두 그 줄을 뺀다
    for ln in (after + "\n" + lines("web-smoke")).splitlines():
        if "docker logs" in ln and ("db" in ln.split("docker logs")[0].split() or "for n in db" in ln):
            assert "docker logs --tail 40 \"web-smoke-$CI_JOB_ID-$n\" 2>&1 | grep -vi 'password' ||" in ln
    assert "docker rm -f" in after
    script = lines("web-smoke")
    made = set(re.findall(r"(?m)^\s*(?:box|pod) ([\w-]+)", script)) | {"db", "apply-1", "apply-2"}
    assert made == {"db", "apply-1", "apply-2", "api", "front", "worker", "slow", "slow-front"}
    removed = next(ln for ln in after.splitlines() if "docker rm -f" in ln)
    assert made <= set(removed.split("; do")[0].split())


def test_smoke_runs_what_the_pod_runs():
    """매니페스트의 명령과 다른 것을 띄워 보면 확인이 아니다."""
    pod = yaml.safe_load((REPO / "service/deploy/web/k8s/deployment.yaml").read_text(encoding="utf-8"))["spec"]["template"]["spec"]
    script = lines("web-smoke")
    for c in pod["initContainers"] + pod["containers"]:
        if "command" in c:
            assert f'"$BACK:$version" {" ".join(c["command"])}\n' in script, c["name"]
    # 비밀번호는 값이 아니라 이름으로 넘긴다
    assert "-e FOGMAP_DB_PASSWORD " in script and "-e MARIADB_PASSWORD " in script


def test_kubeconfig_stays_in_server_jobs_and_out_of_logs():
    """CI 파일에는 값도 이름도 적지 않는다. 푸는 일은 scripts/kube_lib.sh 한 곳."""
    text = (REPO / "service/deploy/ci/service.gitlab-ci.yml").read_text(encoding="utf-8")
    assert "KUBECONFIG" not in text
    for path in sorted((REPO / "service/scripts").glob("*.sh")):
        body = path.read_text(encoding="utf-8")
        if path.name in ("kube_lib.sh", "web_deploy.sh", "rollback.sh"):
            assert not re.search(r"set -\w*x|xtrace|CI_DEBUG_TRACE", body), path.name
    assert not re.search(r"set -\w*x|xtrace|CI_DEBUG_TRACE", text)
    for name in CHANGES_SERVER:
        assert set(JOBS[name]["artifacts"]["paths"]) <= {"web-deploy/", "judge-out/"}


def test_scripts_do_the_server_work():
    assert JOBS["web-deploy"]["script"] == ["bash service/scripts/web_deploy.sh deploy"]
    assert JOBS["rollback"]["script"] == ["bash service/scripts/rollback.sh"]


def test_token_check_only_reads():
    j = JOBS["token-check"]
    assert j["script"] == ["python3 service/scripts/pipeline_api.py current"]
    assert "resource_group" not in j and "before_script" not in j
    # 어느 작업도 이것을 기다리지 않는다
    assert all("token-check" not in other["needs"] for other in JOBS.values())


def test_wait_has_one_source():
    """기다리는 시간은 운영 설정이 정한다. GitLab 의 start_in 은 그 시작값이자 가장 짧은 값과 같고, 가장 긴 값도 작업 시간 안에 든다."""
    seed = (REPO / "service/db/migrations/0015_promote_wait.sql").read_text(encoding="utf-8")
    default = re.search(r"'ops\.promote_wait_minutes', '(\d+)'", seed)[1]
    [rule] = [r for r in JOBS["judge-release"]["rules"] if r.get("when") == "delayed"]
    assert rule["start_in"] == f"{default} minutes" == "10 minutes"
    assert JOBS["judge-release"]["timeout"] == "80m"  # 60분까지 기다리고 배포 20분


def test_engine_eval_costs_money_only_when_pressed():
    """언어 모델 값이 드는 단계는 사람이 누르고, 누르지 않아도 다른 작업을 막지 않는다. 보고는 그 뒤에 저절로."""
    assert all((r["when"], r["allow_failure"]) == ("manual", True) for r in JOBS["engine-eval"]["rules"])
    assert all("when" not in r for r in JOBS["engine-report"]["rules"]) and JOBS["engine-report"]["needs"] == ["engine-eval"]
    steps = [s.rpartition(" ")[2] for name in ENGINE for s in JOBS[name]["script"]]
    assert steps == ["plan", "run", "score", "report"]
    # 정답이 든 과제 폴더와 꺼낸 코드는 남기지 않는다
    assert JOBS["engine-eval"]["artifacts"]["paths"] == ["engine-out/*.json"]
