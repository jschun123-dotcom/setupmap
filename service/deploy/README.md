# 웹 배포

파드 `fogmap-web`은 방 `my-namespace`에 있고, 도메인 https://setupmap.example.com 은 학교 공용 중계(`relay-cli`)와 통로를 거쳐 문 파드 `fogmap-door`로, 거기서 웹으로 이어진다(결정 083).
서버 명령은 로그인 셸에서 돌린다: `ssh my-server 'zsh -l -c "cd ~/my-project && 명령"'`

## 처음 배포해 보는 사람의 순서

먼저 알 것: 우리 저장소의 `service/`가 서버의 `~/my-project`이고, 배포는 수업 GitLab이 한다. GitHub에 병합한 것만으로는 배포되지 않는다.

1. **지금 상태를 본다.** 서버에서 `./check_project.sh status`. 네 줄이 모두 정상이고 판 번호가 보이면 시작해도 된다.
2. **판 번호를 올린다.** `deploy/web/VERSION`의 숫자를 새 번호로 바꾼 커밋을 main에 병합한다. 번호가 그대로면 검사만 돌고 배포는 하지 않는다.
3. **GitLab에 올린다.** main을 수업 GitLab에 push한다. 검사 → 이미지 → 확인 → 배포가 차례로 돌고 13분쯤 걸린다.
4. **확인한다.** https://setupmap.example.com/health 의 `version`이 새 번호이면 끝이다. `web-deploy` 산출물 `probe.json`의 `failed`는 0이어야 한다.
5. **이상하면 되돌린다.** GitLab에서 main으로 수동 파이프라인을 만들고 변수 `ROLLBACK`에 `web`을 넣은 뒤 `rollback` 작업을 누른다. 새 파드가 뜨지 않은 배포는 스스로 앞 판으로 돌아간다.

처음 DB를 쓰는 판이면 아래 "DB 를 쓰는 판을 처음 올리기 전"의 Secret을 먼저 넣는다.
웹을 잠깐 끄고 켤 때는 배포가 아니라 `./check_project.sh stop` · `start`를 쓴다.

## 하는 일 한눈에

| 할 일 | 하는 법 | 확인 |
|---|---|---|
| 배포 | `deploy/web/VERSION`을 올린 커밋을 main에 병합하고 GitLab에 push | `web-deploy` 산출물 `deploy.json`의 `result`가 `deployed`, `probe.json`의 `failed`가 0 |
| 첫 배포 확인 | `bash scripts/web_deploy.sh check` | front 안 `/health` 판이 `deploy/web/VERSION`과 같음 |
| 중계 켜기 | `bash scripts/web_deploy.sh route` | 켜고, 꺼 보고, 다시 켠 채로 끝남. 꺼져 있으면 다음 배포가 시작되지 않음. 학교 도구가 "중계 기동 실패"로 멈추면 같은 중계를 바로 켬(결정 057) |
| 되돌리기 | GitLab에서 main으로 수동 파이프라인, 변수 `ROLLBACK`=`web`, `rollback` 작업 누름 | 판 번호가 앞 값, `probe.json`의 `failed`가 0 |
| 켜기·끄기 | `./check_project.sh start` · `stop` · `restart` · `status` | `status`가 모두 정상이면 끝 코드 0 |
| CI 토큰 확인 | main으로 수동 파이프라인, 변수 `CHECK`=`token` | `token-check` 작업이 "토큰 확인: 200" |

- 서버에서 `kubectl rollout undo`나 `rollout restart`를 직접 돌리지 않는다. 배포와 겹치거나 되돌아갈 기록이 어긋난다.
- 되돌린 뒤 다시 앞으로 갈 때는 `deploy/web/VERSION`을 새 번호로 올린다. 한 번 쓴 번호는 다시 쓰지 못한다.
- 도메인이 닫혀 있으면 되돌리기는 하지만 `rollback` 작업은 실패로 끝난다. `relay-cli status`로 중계를 본다.

## 웹 앞의 문 `fogmap-door` (결정 083)

