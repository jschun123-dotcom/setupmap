# 판정 모델의 한 바퀴를 타깃 하나씩으로 적은 것. 셈은 없고, CI가 쓰는 스크립트를 그대로 부른다.
#
#   prepare → train → check → evaluate → register → deploy → verify      되돌리기: rollback
#
# 앞의 넷(make pipeline)은 손으로 다시 해 볼 때 쓴다. 이미지 안과 같은 의존성(requirements-*.txt)이 있는 PY 가 필요하다.
#   글을 벡터로 바꾸는 모델 받기(한 번): python -m app.encoder <폴더>, 그 폴더를 ENCODER 로
#   evaluate 는 떠 있는 후보(URL)를 잰다. 토큰은 환경 변수 FOGMAP_JUDGE_TOKEN 으로만 준다
#   메모리와 이미지 크기를 주지 않으면 '못 잼'이라 통과하지 않는다
# 뒤의 넷은 서버를 바꾸거나 읽는다. CI 작업이 부르는 명령 그대로이고, CI 가 남긴 JUDGE_OUT 폴더와 CI 의 변수가 있어야 돈다.
# check: 과적합과 누수 점검. 누수가 하나라도 걸리면 모델 파일을 지우고 멈춘다. 결과는 JUDGE_OUT/reports 와 학습 기록(MLflow)에 남는다
# CI 는 이미지를 짓는 동안 `make check` 로 train 과 check 를 돌린다(Dockerfile). 나머지 단계를 CI 가 이 파일로 부르지 않는 까닭: ../deploy/judge_releases.md 의 'Makefile'
#
# make 3.81 문법만 쓴다. 명령 줄은 탭으로 시작하고, 변수 줄 끝에는 주석을 달지 않는다(공백이 값에 붙음).

PY ?= python3
JUDGE_OUT ?= judge-out
FOGMAP_TRAIN_DATA_DIR ?= ../data
ENCODER ?= /encoder
URL ?= http://127.0.0.1:8000
# 변화 종류. 첫 판이면 baseline. 짐작하면 현행 판과 견주는 칸을 건너뛰므로 기본값을 두지 않는다
KIND ?=
CHAMPION ?=
# 현행 판이 같은 문제에 매긴 순서. 떠 있는 현행 판에 evaluate.py ranks 를 돌려 만든다
CHAMPION_RANKS ?=
MEMORY_BYTES ?=
IMAGE_BYTES ?=
# verify: 릴리스 이름(R1 같은)과 그 증거 폴더
NAME ?=
EVIDENCE ?=

# 저장소 밖에서 돌리면 빈 글이 되어 뒤 인자가 밀리므로 unknown
GIT_SHA ?= $(shell git rev-parse HEAD 2>/dev/null || echo unknown)
DATA := $(FOGMAP_TRAIN_DATA_DIR)/$(shell cat DATA_VERSION)
# 이름을 하나씩 적는다. wildcard 로 두면 지운 파일이 의존성에서도 사라져 없는 줄 모른다
PACK := $(DATA)/MANIFEST.json $(DATA)/pairs.jsonl $(DATA)/devset.jsonl $(DATA)/exclude_ids.json
READY := $(JUDGE_OUT)/prepare.txt
ENCODED := $(JUDGE_OUT)/encoder.txt
CARD := $(JUDGE_OUT)/card.json
CHECKED := $(JUDGE_OUT)/checked.txt
METRICS := $(JUDGE_OUT)/eval_report.json
# 쓰는 코어(넷). 함께 쓰는 서버(코어 서른)에서 학습과 점검이 CPU 를 모두 써 부하가 200까지 올랐다(이슈 #676). 스레드의 수를 하나하나 줄이지 않고
# 쓸 수 있는 코어를 묶는다: 옛 커밋의 코드로 도는 현행 판, 임베딩의 일꾼, BLAS, LightGBM 이 모두 이 안에서만 돈다. 차례도 남에게 양보한다(nice).
# 여기 둔 까닭: Dockerfile 이나 train.py 를 고치면 코드나 모델의 변화가 되어(change_kind.py) 그것을 배포하기 전에는 [다시 학습]이 거절된다
# 러너가 준 코어의 번호가 0부터가 아닐 수 있어, 지금 허용된 것(taskset 이 "8-11,14"나 "0-10:2" 꼴로 말함)에서 앞의 넷까지 고른다.
# 묶을 수 없으면(taskset 이 없거나 읽지 못함) 시작하지 않는다. 묶지 않고 돌리는 것은 자기 기계에서 일부러 고를 때만: make train CORES=all
CORES ?= 4
PIN = cores=$$(taskset -cp $$$$ 2>/dev/null | sed 's/^[^:]*: *//' | tr ',' '\n' | while IFS=-: read -r from to step; do seq "$$from" "$${step:-1}" "$${to:-$$from}"; done | head -n "$(CORES)" | paste -sd, -); \
	[ -n "$$cores" ] || { echo "멈춤: 쓸 코어를 묶지 못해 시작하지 않음. 자기 기계면 CORES=all" >&2; exit 3; }; taskset -c "$$cores"