학교 통로는 파드 하나에 묶이고, 그 파드가 꺼질 때 요청 하나를 잃어야 새 파드로 옮겨 간다(#258). 그래서 판을 바꿔도 꺼지지 않는 작은 nginx에 통로를 묶어 둔다.

- 파일은 `deploy/web/k8s/door.yaml`과 `door-service.yaml`. `web-deploy`가 웹을 바꾸기 전에 세우고, 이미 있으면 그대로 둔다. 웹을 되돌려도 문은 남는다
- **처음 한 번**은 통로가 웹에서 문으로 옮겨 간다. 그 순간 진행 중이던 요청이 끊길 수 있고, 끊기면 `web-deploy`가 실패하고 웹은 앞 판으로 돌아간다. 문은 이미 서 있으므로 작업을 다시 돌리면 된다. 사람이 쓰지 않는 때에 올린다
- 문이 안 뜨거나 통로가 옮겨 오지 않으면 통로를 웹에 되돌리고, 웹은 바꾸지 않은 채 멈춘다
- 문의 설정을 바꾸면 그때도 한 번 끊길 수 있다. ConfigMap 이름 끝의 숫자를 올린다(같은 이름으로 내용만 바꾸면 거절됨)
- 지금 문을 지나는지: `curl -sI https://setupmap.example.com/ | grep -i x-fogmap-door`, `./check_project.sh status`의 중계 줄이 "대상 fogmap-door"
- 문을 떼고 앞의 구조로 돌아가려면(서버 로그인 셸): `kubectl -n my-namespace label service fogmap-web tunnel=on --overwrite && kubectl -n my-namespace delete service fogmap-door`. 다음 `web-deploy`가 다시 세운다
- `fogmap-web` Service를 지우고 다시 만들면 주소가 바뀌므로 문도 다시 띄운다: `kubectl -n my-namespace delete pod -l app=fogmap-door`

## DB 를 쓰는 판을 처음 올리기 전 (I-18)

사람이 방에 넣는 Secret. 값은 어디에도 적지 않고 열쇠 이름만 맞춘다.

| Secret | 열쇠 | 없으면 |
|---|---|---|
| `my-db` | `FOGMAP_DB_HOST` · `FOGMAP_DB_PORT` · `FOGMAP_DB_USER` · `FOGMAP_DB_PASSWORD` · `FOGMAP_DB_NAME` | 새 파드가 뜨지 않고 앞 판으로 되돌아감 |
| `fogmap-web-1` | `FOGMAP_SESSION_SECRET` | 새 파드가 뜨지 않고 앞 판으로 되돌아감 |
| `fogmap-web-1` | `FOGMAP_LLM_API_KEY` | 뜨지만 그 값이 필요한 기능이 거절함 |
| `fogmap-web-1` | `FOGMAP_OLLAMA_KEY` | 뜨지만 수업 Ollama를 고른 단계가 거절함(서버가 401) |
| `fogmap-source-keys` | `FOGMAP_GITHUB_TOKEN` | 뜨고, GitHub를 열쇠 없이 봄(읽기 한 시간 60번, 검색 1분 10번). 공개 저장소 읽기만 되는 열쇠(Q57) |
| `fogmap-source-keys` | `FOGMAP_OPENALEX_KEY` | 뜨고, 논문 목록을 열쇠 없이 봄(하루 검색 100번을 같은 IP가 나눠 써서 자주 막힘). 무료 열쇠는 하루 1,000번 |
| `fogmap-source-keys` | `FOGMAP_EPO_KEY` · `FOGMAP_EPO_SECRET` | 뜨고, 특허는 Europe PMC에서만 찾음(의료·생명 쪽, 2012년까지). 둘 다 있어야 씀(Q55) |
| `fogmap-judge-1` | `FOGMAP_JUDGE_TOKEN` | 웹은 뜨고, 판정 모델 파드는 뜨지 않음 |

```bash
# 열쇠 이름만 보기(값은 나오지 않음)
kubectl -n my-namespace get secret my-db -o go-template='{{range $k, $v := .data}}{{$k}}{{"\n"}}{{end}}'
# 배포 뒤: 토큰은 worker 에만 있어야 함. front·api 는 배포 작업이 스스로 보고, 있으면 되돌린다
kubectl -n my-namespace exec deploy/fogmap-web -c worker -- ls /var/run/secrets/kubernetes.io/serviceaccount
```

- 찾는 곳의 열쇠는 사람이 자기 터미널에서 `bash scripts/put-source-keys.sh`로 넣는다. 묻는 대로 붙여 넣고(화면에 안 보임) 없는 것은 Enter로 건너뛴다. 떠 있는 파드는 다음 배포부터 새 값을 쓴다. 이 Secret은 판과 함께 되돌리지 않는다.
- `my-db`의 열쇠 이름이 다르면 `deploy/web/k8s/deployment.yaml`의 `key:` 다섯 곳을 실제 이름으로 고친다.
- Secret 내용을 바꿀 때는 이름 끝 숫자를 올린 새 Secret을 만들고 배포 파일의 이름을 바꾼다. 같은 이름을 고치면 되돌리기로 돌아오지 않는다.

## 다시 학습 단추의 열쇠 (사람이 한 번, 결정 151)

학습 자료 화면의 [다시 학습]과 [배포]가 GitLab의 판정 모델 작업을 부르는 데 쓴다. **값은 이슈, 대화, 파일에 적지 않는다.** 이 기능이 든 커밋이 GitLab의 main에 있고 서버의 폴더도 그 판일 때 시작한다.

1. **권한 보기**: GitLab에서 `Search or go to`로 프로젝트를 찾아 연 뒤 왼쪽 `Settings` → `CI/CD` → `Variables`의 `Minimum role to use pipeline variables`. `no_one_allowed`면 부를 때 막히므로 `maintainer`로 바꿈. 이미 `maintainer`나 `developer`면 그대로 둠
2. **열쇠 만들기**: 같은 화면의 `Pipeline trigger tokens` → `Add new token` → 설명에 `안개지도 다시 학습` → `Create pipeline trigger token` → 만든 값을 복사. Maintainer나 Owner만 할 수 있음
3. **방에 넣기**: 서버의 자기 터미널에서 `cd ~/my-project && bash scripts/put-retrain-key.sh`. 열쇠 하나만 묻고, 붙여 넣은 값은 화면에 보이지 않음. 끝에 `있음`이면 됨
   - 들어가는 곳: Secret `fogmap-retrain-key`, 이름 `FOGMAP_GITLAB_TRIGGER_TOKEN`. `worker`만 읽음
   - 프로젝트 번호는 배포 파일 `web/k8s/deployment.yaml`에 적혀 있어 넣지 않음. 프로젝트를 옮기면 거기서 고침
4. **다음 웹 배포**: 떠 있는 파드는 새 값을 모름. 웹 판을 올리면 쓰임(담당자)
5. **보기**: 학습 자료 화면의 '5. 다시 학습과 배포'에 '열쇠가 등록되지 않았습니다'가 없으면 됨

열쇠가 새어 나갔으면 2의 화면에서 그 열쇠의 `Revoke trigger`를 누르고 2부터 다시 한다. 이 열쇠로는 배포도 부를 수 있다.
메뉴 이름의 출처: https://docs.gitlab.com/ci/triggers/ , https://docs.gitlab.com/ci/variables/ (2026-12-28 확인). 수업 GitLab의 판에 따라 조금 다를 수 있음

## DB 뷰의 판 번호 (결정 117)

파드가 뜰 때마다 `db/apply.py`가 뷰를 자기 코드의 것으로 다시 만든다. 새 판을 올리는 동안 옛 파드가 다시 뜨면 새 뷰를 옛것으로 덮으므로, DB의 `schema_view_version`에 뷰의 판 번호를 적고 **번호가 낮은 코드는 뷰를 건드리지 않는다.**

- 뷰 파일(`0002_views`, `0005_views`)을 고치면 `db/apply.py`의 `VIEW_VERSION`을 하나 올린다. 올리지 않으면 `tests/db/test_view_version.py`가 실패한다. 뷰를 만드는 파일을 새로 더하면 `VIEW_FILES`에도 넣는다
- 예전 뷰로 되돌릴 때도 번호는 내리지 않고 올린다. 내리면 적용되지 않는다
- 웹을 앞 판으로 되돌려도 뷰는 새것이 남는다. 그래서 뷰를 고칠 때는 앞 판의 코드도 그대로 읽을 수 있게 한다(있던 열의 이름과 뜻을 지킴)
- 뷰에 보류 조건을 더한 뒤 번호를 아는 앞 판으로 되돌리면, 앞 판은 그 조건이 보는 값을 적지 못해 되돌린 동안 들어온 엔진 보고가 모두 보류된다(잘못 올라가지 않는 안전한 쪽)
- 건너뛴 파드의 `db-apply` 기록에는 "뷰는 그대로 둠"이 남는다
- **0.1.25까지의 코드는 이 번호를 모른다.** 이 규칙이 처음 나가는 배포와 0.1.25 이하로 되돌린 동안에는 옛 파드가 여전히 뷰를 덮는다. 새 코드는 승격 직전에 이해 재료의 비율을 표에서 직접 보아 막지만, 옛 코드가 스스로 올리는 것은 막지 못한다. 그래서 그 배포는 승격을 기다리는 엔진 판이 없고 도는 중인 `engine-eval`과 `engine-report`도 없을 때 시작하고(채점이 끝나면 `engine-report`가 저절로 이어져 배포 중에 보고가 들어감), 끝날 때까지 `engine-eval`과 화면의 [승격 진행]을 누르지 않는다
- 0.1.25 이하로 되돌렸다가 다시 올릴 때는 `VIEW_VERSION`이 DB에 적힌 번호 이상인 판으로 올린다. 그때만 새 코드가 뜨면서 뷰를 제 것으로 다시 만든다. 번호가 더 낮은 판을 올리면 건너뛰어 0.1.25 이하의 뷰가 그대로 남고 `restart`로도 풀리지 않는다. 번호가 맞는 판인데 배포가 끝난 뒤 뷰가 옛것으로 남은 것 같으면 `./check_project.sh restart`로 다시 만든다(잠깐 끊김)

## 언어 모델 바꾸기

`deploy/web/k8s/deployment.yaml`의 값만 바꾸고 판 번호를 올린다. 키는 Secret에만 둔다.

| 이름 | 적는 것 |
|---|---|
| `FOGMAP_LLM_PROVIDER` · `FOGMAP_LLM_MODEL` | 모든 단계가 쓰는 하나. `fake` · `claude` · `ollama`와 모델 이름 |
| `FOGMAP_LLM_BASE_URL` | Ollama를 쓸 때의 주소. 서버 안내서 `/path/to/shared/ollama-api-manual.md`의 HTTPS 주소(HTTP 주소는 키가 암호화되지 않음) |
| `FOGMAP_LLM_TASKS` | 단계마다 다르게 할 때만. `단계=제공자:모델`을 쉼표로 이음. 예: `judge_candidates=claude:claude-sonnet-5-6,search_queries=ollama:gemma3:4b` |
| `FOGMAP_LLM_SPLIT` | 일을 잘게 나눠 묻기. 비우면 `ollama`는 나눠 묻고 `claude`는 한 번에 묻는다. `on` · `off`로 바꾼다. 나눠 묻는 지시문은 웹의 `backend/src/fogmap_web/integrations/recipe_small.toml`이고, 엔진 판의 `recipe.toml`에 `[split]`이 있으면 그것이 앞선다 |
| `FOGMAP_LLM_PARALLEL` · `FOGMAP_LLM_SCOPE_SECONDS` | 함께 보내는 수(1, 많아도 4)와, 범위안에서 새로 묻기를 멈추는 초(45). 서비스 앞의 프록시가 100초에 끊어 그 안에서 끝나게 둔다. 바꿀 때만 배포 파일에 줄을 더한다 |
| `FOGMAP_LLM_NUM_CTX` | Ollama가 읽을 길이(토큰, 8192). 이미 올라온 모델이면 이 값 대신 그 길이를 그대로 쓴다. 길이가 다르면 모델이 내렸다 다시 올라가 함께 쓰는 사람이 기다리기 때문 |

수업 서버는 여럿이 함께 쓴다. 파일이 10GB를 넘는 모델(`gemma3:27b`, `glimmer` 등)은 설정해도 부르지 않고, 화면에는 운영자에게 알려 달라는 안내가 나온다. 2026-12-22에 `gemma3:27b`가 긴 길이로 올라가 71GB를 쓰고 서버가 10분 남짓 멈춘 적이 있다.

볼 곳을 정할 때 나눠 묻는 모델은 확인해 둔 목록(`fogmap/places.py`)에서 번호로만 고른다. `recipe_small.toml`의 `scope_pick`을 지우면 새 주소까지 내게 한다. 맞는 곳이 없다고 고른 자리는 주소 없이 두고 조사가 자료원에서 검색한다. 한 번에 묻는 모델(`claude`)은 이것과 상관없다.

되물을 때도 나눠 묻는 모델은 질문을 짓지 않는다. `recipe_small.toml`의 `[[split.cards]]`에 써 둔 쉬운 질문과 보기에서 물을 칸을 셋까지 고르고, 짐작도 보기에서 고르거나 '아직 모름'으로 둔다. 질문을 바꾸려면 그 표를 고쳐 웹 판을 올린다.

나눠 묻기가 나은지는 `scripts/scope_probe.py`로 잰다. 주소가 열리는지만 재므로, 맞는지는 함께 나오는 `<이름>-맞음표.csv`의 '판정' 칸에 사람이 맞음·애매·안 맞음을 적고 `--fit <파일>`로 센다.

되돌릴 수 없는 일의 판단을 진짜 모델로 재려면 `scripts/irreversible_probe.py`를 쓴다. 쓰는 법은 파일 머리말에, 문장 서른은 `eval/probe/irreversible.json`에 있다.

단계 이름: `idea_plan`(되묻기) · `scope_draft`(범위안) · `known_draft`(모델이 아는 것) · `extra_places`(볼 곳 추가) · `search_queries`(검색어) · `compare_list`(비교 목록) · `judge_candidates`(판정) · `concept_cards`(개념 카드) · `method_template`(방법론 틀) · `setup_plan`(셋업 구성) · `first_example`(첫 작업 예제) · `item_needs`(먼저 있어야 하는 것) · `name_gloss`(영어 이름의 우리말 풀이) · `example_facts`(예시 서비스의 사실) · `general_ai`(엔진 채점에서 견줄 일반 AI). 이름이 틀리면 조사를 시작하지 않고 거절한다.

## 올린 뒤 로그인

배포가 끝난 뒤 사람이 서버 로그인 셸에서 친다. 임시 비밀번호는 한 번만 보인다. 잃어버리면 `reset`을 다시 친다. `reset`은 그 계정의 로그인과 토큰을 모두 끊으므로, CI 토큰을 낸 운영자 계정이면 토큰을 새로 내 GitLab 변수에 다시 넣는다.

```bash
run() { kubectl -n my-namespace exec deploy/fogmap-web -c api -- python -m fogmap_web.admin_user "$@"; }
run create --login ops1 --role operator --name 운영자           # 첫 운영자
run reset --user 900000001 --login gaon --by ops1               # 시연 사용자 가온(조사 건 9개)
run reset --user 900000002 --login nuri --by ops1               # 시연 운영자 누리
```

시연 자료는 `db-apply`가 한 번만 넣는다(`FOGMAP_SEED_DEMO`). 자료에는 로그인 정보가 없다.

## 공개 체험 계정 (결정 073)

로그인 화면에 아이디와 비밀번호를 적어 두는 계정 하나. 처음에는 꺼져 있고, 운영자가 한 번 돌리면 켜진다. `ops1` 자리에는 돌리는 운영자의 아이디를 적는다.

```bash
kubectl -n my-namespace exec deploy/fogmap-web -c api -- python -m fogmap_web.guest_user on --by ops1
kubectl -n my-namespace exec deploy/fogmap-web -c api -- python -m fogmap_web.guest_user renew --by ops1   # 비밀번호 새로
kubectl -n my-namespace exec deploy/fogmap-web -c api -- python -m fogmap_web.guest_user off --by ops1     # 끄기
```

한 번에 도는 조사 수(1)와 하루 몫(10)은 운영 콘솔의 설정 값에서 바꾼다. 끄거나 비밀번호를 바꾸면 열려 있던 화면은 다시 로그인해야 한다.

## 조사 엔진 새 판 (결정 067)

조사 방법(지시문, 범위와 거르기 규칙, 읽는 양, 모델)은 `fogmap/recipe.toml`에 있고 엔진 판과 함께 바뀐다. 새 판을 재고 올리는 차례와 준비할 CI 변수는 `service/eval/README.md`에 있다. 언어 모델 값이 드는 `engine-eval`만 사람이 누르고, 보고와 승격은 저절로 이어진다.

## 쓰던 AI에 붙이는 설치 파일 (결정 075)

`web-build`가 웹 판을 지을 때 같은 커밋의 `fogmap/`, `plugin/`, `plugin-map/`으로 함께 지어 화면 이미지에 넣는다. 따로 할 일은 없다. 로그인 없이 받는다.

| 주소 | 무엇 |
|---|---|
| `/install/install.json` | 판, 두 파일의 주소와 sha256. 화면이 이것을 읽어 명령을 만든다 |
| `/install/setupmap.json` | Claude Code가 읽는 목록(이름 `setupmap`). 새로 넣는 사람은 이 주소를 쓴다 |
| `/install/marketplace.json` | 옛 이름 `fogmap`의 목록. 같은 묶음을 가리킨다. **없애거나 안의 이름을 바꾸면 이미 넣은 곳이 새 판을 받지 못하고 꺼진다**(이슈 #671에서 해 봄) |
| `/install/<sha256 앞 12자>/fogmap-<판>-py3-none-any.whl` | 도구. `uvx --from 주소 setupmap-mcp`로 바로 돌아간다. 꾸러미의 이름은 그대로 `fogmap` |
| `/install/<sha256 앞 12자>/setupmap-skill-<판>.zip` | 스킬, 도구, 대화 옆에 뜨는 지도판을 함께 담은 Claude Code 플러그인. `claude --plugin-url 주소` |

- **들어가는 것**은 `scripts/install_files.py`의 목록이 전부다. `fogmap/`에 파일을 더하면 `tests/test_install_files.py`가 멈춰 세운다. 넣을 것이면 그 목록에, 뺄 것이면 `pyproject.toml`의 `wheel-exclude`에 적는다.
- **내용이 바뀌면 주소도 바뀌고 옛 주소는 404가 된다.** 이미 받은 사람은 받아 둔 것으로 계속 쓴다. 새것을 쓰려면 화면에서 줄을 다시 복사해 등록한다.
- **판 번호**를 올릴 때는 `pyproject.toml`의 `version`과 `fogmap/tools_server.py`의 `VERSION`을 함께 고치고, `service/tests/deploy/test_install_build.py`의 `ENGINE`에 새 판의 줄을 더한다. 엔진과 조사 지시가 그대로면(지도판만 바뀐 때 등) 올리지 않는다.
- **지도판**(`plugin-map/`)은 `SIDE_MAP`에 적은 것만 들어간다. 바꾸면 지은 묶음으로 `python service/scripts/check_side_map.py 묶음.zip`을 돌려 본다(Claude Code가 있어야 해 이 PC에서만).
- 이 PC에서 지어 보기: `python service/scripts/install_files.py . 낼폴더`

## 판정 모델 (I-21)

`judge/VERSION`을 올린 커밋을 main에 병합하고 GitLab에 push하면 `judge-validate → build → smoke → record`가 돈다.
관문을 모두 통과하면 운영자에게 알림이 가고, 10분 뒤 `judge-release`가 저절로 배포한다(결정 068). 화면의 판 목록에 올라갈 시각이 보인다.
작업은 시작할 때 관문 보고서와 화면의 상태를 다시 읽고, 멈춤·보류·승인 대기 가운데 하나라도 있으면 올리지 않고 끝난다.

| 할 일 | 하는 법 | 확인 |
|---|---|---|
| 배포 | 아무것도 누르지 않음. 10분 뒤 저절로 | 작업 끝에 "배포 끝". 실패하면 배포·별칭·DB 현행 판을 앞 값으로 되돌림 |
| 배포 막기 | 화면에서 [승격 멈춤] | `judge-release` 기록에 "올리지 않음: 운영자가 멈춤" |
| 바로 배포 | 화면에서 [승격 진행], 이어서 GitLab의 `judge-release`에서 시계를 끄고(Unschedule) 누름 | 위 '배포'와 같음 |
| 되돌릴 수 없는 일이 든 판 | 승인 대기에서 승인 → [승격 진행] → `judge-release` 다시 돌림 | 위 '배포'와 같음. 저절로 올라가지 않음 |
| 기다리는 시간 바꾸기 | 화면의 운영 설정 '저절로 승격'(10~60분, 비우면 저절로 올리지 않음) | 판 목록의 시각이 바뀜 |
| 되돌리기 | main으로 수동 파이프라인, 변수 `ROLLBACK`=`judge`, `rollback` 작업 누름 | 작업 끝에 "되돌리기 끝". 화면의 [직접 되돌리기]나 감시 알림이 있어야 시작됨 |
| 장애 연습 | 새 `judge/VERSION`과 `judge/RELEASE`(R5a, R5b)를 `[skip ci]`로 올리고 수동 파이프라인, 변수 `R5_FAULT`=`ready_fail` · `first_try_500` · `predict_500` 가운데 하나 | [승격 진행] 뒤 `judge-release`까지 누름(장애 연습은 저절로 올라가지 않음) |

R1~R5를 올리고 되돌리는 순서, 자료 폴더 준비, 증거 남기기는 [judge_releases.md](judge_releases.md).

첫 판을 올리기 전에 있어야 하는 것

- CI 변수 `FOGMAP_CI_TOKEN`, `FOGMAP_TRAIN_DATA_DIR`(러너 서버의 자료 폴더. 그 아래에 판 폴더 `<해시 8자>`)
- Secret `fogmap-judge-1`(위 표)
- 학습 기록 서버. 러너와 파드가 `host.docker.internal`이라는 이름으로 부르므로 그 이름을 허락해야 한다. 안 하면 403으로 막힌다(3.19.0에서 확인)

```bash
mlflow server --host 127.0.0.1 --port 5000 --allowed-hosts 'host.docker.internal:*,127.0.0.1:*,localhost:*' \
  --backend-store-uri sqlite:///mlflow.db --artifacts-destination ./artifacts
# worker 에서 닿는지
kubectl -n my-namespace exec deploy/fogmap-web -c worker -- python -c \
  "import urllib.request as u; print(u.urlopen('http://host.docker.internal:5000/api/2.0/mlflow/experiments/get?experiment_id=0', timeout=10).status)"
```

## 결과 기록

첫 배포, 교체, 되돌리기를 서버에서 돌린 결과는 아직 없음(I-04 · I-05 · I-06).

## 범용 셋업 이미지

체험은 `my-namespace/fogmap-base:<판>` 에서 시작한다(결정 066). 이 이미지는 서버에만 있고 창고에는 없다.

1. **무엇을 넣을지 고친다.** `backend/src/fogmap_web/layers/general.json` 의 `packages` 를 고치고 `uv run python scripts/layers.py lock general` 로 판과 해시를 고정한다. 이어서 `lock domains/space` 도 돌린다.
2. **판 번호를 올린다.** 그 파일의 `version` 과 `deploy/base/VERSION` 을 같은 새 번호로 바꿔 main에 병합한다. 병합하면 `base-build` 가 짓고, 띄워 보고, 비밀값을 본 뒤 이름을 붙인다.
3. **웹 판도 올린다.** 웹 이미지가 새 `general.json` 을 가져야 새 범용 이미지에서 시작한다. `base-build` 가 먼저 끝나야 한다. 아직 없으면 체험은 빈 파이썬에서 시작하고 결과에 그렇게 적힌다.
4. **시간을 잰다.** 서버에서 `bash scripts/time_layers.sh`. 1~3분.

## 평가 때만 막는 주소 (이슈 #467)

웹의 조사를 평가에 쓸 때 정답 프로젝트를 `FOGMAP_BLOCK_URLS` 에 넣으면, 받기와 검색 결과, 먼저 읽어 둔 기록, 근거의 수와 가까운 곳에서 모두 빠진다. 비어 있으면 지금과 같다.

- 쉼표나 빈칸으로 잇는다. 적은 주소와 그 아래를 막고, 사이트 이름만 적으면 그 아래 이름까지 막는다. 예(지어낸 것): `github.com/demo/moon-pot, pypi.org/project/moon-pot, moonpot.example.org`
- `..` 이나 퍼센트로 돌려 적은 주소와 옮겨지는 주소도 푼 뒤에 견준다.
- 받아 둔 화면은 거쳐 온 주소까지 견준다. 앞 조사에서 고른 볼 곳과 조직 서가의 부품도 막은 곳이면 새 조사로 가져오지 않는다.
- 목록이 있으면 7일 안에 읽어 둔 저장소 기록을 다시 쓰지 않고 새로 읽는다. 저장소마다 화면 주소를 한 번 물어 이름이 바뀌었는지 보고, 확인하지 못하면 읽지 않는다. 그만큼 조사가 느리다.
- 저장소는 첫 화면의 주소로 적는다. API, raw, 묶음 파일의 주소는 함께 막힌다. 논문은 arXiv 나 DOI 와 함께 `openalex.org/W…` 도 적는다. 서로 잇지 못한다.
- api 와 worker 에 같은 값을 넣고 다시 띄운다. 막은 뒤에 시작한 조사만 쓴다. 앞서 끝난 조사의 수와 가까운 곳은 목록을 바꿔도 그대로다.
- 셋업 안내 글과 반영지침 맨 위의 '이미 있는 비슷한 프로젝트'에도 나오지 않는다. 읽은 저장소의 기록에서 막은 꾸러미와 링크를 적을 때 빼고, 읽지 못한 저장소는 이름 없이 수만 적는다.
- 목록은 정답이다. `deployment.yaml` 에 적어 올리지 않고 따로 띄운 평가용 환경에만 넣는다. 읽을 수 없는 줄이 있으면 몇 번째인지만 알리고 멈춘다.

막지 못하는 것
- 이름이 바뀐 저장소의 옛 이름을 언어 모델의 답이나 꾸러미의 정보가 댄 때. 옛 주소와 꾸러미 주소도 목록에 적는다
- 다른 꾸러미가 끌어오는 정답 꾸러미의 크기를 PyPI 에 묻는 것. 합한 크기에만 들고 이름은 적지 않는다
- 적지 않은 복제 저장소와 베낀 글, 이름이 다른 npm 꾸러미
- 다른 프로젝트의 글이나 언어 모델의 답 속에 이름만 적힌 것. 비교 목록과 초안의 이름은 막은 저장소나 꾸러미와 같을 때만 뺀다
- 다른 저장소 한 곳만 쓰는 정답 꾸러미의 이름. 두 곳 이상이 써야 PyPI 에 물어 누구의 것인지 안다. 맨 위 칸의 '쓴 것'에 이름이 나올 수 있어 꾸러미 주소도 목록에 적는다
- 로그의 꾸러미 이름. 다른 저장소가 정답 꾸러미를 쓰면 그 저장소가 막은 곳인지 PyPI 에 묻는 주소가 로그에 남는다. 꾸러미 주소도 적어 두면 묻지 않는다

## 체험 화면 열기 (결정 075의 1)

`FOGMAP_TRIAL_VIEW` 가 `"on"` 이면 체험이 만든 그림과 HTML 을 [열어 보기]로 연다. 처음에는 비어 있다. 시험과 남은 구멍은 `docs/research/체험_브라우저로_열기_시험_2026-12-23.md`.

켜는 차례
1. 남은 구멍(WebRTC)을 받아들일지 정한다.
2. `web/k8s/deployment.yaml` 의 값을 `"on"` 으로 바꿔 올린다. api 와 worker 가 같은 줄을 쓴다. 도는 체험이 없을 때 한다. 켜기 전에 뜬 체험은 규칙이 달라 만료 때까지 멈춰 있을 수 있다.
3. 새 셋업으로 체험을 띄운다. 앞서 써 둔 예제는 화면을 만들지 않는다.

켠 뒤 방에서 볼 것. 하나라도 다르면 값을 비워 다시 올린다
- 체험의 네트워크 규칙에 들어오는 길이 `app: fogmap-web` 의 8600 하나뿐이고, 나가는 길은 전처럼 모두 막힘
- 웹 파드에서는 체험 파드 8600 에 이어지고, 방의 다른 파드에서는 이어지지 않음
- https 주소에서 [열어 보기]로 화면이 뜸. 사파리에서도 한 번
- 다른 계정으로 같은 주소를 열면 404
- 끝낸 뒤 화면이 닫히고 남은 자원 0
- [체험 실행]부터 화면이 뜰 때까지 걸린 시간(`trial_run.browser_opened_at`)