CAPPED = $(if $(filter all,$(CORES)),,$(PIN)) nice -n 10
export JUDGE_OUT

.DELETE_ON_ERROR:
.NOTPARALLEL:
.PHONY: pipeline prepare train check evaluate register deploy verify rollback always capped

pipeline: evaluate

prepare: $(READY)
train: $(CARD)
check: $(CHECKED)
evaluate: $(METRICS)

# 자료 파일이 없을 때만 도는 규칙. 규칙이 없으면 make 가 그 자리에서 멈춰 지난번에 통과한 결과가 남는다
$(PACK):
	@rm -f $(READY) $(CARD) $(CHECKED) $(METRICS)
	@echo "멈춤: 자료 파일 $@ 이 없음. 앞의 결과를 지움" >&2; exit 1

# 글을 벡터로 바꾸는 모델의 자리와 내용(파일마다 cksum). 늘 다시 보되 달라졌을 때만 파일을 바꾼다. 그때만 다시 학습하게
$(ENCODED): always
	@mkdir -p $(JUDGE_OUT)
	@{ echo "$(ENCODER)"; find -L "$(ENCODER)" -type f -exec cksum {} + 2>/dev/null | LC_ALL=C sort; } > $@.new
	@if cmp -s $@.new $@; then rm -f $@.new; else mv -f $@.new $@; fi

# 앞 단계를 새로 하면 뒤 단계의 옛 결과를 먼저 치운다. 여기서 떨어졌는데 지난번 관문 결과가 남아 있지 않게
$(READY): prepare_exclude.py gate.yaml DATA_VERSION MANIFEST.json $(PACK)
	@mkdir -p $(JUDGE_OUT)
	@rm -f $(CARD) $(CHECKED) $(METRICS)
	$(PY) prepare_exclude.py $(DATA) > $@ || { code=$$?; cat $@; exit $$code; }
	@cat $@

$(CARD): $(READY) $(ENCODED) train.py model_config.yaml requirements-train.txt SOURCE_COMMIT $(wildcard app/*.py app/*.json)
	@rm -f $(CHECKED) $(METRICS)
	$(CAPPED) $(PY) train.py --data $(DATA) --encoder $(ENCODER) --git-sha $(GIT_SHA) --out $(JUDGE_OUT)

# 통과했을 때만 생기는 표시 파일. 보고서(reports/checks.json)는 떨어져도 남는다
$(CHECKED): $(CARD) check.py checks.yaml evaluate.py gate.yaml
	@rm -f $@ $(METRICS)
	$(CAPPED) $(PY) check.py --data $(DATA) --encoder $(ENCODER) --out $(JUDGE_OUT)
	@echo ok > $@

# 다른 이미지(unseen.Dockerfile, table.Dockerfile)의 무거운 셈도 같은 상한 안에서. 부르는 법: make capped PY=python RUN="python …"
capped:
	@$(CAPPED) $(RUN)

# 관문은 늘 다시 잰다(always). URL, KIND, CHAMPION, 크기가 바뀐 것을 make 는 모르기 때문
always:

# 떨어지면 끝 코드가 0이 아니고 .DELETE_ON_ERROR 가 보고서를 지운다. 까닭은 화면에 남는다
$(METRICS): $(CHECKED) $(CARD) evaluate.py change_kind.py gate.yaml always
	@rm -f $@
	$(PY) evaluate.py --url $(URL) --devset $(DATA)/devset.jsonl --pairs $(DATA)/pairs.jsonl --encoder $(ENCODER) \
		--card $(CARD) --kind "$(KIND)" --out $@ $(if $(CHAMPION),--champion $(CHAMPION)) $(if $(CHAMPION_RANKS),--champion-ranks $(CHAMPION_RANKS)) \
		$(if $(MEMORY_BYTES),--memory-bytes $(MEMORY_BYTES)) $(if $(IMAGE_BYTES),--image-bytes $(IMAGE_BYTES))

# 폴더에 앞 단계의 파일이 없거나 그 결과를 낸 자료 판이 없으면 부르지 않는다(여기서는 아무것도 지우지 않음). 관문 보고서 속 판정은 judge_ci.py 와 서버가 다시 본다
define need
	@for f in $(PACK); do test -s $$f || { echo "멈춤: 자료 파일 $$f 이 없음" >&2; exit 1; }; done
	@for f in $(1); do test -s $(JUDGE_OUT)/$$f || { echo "멈춤: $(JUDGE_OUT)/$$f 이 없음. 앞 단계가 끝나지 않음" >&2; exit 1; }; done
endef

register:
	$(call need,run.json eval_report.json)
	$(PY) ../scripts/judge_ci.py record

deploy:
	$(call need,run.json eval_report.json card.json smoke.json record.json)
	$(PY) ../scripts/judge_ci.py release

verify:
	@test -n "$(NAME)" -a -n "$(EVIDENCE)" || { echo "멈춤: NAME=R1 EVIDENCE=<증거 폴더> 가 있어야 함" >&2; exit 2; }
	$(PY) ../scripts/judge_drill.py check $(NAME) $(EVIDENCE)

rollback:
	$(PY) ../scripts/judge_ci.py rollback
