"""고른 것을 환경 묶음으로 만들고 검사한다(설계 SD_01 P7, SD_03 7절 C 환경 묶음, UC09·UC10).

    python -m fogmap.bundle check 기록.jsonl 묶음정의.json [묶음폴더/] [--docker] [--repo 저장소]
    python -m fogmap.bundle build 기록.jsonl 묶음정의.json 묶음폴더/ [--at 2026-12-16T09:00] [--repo 저장소]
    (조사 기록이 여럿인 묶음: 두 명령 모두 --record 기록2.jsonl 을 기록마다 더함)

끝 코드: 0 통과(경고는 있을 수 있음), 1 거부, 2 파일을 열 수 없음

묶음 정의(JSON). 이름은 SD_03의 bundle·bundle_component 표를 따름
    {"bundle": "묶음 이름", "version": 1, "project": "프로젝트", "run": "조사 기록의 run 이름",
     "components": [
       {"name": "구성 이름", "kind": "tool", "form": "data_script",
        "pick": {"seq": 21, "item": 7},
        "source": {"url": "https://...", "grade": "official"},
        "run": {"service": "space-data", "image": "ghcr.io/org/name:1.2.0", "command": ["python", "get.py"],
                "ports": ["8080:8080"], "env": ["NASA_API_KEY"], "profile": "space"},
        "use": "가이드에 적을 쓰는 법"},
       {"name": "조사 스킬", "kind": "general_skill", "repo_path": "skills/fogmap-research",
        "source": {"grade": "unverified"}}]}
- kind: tool(고른 도구) | general_skill(범용 스킬) | domain_pack(분야 부품). guide는 이 명령이 만듦
- form: tool일 때 mcp_server | skill | data_script | app
- pick: 그 조사 기록의 고름 사건 seq와 그 사건의 항목 번호 item. 모든 구성에 꼭 있어야 함(아래 면제만 빼고)
- repo_path(고름 면제): 이 저장소가 가진 것만. general_skill은 skills/<폴더>(SKILL.md가 있는 폴더),
  domain_pack은 docs/research/분야부품_*.md. 그 파일을 묶음 폴더 files/ 아래에 그대로 넣는다.
  가는 길과 폴더 안의 링크(심볼릭 링크·정션)는 거부, 파일마다 실제 경로가 그 폴더 안인 UTF-8 글이어야 함.
  스킬 폴더에서 복사하는 파일은 받는 종류(확장자)만: 글·문서 .md .txt .rst, 자료 .json .jsonl .yaml .yml .toml
  .csv .tsv, 스크립트 .py .sh .ps1 .js .mjs .ts .sql, 화면 .html .css. 점으로 시작하는 파일·폴더와 이 목록에
  없는 파일(.env, .pgpass, .netrc, id_rsa, .pem, 확장자 없는 파일 등)은 복사하지 않고 뺀 것을 경고로 알림
  이런 구성은 run(이미지·명령·포트)을 가질 수 없다. 스스로 적은 kind만으로는 면제하지 않는다
- source.grade: official | community | unverified (UC09 E2: 확인 못 하면 unverified). 컨테이너(run)가 있으면 url 필수
- run: 컨테이너로 띄우는 것만. 없으면 컴포즈 파일에 들어가지 않고 가이드에만 나옴
- env: 필요한 설정 이름만. 값은 정의·컴포즈·가이드 어디에도 쓰지 않음(.env.example은 이름=빈칸)

형식 2(맨 위 "format": 2, 이슈 #72). format 칸이 없으면 형식 1(위 그대로)이고, 아래 칸은 형식 2에서만 받음
- run.origin: {"url": 이미지를 확인한 공식 주소, "seen": "YYYY-MM-DD" 본 날짜}. 형식 2의 컨테이너는 꼭 있어야 함.
  가이드 '확인한 공식 주소'에 그대로 나옴. source.url(고른 항목의 기록 출처)과는 따로
- form "library"(라이브러리: 코드에 넣어 쓰는 것)와 package 칸:
  {"registry": "npm" | "pypi", "name": "three", "version": "0.187.0", "origin": {"url": …, "seen": …}}
  라이브러리는 package가 꼭 있어야 하고 run을 가질 수 없음. package는 run 없는 고른 도구(tool)에도 씀(pip로 까는
  명령 도구 등). 판은 정확한 판만(npm은 1.2.3 꼴, pypi는 PEP 440 꼴. 범위·latest·* 거부), origin 필수.
  고름 관문(pick)과 출처 대조(source.url)는 다른 고른 구성과 같음. 가이드에 설치 줄(npm install 이름@판,
  pip install 이름==판)이 나오고 컴포즈 파일에는 들어가지 않음
- run.volumes: [{"name": "evidently-workspace", "target": "/app/workspace"}]. 컴포즈의 이름 붙인 저장 공간만 받음
  (name은 소문자·숫자·_- 이름, target은 컨테이너 안 절대 경로). 이 PC의 폴더를 붙이는 꼴(호스트 경로), 도커 소켓,
  절대·상대·상위 경로는 이름 꼴에서 거부. 컴포즈 맨 아래 volumes:에 이름을 적고, 가이드에 붙이는 곳이 나옴
- 여러 조사 기록: 맨 위 run 대신 "runs": ["dalmeong-C6", "dalmeong-C10"], 고른 구성마다 pick.run(어느 조사의 고름).
  명령에 기록을 --record로 더 줌. 기록 하나에 run 하나, runs와 기록이 하나씩 맞아야 하고, 기록마다 기록 검사를 따로
  돌림. 고름·출처 대조는 그 조사의 사건으로만 봄(다른 조사의 고름은 거부). 증명 묶음에는 조사별 숫자를 따로 적음
  (합치지 않음, proof.json은 count 대신 counts). run 하나인 정의도 형식 2에서 pick.run을 적을 수 있음(run과 같아야 함)
- 설치·실행하는 것과 고른 항목 잇기(검토 1/2 지적 1, 검토 2/2 지적 1·2, 검토 3/3 높음): 고름·source.url은 두고 package.name·
  run.image만 바꾸지 못하게
  ① origin.url이 그 저장소 종류의 공식 주소이고 그 안의 이름이 같아야 함: npm은 registry.npmjs.org/<이름>·
     www.npmjs.com/package/<이름>, pypi는 pypi.org/pypi|project/<이름>(PEP 503으로 맞춰 견줌), 이미지는 Docker Hub
     (hub.docker.com/v2/repositories|r/<경로>, 공식 이미지는 _/<이름>), ghcr.io(ghcr.io/v2/<경로>,
     github.com/<주인>/…/pkgs/container/<이름>), quay.io/repository/<경로>, 그 밖은 https://<도메인>/v2/<경로>
  ② 근거는 고른 항목의 설치 대상 확인 사건(step target, result confirmed, by, at, fogmap/record.py) 하나뿐: 그
     target이 온전한 식별자(npm은 @범위까지 든 이름, pypi는 이름, 이미지는 정의에 적은 대로 도메인까지 든 저장소
     경로)와 글자 그대로 같고, source가 ①과 같은 그 대상의 공식 주소여야 함. 이름·출처·이유·덧붙임 같은 자유 글에
     나온 것은 근거가 아님(이유에 'star-calc 채택, evil-calc 제외'로 적힌 evil-calc, 끝 이름만 같은 @evil/star-calc).
     없으면 묶음 정의의 글로 메우지 않고, 조사 기록에 그 확인 사건을 덧붙임
- confirmed: 구성마다 "묶을 때 확인한 것" 글(고른 뒤 1차 자료로 확인된 사실 등). 고른 이유는 기록 그대로 두고,
  가이드에는 '고른 이유' 표 아래에 따로, 증명 묶음에는 그 구성의 고름 근거 아래에 따로 나옴

형식 3(맨 위 "format": 3, 이슈 #206): 형식 2의 칸을 모두 받고, 맨 위에 첫 작업 예제 칸(example)이 꼭 있어야 함.
  예제 파일·실행 명령·받을 자료(고른 자료 항목의 기록 출처 아래, 크기 한도 100 MB)·고른 방법과 지표(slot이 맞는
  고름 사건)·기대 결과. 칸과 검사는 fogmap/bundle_example.py 머리말. 명령은 예제 파일을 정의 파일 폴더에서 찾음.
  가이드 맨 앞에 '처음 해 볼 것' 절, 묶음 files/example/ 아래에 예제 파일, 증명 묶음에 예제의 고름 근거가 들어감

형식 4(맨 위 "format": 4, 이슈 #295): 쓰던 AI 안에서 만드는 셋업의 모양. 형식 3의 칸을 모두 받고 아래가 다름
- 구성의 keys: [{"name": "ASTROMETRY_API_KEY", "url": "https://…", "note": "가입하면 나옴"}]. 컨테이너가 아닌 것의 키 이름과
  받는 곳. 값은 적지 않음. .env.example과 가이드 '필요한 계정과 키'에 나옴. 빈 목록은 '없어도 되는 것을 확인함', 칸이 없으면 확인하지 않음
- example이 없어도 되고, 대신 no_example(없는 까닭)을 적을 수 있음
- 연습 예제: example에 service·data·method·metric이 하나도 없으면 스스로 만든 작은 자료로 도는 예제로 봄. 셋업의 꾸러미만 쓰고
  인터넷과 키 없이 1분 안에 끝나야 함. 넷 가운데 하나라도 있으면 형식 3의 규칙 그대로
- 포트는 이 PC에서만 열림: 컴포즈에 127.0.0.1을 앞에 붙여 적음("8080:8080" → "127.0.0.1:8080:8080"). 이미 붙여 적은 것도 받음(형식 1·2·3도)
- 구성의 parts(딸린 부품): [{"name": "Postgres", "why": "작업 기록을 여기에 남김", "run": {…, "origin": …}}]. 고른 것이 돌려면 함께 떠야 하는
  컨테이너. 조사에서 고른 것이 아니라 고름 사건도 설치 대상 확인도 없고, 가이드와 증명 묶음에 '딸린 부품'이라고 적음. 이미지의 공식 주소는 봄
- python: 이 PC 에서 가상환경을 만들 명령(python 이나 python3). 없으면 python
- resolved: 꾸러미 판들이 함께 풀리는지 본 결과 한 줄(fogmap/resolve.py). 못 봤으면 못 봤다고 적음

형식 5(맨 위 "format": 5, 이슈 #436): 칸은 형식 4와 같고, 가이드 맨 위에 '이미 있는 비슷한 프로젝트'와 '무엇이 다른가 (AI 초안)'가
  조사 기록에서 나옴(fogmap/alike.py)
형식 6(맨 위 "format": 6, 이슈 #448): 칸은 형식 5와 같고, 묶음에 slides.html이 더 있음. 같은 조사 기록과 묶음으로 만든 슬라이드이고, 셋업은 남에게
  건네는 것이라 만들려는 것과 사람이 한 말은 넣지 않음(fogmap/slides.py). 조사 기록이 여럿인 묶음에는 만들지 않음
형식 7(맨 위 "format": 7, 이슈 #581): 칸은 형식 6과 같고, 쓰던 AI가 폴더를 열면 저절로 읽는 AGENTS.md와 CLAUDE.md, 종류가 MCP 서버(form이 mcp_server)이고 실행 명령이
  적힌 컨테이너가 있을 때만 .mcp.json이 더 있음(fogmap/agent_files.py). AGENTS.md에는 조사의 목적이 들어감. 가이드에 '쓰던 AI가 저절로 읽는 파일' 절이 나옴.
  slides.html은 켜지는 칸의 판이 든 새 모양(이슈 #593). 형식 6의 것은 0.8.0의 모양 그대로(fogmap/slides_6.py)
형식 8(맨 위 "format": 8, 이슈 #690): 형식 7의 칸을 모두 받고, pypi 꾸러미가 하나라도 있으면 requirements.txt가 더 있음. 안내의 까는 줄도 그 파일을 씀
- locked: [{"name": "requests", "version": "2.32.5"}, …]. uv가 풀어 본, 딸려 오는 것까지의 판 모두(fogmap/resolve.py). 고른 pypi 꾸러미가 같은 판으로
  모두 들어 있어야 함. 풀어 보지 못했으면 칸이 없고, requirements.txt는 고른 것만 고정하고 첫 줄에 그렇게 적음
- python_version: "3.12". 판을 풀어 본 파이썬. 있으면 .python-version이 더 있음
- 띄울 컨테이너가 없으면 빈 컴포즈 파일의 머리에 까닭 한 줄. npm 꾸러미는 형식 7 그대로
형식 9(맨 위 "format": 9, 이슈 #690): 형식 8의 칸을 모두 받고, pypi 꾸러미가 있으면 그것이 깔린 이미지를 짓는 Dockerfile과 .dockerignore가 더 있음.
  컴포즈에는 그 이미지로 도는 서비스(setup, 이름이 겹치면 setup-2)가 하나 더 있어 `docker compose up --build` 한 줄로 셋업이 뜸. 이미지를 지어 주지는 않음
- container_python: "3.12". 이미지의 파이썬 판. pypi 꾸러미가 있으면 꼭 있어야 함
- locked의 줄에 marker(운영체제 조건)를 적을 수 있고, everywhere가 참이면 모든 운영체제에서 맞게 푼 목록
- 파이썬 꾸러미가 아닌 것(스킬, AI에 등록하는 MCP 서버, 앱, npm)은 이미지에 넣지 않고 가이드에 까닭과 함께 적음
형식 10(맨 위 "format": 10, 이슈 #690): 형식 9의 칸을 모두 받고, npm 꾸러미가 있으면 package.json과 그것을 까는 이미지의 Dockerfile이 더 있음.
  파이썬 꾸러미와 함께 있으면 Dockerfile(파이썬)과 Dockerfile.node, 서비스 setup-python과 setup-node로 가름
- npm_lock: npm이 깔지 않고 풀어 본 잠금 파일에서 까는 데 쓰는 칸만 남긴 것(fogmap/resolve.py). 있으면 package-lock.json이 더 있고 npm ci로 깖.
  bundle.json과 proof.json에는 꾸러미의 수와 지문만 들어감
- 가상환경을 python_version의 파이썬으로 만들게 하고(윈도 py -3.12, 맥과 리눅스 python3.12), 깔기 전에 판을 보는 줄이 있음. 판을 고정한 목록은 다른 판에서 멈출 수 있어서
- container_node: "26". 이미지의 Node.js 큰 판. npm 꾸러미가 있으면 꼭 있어야 함
묶음 폴더의 형식 1·2·3·4·5·6·7·8·9는 있던 모양 그대로 만들고 검사함

검사(check)
- 기록 검사를 통과해야 함(G7: 증명 재료가 없으면 묶음을 만들지 않음)
- 고름: pick.seq 사건이 그 기록에 있고 pick/picked이며 그 항목이 pick.item이고, 그 항목의 마지막 고름 단계 사건도
  picked(뒤에 빼기가 있으면 거부). 한 고름 사건을 두 구성이 쓰지 않음(G7, SD_03 trg_component_pick).
  고른 구성의 source.url은 그 항목의 사건(모으기·되살림·읽음) 출처 가운데 하나이고 다른 항목의 출처는 아니어야 함
  (항목과 고름 번호를 함께 바꿔 다른 것을 대입하지 못하게)
- 이미지 참조 형식(틀리면 거부), 판(태그·sha256 다이제스트)이 없거나 latest면 경고
- 설정 이름 형식, 포트 형식, 호스트 포트 겹침(숫자로 견줌), 서비스 이름 겹침, run 칸의 null 거부
- run.command가 코드 글을 인자로 넘기는 꼴이면 거부: 셸을 거치는 꼴(sh -c, bash -lc, cmd /c, pwsh -Command 등)과
  인터프리터의 한 줄 실행(python -c, node -e·-p·--eval, deno eval, perl -e·-E, ruby -e, php -r, lua -e,
  Rscript -e, osascript -e, groovy -e, -f 없는 awk). 스크립트 파일을 주는 꼴(python get.py)은 받음
- 빈 기록(사건 없음)은 거부(G7)
- 정의와 기록의 글에 줄바꿈·제어 글자가 없는지, 비밀값 모양(토큰 꼴, 비밀 이름에 값 대입, 주소의 사용자 정보,
  명령의 비밀 인자)이 없는지
- 폴더를 주면: 꼭 있어야 하는 파일 여섯, proof.json의 센 시각이 날짜·시각 글인지(아니면 바로 거부),
  기록과 정의로 다시 만든 것과 파일 목록·글자가 그대로 같은지(센 시각은 폴더의 proof.json에서),
  넷째 숫자(missed)가 없는 이전 판(이슈 #234 전) 묶음은 넷째 숫자만 빼고 다시 만들어 똑같이 보고, 경고로
  '넷째 숫자 없음(이전 판)'을 보임. 컴포즈 파일 문법(이 모듈이 쓰는 YAML 부분집합), 파일마다 비밀값 모양. --docker면 `docker compose config -q`도
  돌림(컨테이너는 띄우지 않음)

만들기(build): 모든 파일의 글자를 먼저 만들고 비밀값을 검사한 뒤, 하나라도 걸리면 아무 파일도 만들지 않는다.

지킬 것
- 가이드와 증명 묶음의 숫자는 모두 fogmap.count.count_events 결과에서 가져온다. 여기서 세지 않는다.
- 뜨는지 검사(G8)는 하지 않는다. 그래서 묶음 판의 status는 늘 draft.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from .check import check_events, file_written_at, valid_date
from .count import _pct, count_events, report
from .mask import TOKENS, public_urls
from .names_only import CUT
from .record import load

REPO = Path(__file__).resolve().parent.parent
KINDS = {"tool": "고른 도구", "general_skill": "범용 스킬", "domain_pack": "분야 부품"}
FORMS = {"mcp_server": "MCP 서버", "skill": "스킬", "data_script": "데이터 받는 스크립트", "app": "프로그램"}
FORMS_2 = {"library": "라이브러리"}                  # 형식 2에서 더한 form: 코드에 넣어 쓰는 라이브러리
FORM_NAMES = {**FORMS, **FORMS_2}
GRADES = {"official": "공식", "community": "커뮤니티", "unverified": "확인 못 함"}
TOP_KEYS = {"bundle", "version", "project", "run", "components"}
COMP_KEYS = {"name", "kind", "form", "pick", "repo_path", "source", "run", "use"}
RUN_KEYS = {"service", "image", "command", "ports", "env", "profile"}
# 형식 2에서 더한 칸(이슈 #72). 형식 1(format 칸 없음)에서는 모르는 칸으로 거부해 있던 정의의 뜻을 바꾸지 않음
TOP_KEYS_2 = {"runs"}
TOP_KEYS_3 = {"example"}     # 형식 3(이슈 #206): 첫 작업 예제 칸. fogmap/bundle_example.py
TOP_KEYS_10 = {"npm_lock", "container_node"}      # 형식 10(이슈 #690): npm의 잠금 파일, 이미지의 Node.js 판
TOP_KEYS_9 = {"everywhere", "container_python"}      # 형식 9(이슈 #690): 모든 운영체제에서 맞게 풀었나, 이미지의 파이썬 판
DOCKERIGNORE = "# 이미지를 지을 때 이 둘만 봄. 비밀값이 든 .env가 이미지로 들어가지 않게\n*\n!requirements.txt\n!files/example\n"
TOP_KEYS_8 = {"locked", "python_version"}  # 형식 8(이슈 #690): 딸려 오는 것까지 풀린 판, 풀어 본 파이썬 판
PIP_NAME_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?")
CODING = "# coding: utf-8"      # 옛 pip(24.0까지 확인)은 이 줄이 첫 두 줄에 없으면 한국어 윈도에서 cp949로 읽다가 멈춘다
PIP_VERSION_RE = re.compile(r"[0-9][0-9A-Za-z.!+_-]*")
TOP_KEYS_4 = {"no_example", "resolved", "python"}  # 형식 4(이슈 #295): 예제가 없는 까닭, 판이 함께 풀리는지 본 결과
COMP_KEYS_4 = {"keys", "parts"}       # 형식 4: 컨테이너가 아닌 것의 키 이름과 받는 곳, 딸린 부품
PART_KEYS = {"name", "why", "run"}
PART = "attached"            # 딸린 부품의 kind. 정의에는 적을 수 없고 parts 칸에서만 나옴
KIND_NAMES = {**KINDS, PART: "딸린 부품"}
HERE = "127.0.0.1"
COMP_KEYS_2 = {"package", "confirmed"}
RUN_KEYS_2 = {"origin", "volumes"}
FILES = ["docker-compose.yml", ".env.example", "GUIDE.md", "PROOF.md", "proof.json", "bundle.json"]

NO_MISSED = "넷째 숫자 없음(이전 판): 앞의 세 숫자만 다시 세어 맞춰 봄. 묶음을 다시 만들면 넷째 숫자가 들어감"

ENV_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
SERVICE_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]*$")
PORT_RE = re.compile(r"^(?:127\.0\.0\.1:(?=\d+:))?(?:(\d{1,5}):)?(\d{1,5})$")
CTRL_RE = re.compile(r"[\x00-\x1f\x7f\x85  ]")
URL_RE = re.compile(r"^https?://[A-Za-z0-9.-]+(?::\d{1,5})?(?:/[^\s<>()\[\]\"'`\\{}|^]*)?$")
PACK_RE = re.compile(r"^분야부품_[^/\\]+\.md$")
SEEN_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# 패키지 저장소마다 이름 꼴, 정확한 판 꼴(범위·latest·와일드카드는 안 맞음), 설치 줄
# 판 숫자는 ASCII(0-9)만(검토 1/2 지적 4). npm은 SemVer 2.0.0 숫자 규칙(앞자리 0 없음), pypi는 PEP 440이라
# 앞자리 0도 맞는 판(1.02 = 1.2로 맞춰 읽음, 검토 2/2 지적 3)
_NUM = r"(?:0|[1-9][0-9]*)"
_PRE = r"(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
REGISTRIES = {
    "npm": (re.compile(r"^(?:@[a-z0-9][a-z0-9._~-]*/)?[a-z0-9][a-z0-9._~-]*$"),
            re.compile(rf"^{_NUM}\.{_NUM}\.{_NUM}(?:-{_PRE}(?:\.{_PRE})*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"),
            "npm install {name}@{version}", "{name}@{version}"),
    "pypi": (re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?$"),
             re.compile(r"^[0-9]+(?:\.[0-9]+)*(?:(?:a|b|rc)[0-9]+)?(?:\.post[0-9]+)?(?:\.dev[0-9]+)?$"),
             "pip install {name}=={version}", "{name}=={version}"),
}
PACKAGE_KEYS = {"registry", "name", "version", "origin"}
# 저장 공간(이슈 #72 2번): 컴포즈의 이름 붙인 저장 공간(named volume)만. 이름에는 경로 글자(/ \ : . ~ $)가 올 수 없어
# 이 PC의 폴더(호스트 경로)·도커 소켓·상대·상위 경로를 붙이는 꼴은 이름 꼴에서 걸림
VOLUME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
TARGET_RE = re.compile(r"^(?:/[A-Za-z0-9_][A-Za-z0-9._-]*)+$")

# 이미지 참조(distribution reference 문법): [도메인[:포트]/]경로[:태그][@sha256:다이제스트]
_PATH_COMP = r"[a-z0-9]+(?:(?:[._]|__|-+)[a-z0-9]+)*"
_DOMAIN = r"(?:localhost|[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+)(?::\d{1,5})?"
IMAGE_RE = re.compile(rf"^(?:(?P<domain>{_DOMAIN})/)?(?P<path>{_PATH_COMP}(?:/{_PATH_COMP})*)"
                      r"(?::(?P<tag>[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}))?(?P<digest>@sha256:[0-9a-f]{64})?$")

# 비밀값 모양. 이름은 괜찮고 값처럼 생긴 것만 잡는다. 앞이 영숫자가 아니면 잡음(밑줄 뒤도 잡음)
SECRET_RES = [
    *TOKENS,
    ("주소의 사용자 정보", re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s/@\"'<>]+@")),
]
_SECRET_WORD = r"(?:password|passwd|pwd|pass|secret|token|api[-_]?key|apikey|access[-_]?key|private[-_]?key|credentials?|auth)"
# 비밀 이름에 값 대입: TOKEN=abc, password: abc, "api_key": "abc". 값이 비었거나 ${이름} 참조면 괜찮음.
# pass·auth 홀로는 셈 결과의 "pass": 3, author 같은 보통 낱말과 겹쳐 대입에서는 보지 않음(명령 인자에서는 봄)
_ASSIGN_WORD = r"(?:password|passwd|pwd|secret|token|api[-_]?key|apikey|access[-_]?key|private[-_]?key|credentials?|auth[-_]?token)"
# 낱말 경계(검토 2/2 중간): 비밀 낱말 바로 뒤는 이름의 끝이나 _.- 여야 함(tokenizer:1.0, passwordless 아님).
# 이름은 낱말 토막 전체(_.- 뒤에서 시작하지 않음)이고 /·@·: 바로 뒤에서 시작하지 않음(이미지 경로
# ghcr.io/org/auth-token-proxy:3 의 한 토막은 이름이 아님)
ASSIGN_RE = re.compile(rf"(?<![A-Za-z0-9_.\-/@:])([A-Za-z0-9_.-]*{_ASSIGN_WORD}(?![A-Za-z0-9])[A-Za-z0-9_.-]*)"
                       r"\"?[ \t]*[:=][ \t]*(\S*)", re.I)
REF_RE = re.compile(r"^\$\{[A-Z][A-Z0-9_]*\}$")
# 명령의 비밀 인자: --password, --db-token=..., -api-key
SECRET_FLAG_RE = re.compile(rf"^-{{1,2}}(?:[A-Za-z0-9]+[-_])*{_SECRET_WORD}(?:=.*)?$", re.I)
# 셸을 거치는 실행 꼴(sh -c "글", cmd /c, pwsh -Command): 명령 글 하나에 무엇이든 들어가 인자 검사를 비켜 감(검토 2/2 높음)
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "mksh", "ash", "fish", "csh", "tcsh", "cmd", "powershell", "pwsh"}
POSIX_INLINE_RE = re.compile(r"^-[A-Za-z]*c[A-Za-z]*$")      # -c, -lc, -ec, -xc …
CMD_INLINE_RE = re.compile(r"^/[ckr]$", re.I)                 # cmd /c, /k, /r
PS_INLINE = ("-command", "-encodedcommand")                    # 파워셸은 줄임(-c, -com, -enc …)도 받음


class BundleError(Exception):
    pass


# ---------------------------------------------------------------- 정의 검사

def check_definition(defn, rows, written_at=None, repo=REPO, more=(), base=None):
    """(문제 목록, 경고 목록). 문제가 하나라도 있으면 묶음을 만들지 않는다.
    more: 조사 기록이 여럿인 묶음(형식 2의 runs)에서 첫 기록(rows) 밖의 기록 [(rows, written_at[, 파일 이름])].
    base: 정의 파일 폴더. 형식 3 예제 파일(example.dir)을 여기서 찾음."""
    problems, warnings = [], []
    if not isinstance(defn, dict):
        return ["묶음 정의가 객체가 아님"], []
    fmt = defn.get("format", 1)
    if type(fmt) is not int or fmt not in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10):
        problems.append("정의의 format이 1·2·3·4·5·6·7·8·9·10 가운데 하나가 아님(칸이 없으면 1)")
        fmt = 1
    multi = fmt >= 2 and "runs" in defn
    recs, p = _records(defn, rows, written_at, more, multi)
    problems += p

    for path, s in _strings(defn, "정의"):
        if CTRL_RE.search(s):
            problems.append(f"{path}에 줄바꿈·제어 글자가 있음(만든 파일의 줄을 벗어날 수 있음)")
        for label, hit in _secret_hits(s):
            problems.append(f"{path}에 비밀값처럼 보이는 글({label}: {_mask(hit)}). 값은 쓰지 말고 설정 이름만")
    for rec in recs:
        bad = [f"seq {ev.get('seq')} {p}" for ev in rec["events"].values() for p, s in _strings(ev, "")
               if CTRL_RE.search(s)]
        if bad:
            problems.append(f"{rec['label']}의 글에 줄바꿈·제어 글자가 있음({len(bad)}곳, 처음: {', '.join(bad[:3])}). "
                            "만든 파일에 그대로 들어가므로 묶음을 만들지 않음")

    for k in sorted(set(defn) - TOP_KEYS - {"format"} - (TOP_KEYS_2 if fmt >= 2 else set())
                    - (TOP_KEYS_3 if fmt >= 3 else set()) - (TOP_KEYS_4 if fmt >= 4 else set()) - (TOP_KEYS_8 if fmt >= 8 else set()) - (TOP_KEYS_9 if fmt >= 9 else set()) - (TOP_KEYS_10 if fmt >= 10 else set())):
        problems.append(f"정의에 {k} 칸은 \"format\": 3 정의에서만 씀(4도 받음)" if k in TOP_KEYS_3
                        else f"정의에 {k} 칸은 \"format\": 4 정의에서만 씀" if k in TOP_KEYS_4
                        else f"정의에 {k} 칸은 \"format\": 8 정의에서만 씀" if k in TOP_KEYS_8
                        else f"정의에 {k} 칸은 \"format\": 9 정의에서만 씀" if k in TOP_KEYS_9
                        else f"정의에 {k} 칸은 \"format\": 10 정의에서만 씀" if k in TOP_KEYS_10
                        else _unknown("정의에", k, TOP_KEYS_2, fmt))
    for k in ("bundle", "project") + (() if multi else ("run",)):
        if not _text(defn.get(k)):
            problems.append(f"정의의 {k}가 비어 있지 않은 글이 아님")
    if not _pos_int(defn.get("version")):
        problems.append("정의의 version이 1 이상의 정수가 아님")
    if multi:
        if "run" in defn:
            problems.append("정의에 run과 runs를 함께 쓰지 않음(조사 기록 하나면 run, 여럿이면 runs)")
    else:
        runs = recs[0]["runs"]
        if _text(defn.get("run")) and runs and defn["run"] not in runs:
            problems.append(f"정의의 run {defn['run']}이 조사 기록의 run({', '.join(sorted(map(str, runs)))})과 다름")
    comps = defn.get("components")
    if not isinstance(comps, list) or not comps:
        problems.append("components가 하나 이상 든 목록이 아님")
        comps = []

    ctx = {"multi": multi, "fmt": fmt, "run": defn.get("run"), "first": recs[0]["events"],
           "events": {r["run"]: r["events"] for r in recs if isinstance(r["run"], str)}}   # 글인 조사 이름만 키로
    seen = {"services": {}, "hosts": {}, "picks": {}, "repo": {}}
    for no, c in enumerate(comps, 1):
        p, w = _check_component(no, c, ctx, seen, repo, fmt)
        problems += p
        warnings += w
        if fmt >= 4 and isinstance(c, dict) and "parts" in c:
            p, w = _check_parts(no, c, ctx, seen, repo, fmt)
            problems += p
            warnings += w
    if "resolved" in defn and fmt >= 4 and not _text(defn["resolved"]):
        problems.append("resolved는 판이 함께 풀리는지 본 결과(비어 있지 않은 글)")
    if "python" in defn and fmt >= 4 and defn["python"] not in ("python", "python3"):
        problems.append("python은 가상환경을 만들 명령(python 이나 python3)")
    if fmt >= 8:
        problems += _locked_problems(defn, comps, fmt)
    if fmt >= 10:
        problems += _npm_problems(defn, comps)
    if "no_example" in defn and fmt >= 4 and ("example" in defn or not _text(defn["no_example"])):
        problems.append("no_example은 예제가 없는 까닭(비어 있지 않은 글)이고 example과 함께 쓰지 않음")
    if fmt == 3 or (fmt >= 4 and "example" in defn):
        from .bundle_example import check_example
        problems += check_example(defn, ctx, base)
    return problems, warnings


def _npm_problems(defn, comps):
    """형식 10의 npm_lock과 container_node"""
    from .resolve import npm_lock_problems
    mine, out = _npm([c for c in comps if isinstance(c, dict)]), []
    if "container_node" in defn and not (isinstance(defn["container_node"], str) and re.fullmatch(r"[1-9]\d{1,2}", defn["container_node"])):
        out.append("container_node는 26 꼴의 Node.js 큰 판")
    if mine and "container_node" not in defn:
        out.append("npm 꾸러미가 있으면 container_node(이미지의 Node.js 판)가 있어야 함")
    wanted = {}
    for p in mine:
        if wanted.setdefault(p.get("name"), p.get("version")) != p.get("version"):
            out.append(f"npm 꾸러미 {p.get('name')}을 두 판으로 골랐음")
    if "npm_lock" in defn:
        out += npm_lock_problems(defn["npm_lock"], wanted)
    return out


def _locked_problems(defn, comps, fmt):
    """형식 8의 locked와 python_version. 고른 것과 다른 판이 적힌 requirements.txt가 나가지 않게"""
    out = []
    for k in ("python_version", "container_python"):
        if k in defn and not (isinstance(defn[k], str) and re.fullmatch(r"3\.\d{1,2}", defn[k])):
            out.append(f"{k}은 3.12 꼴의 파이썬 판")
    mine = _pypi([c for c in comps if isinstance(c, dict)])
    if fmt >= 9 and mine and "container_python" not in defn:
        out.append("파이썬 꾸러미가 있으면 container_python(이미지의 파이썬 판)이 있어야 함")
    if "everywhere" in defn and (defn["everywhere"] is not True or "locked" not in defn):
        out.append("everywhere는 locked가 모든 운영체제에서 맞게 푼 것일 때만 true")
    if "locked" not in defn:
        return out
    locked = defn["locked"]
    if not (isinstance(locked, list) and locked and all(isinstance(x, dict) and set(x) - ({"marker"} if fmt >= 9 else set()) == {"name", "version"} and all(isinstance(v, str) for v in x.values())
                                                      and PIP_NAME_RE.fullmatch(x["name"]) and PIP_VERSION_RE.fullmatch(x["version"]) and x.get("marker") != "" for x in locked)):
        return [*out, "locked는 {name, version}이 하나 이상 든 목록(판은 정확한 판)"]
    have = {_pypi_norm(x["name"]): x["version"] for x in locked if "marker" not in x}      # 조건이 없는 것. 고른 것은 언제나 깔려야 한다
    from .resolve import lock_problems
    out += [f"locked: {p}" for p in lock_problems([(x["name"], x["version"], x.get("marker", "")) for x in locked])]
    for p in mine:
        if have.get(_pypi_norm(str(p.get("name")))) != p.get("version"):
            out.append(f"locked에 고른 꾸러미 {p.get('name')} {p.get('version')}이 그 판으로 들어 있지 않음")
    return out


def _records(defn, rows, written_at, more, multi):
    """조사 기록마다 {run, label, rows, written_at, file, events, runs}와 문제. 기록마다 기록 검사를 따로 돌림.
    여럿이면(runs) 기록 하나에 run이 하나씩이고, 정의의 runs와 기록의 run이 하나씩 맞아야 함."""
    items = [(rows, written_at, "")] + [(tuple(m) + ("",))[:3] for m in more]
    problems, recs = [], []
    if more and not multi:
        problems.append("조사 기록을 여럿 주었는데 정의에 runs(조사 기록 목록, format 2)가 없음")
    for no, (r, w, name) in enumerate(items, 1):
        events = {ev["seq"]: ev for _, ev, _ in r if isinstance(ev, dict) and isinstance(ev.get("seq"), int)}
        runs = {ev.get("run") for ev in events.values()}
        run = (next(iter(runs)) if len(runs) == 1 else None) if multi else defn.get("run")
        label = f"조사 기록 {run if run is not None else name or no}" if multi else "조사 기록"
        recs.append({"run": run, "label": label, "rows": r, "written_at": w, "file": name,
                     "events": events, "runs": runs})
        rec = check_events(r, w)
        if rec:
            problems.append(f"{label}이 기록 검사를 통과하지 못함(문제 {len(rec)}개, 첫 문제: {rec[0]}). "
                            "증명 재료가 없어 묶음을 만들지 않음(G7)")
        if not events:      # 빈 기록은 기록 검사에 걸리는 사건이 없어 그대로 지나가던 길(같은 종류 구멍 훑기)
            problems.append(f"{label}에 사건이 없음. 증명 재료가 없어 묶음을 만들지 않음(G7)")
        elif multi and run is None:
            problems.append(f"{label}의 run이 하나가 아님({', '.join(sorted(map(str, runs)))}). "
                            "여러 기록 묶음은 기록 하나에 조사 하나")
    if not multi:
        return recs, problems
    want = defn.get("runs")
    if not (isinstance(want, list) and want and all(_text(x) for x in want)):
        return recs, problems + ["정의의 runs가 비어 있지 않은 글(조사 기록의 run 이름) 목록이 아님"]
    if len(set(want)) != len(want):
        problems.append("정의의 runs에 같은 조사가 두 번")
    have = [r["run"] for r in recs if r["run"] is not None]
    for run in sorted({x for x in have if have.count(x) > 1}):
        problems.append(f"조사 {run}의 기록을 두 번 줌")
    for run in want:
        if run not in have:
            problems.append(f"정의의 runs에 있는 조사 {run}의 기록을 주지 않음")
    for run in have:
        if run not in want:
            problems.append(f"조사 기록 {run}이 정의의 runs에 없음")
    return recs, problems


def _unknown(where, k, new_keys, fmt):
    """모르는 칸 알림. 형식 2에서 더한 칸을 형식 1 정의에 쓰면 그렇다고 알림."""
    if fmt == 1 and k in new_keys:
        return f"{where} {k} 칸은 \"format\": 2 정의에서만 씀(3도 받음)"
    return f"{where} 모르는 칸 {k}"


def _origin_problems(who, where, o):
    """출처 칸: 이미지·패키지를 확인한 공식 주소와 본 날짜(이슈 #72 3번)."""
    if not isinstance(o, dict) or set(o) != {"url", "seen"}:
        return [f"{who}: {where}.origin은 {{\"url\": 확인한 공식 주소, \"seen\": 본 날짜}} 꼴이어야 함"]
    out = []
    if not (isinstance(o["url"], str) and URL_RE.match(o["url"])):
        out.append(f"{who}: {where}.origin.url이 http(s) 주소가 아님(사용자 정보·공백·괄호·꺾쇠 없이)")
    if not (isinstance(o["seen"], str) and SEEN_RE.match(o["seen"]) and valid_date(o["seen"])):
        out.append(f"{who}: {where}.origin.seen이 본 날짜(YYYY-MM-DD) 꼴이 아님")
    return out


def _package_problems(who, c, kind):
    """패키지 칸(이슈 #72 1번): 저장소 종류·이름·정확한 판·출처 칸이 모두 있어야 함."""
    pkg = c["package"]
    if kind != "tool":
        return [f"{who}: 패키지(package)는 고른 도구(tool)만 가짐"]
    if "run" in c:
        return [f"{who}: 패키지(package)와 컨테이너(run)를 함께 쓰지 않음. 컨테이너는 이미지 판, 패키지는 설치 줄로 나옴"]
    if not isinstance(pkg, dict):
        return [f"{who}: package가 객체가 아님"]
    out = [f"{who}: package에 모르는 칸 {k}" for k in sorted(set(pkg) - PACKAGE_KEYS)]
    reg = pkg.get("registry")
    if not isinstance(reg, str) or reg not in REGISTRIES:      # 목록·객체는 사전 조회 전에 거름
        return out + [f"{who}: package.registry가 {', '.join(REGISTRIES)} 중 하나가 아님"]
    name_re, ver_re = REGISTRIES[reg][:2]
    if not (isinstance(pkg.get("name"), str) and name_re.match(pkg["name"])):
        out.append(f"{who}: package.name이 {reg} 패키지 이름 꼴이 아님")
    if "version" not in pkg:
        out.append(f"{who}: package.version이 없음(판은 필수. 받을 때마다 다른 판이 오지 않게)")
    elif not (isinstance(pkg["version"], str) and ver_re.match(pkg["version"])):
        out.append(f"{who}: package.version이 {reg}의 정확한 판 꼴이 아님(범위·latest·* 안 됨)")
    if "origin" not in pkg:
        out.append(f"{who}: 패키지의 출처 칸(package.origin)이 없음. 패키지를 확인한 공식 주소와 본 날짜를 적을 것")
    else:
        out += _origin_problems(who, "package", pkg["origin"])
    return out


def _key_problems(who, keys):
    """키 칸(형식 4): 이름과 받는 곳. 값은 어디에도 적지 않음."""
    if not isinstance(keys, list):
        return [f"{who}: keys가 목록이 아님(키가 필요 없으면 빈 목록)"]
    out, names = [], set()
    for k in keys:
        if not isinstance(k, dict) or set(k) - {"name", "url", "note"} or not {"name", "url"} <= set(k):
            out.append(f"{who}: 키는 {{\"name\": 설정 이름, \"url\": 받는 곳, \"note\": 덧붙임(없어도 됨)}} 꼴이어야 함. 값은 적지 않음")
            continue
        if not (isinstance(k["name"], str) and ENV_RE.match(k["name"])):
            out.append(f"{who}: 키 이름은 대문자·숫자·_ 만(예 NASA_API_KEY). 값은 적지 않음")
        elif k["name"] in names:
            out.append(f"{who}: 키 {k['name']}이 두 번")
        else:
            names.add(k["name"])
        if not (isinstance(k["url"], str) and URL_RE.match(k["url"])):
            out.append(f"{who}: 키의 url(받는 곳)이 http(s) 주소가 아님(사용자 정보·공백·괄호·꺾쇠 없이)")
        if "note" in k and not _text(k["note"]):
            out.append(f"{who}: 키의 note가 비어 있지 않은 글이 아님")
    return out


def _check_parts(no, c, ctx, seen, repo, fmt):
    """딸린 부품: 컨테이너만. 이미지·포트·이름 겹침은 고른 구성과 같은 검사로 본다."""
    who, parts = f"구성 {no}({c.get('name')})의 딸린 부품", c["parts"]
    if not isinstance(parts, list) or not parts:
        return [f"{who}: parts가 하나 이상 든 목록이 아님"], []
    problems, warnings = [], []
    for part in parts:
        if not isinstance(part, dict) or set(part) != PART_KEYS or not _text(part["name"]) or not _text(part["why"]) or not isinstance(part["run"], dict):
            problems.append(f"{who}: 딸린 부품은 name(이름), why(왜 함께 떠야 하나), run(컨테이너)이 든 객체여야 함")
            continue
        p, w = _check_component(no, _attached(c, part), ctx, seen, repo, fmt, attached=True)
        problems += p
        warnings += w
    return problems, warnings


def _attached(c, part):
    """딸린 부품을 구성 한 줄의 모양으로."""
    origin = part["run"].get("origin")
    url = origin.get("url") if isinstance(origin, dict) else None
    return {"name": part["name"], "kind": PART, "form": "app", "source": {**({"url": url} if url else {}), "grade": "unverified"},
            "run": part["run"], "use": f"{c.get('name')}에 딸린 것. {part['why']}"}


def _check_component(no, c, ctx, seen, repo, fmt=1, attached=False):
    problems, warnings = [], []
    if not isinstance(c, dict):
        return [f"구성 {no}: 객체가 아님"], []
    who = f"구성 {no}({c.get('name')})"
    for k in sorted(set(c) - COMP_KEYS - (COMP_KEYS_2 if fmt >= 2 else set()) - (COMP_KEYS_4 if fmt >= 4 else set())):
        problems.append(f"{who}: {k} 칸은 \"format\": 4 정의에서만 씀" if k in COMP_KEYS_4
                        else _unknown(f"{who}:", k, COMP_KEYS_2, fmt))
    if "keys" in c and fmt >= 4:
        problems += _key_problems(who, c["keys"])
    if not _text(c.get("name")):
        problems.append(f"{who}: name이 비어 있지 않은 글이 아님")
    kind = c.get("kind")
    if kind not in KINDS and not attached:
        problems.append(f"{who}: kind가 {', '.join(KINDS)} 중 하나가 아님")
    forms = FORM_NAMES if fmt >= 2 else FORMS
    if kind == "tool" and c.get("form") not in forms:
        problems.append(f"{who}: 고른 도구(tool)의 form이 {', '.join(forms)} 중 하나가 아님")
    elif "form" in c and c["form"] not in forms:
        problems.append(f"{who}: form이 {', '.join(forms)} 중 하나가 아님")
    if c.get("form") == "library":
        if "run" in c:
            problems.append(f"{who}: 라이브러리(library)는 코드에 넣어 쓰는 것이라 컨테이너(run)를 가질 수 없음. "
                            "가이드의 설치 줄로 나옴")
        if "package" not in c:
            problems.append(f"{who}: 라이브러리(library)는 패키지 칸(package: 저장소 종류·이름·판)이 꼭 있어야 함")
    if "package" in c:
        problems += _package_problems(who, c, kind)

    if "repo_path" in c:
        err = _repo_error(kind, c["repo_path"], repo)
        if err:
            problems.append(f"{who}: {err}")
        elif c["repo_path"] in seen["repo"]:
            problems.append(f"{who}: repo_path {c['repo_path']}이 구성 {seen['repo'][c['repo_path']]}과 겹침")
        else:
            seen["repo"][c["repo_path"]] = no
            _, bad, skipped = _repo_walk(c, repo)
            problems += [f"{who}: {b}" for b in bad]
            if skipped:
                warnings.append(f"{who}: 받는 종류(점으로 시작하지 않는 글·문서·스크립트 파일)가 아니라 "
                                f"묶음에 복사하지 않음({', '.join(skipped)})")
        if "run" in c:
            problems.append(f"{who}: 저장소 것(repo_path)은 파일을 묶음에 넣는 것만. 이미지·명령·포트(run)를 가질 수 없음")
    elif attached:
        t = _target(c)
        if t and t[2] is not None and not t[3](t[2]):
            problems.append(f"{who}: run.origin 주소가 {t[0]}의 공식 저장소 주소가 아니거나 그 안의 이름이 다름")
    elif "pick" not in c:
        problems.append(f"{who}: 고름 사건(pick)이 없음. 고름 없이 넣을 수 있는 것은 이 저장소의 조사 스킬(skills/ 아래)과 "
                        "분야 부품 문서(repo_path)뿐(G7)")
    if "pick" in c:
        run, events, p = _pick_run(who, c["pick"], ctx)
        if p:
            problems += p
        else:
            problems += _pick_problems(who, no, c["pick"], events, seen["picks"], run)
            problems += _item_source_problems(who, c, events)
            if fmt >= 2:
                problems += _target_problems(who, c, events)

    src = c.get("source")
    if not isinstance(src, dict) or set(src) - {"url", "grade"}:
        problems.append(f"{who}: source는 {{\"url\", \"grade\"}} 객체여야 함")
    else:
        if src.get("grade") not in GRADES:
            problems.append(f"{who}: source.grade가 {', '.join(GRADES)} 중 하나가 아님")
        if "url" in src and not (isinstance(src["url"], str) and URL_RE.match(src["url"])):
            problems.append(f"{who}: source.url이 http(s) 주소가 아님(사용자 정보·공백·괄호·꺾쇠 없이)")
        if "url" not in src and "run" in c:
            problems.append(f"{who}: 컨테이너(run)가 있는데 출처 주소(source.url)가 없음. 받는 이미지의 출처를 적을 것")
        elif "url" not in src and src.get("grade") != "unverified":
            problems.append(f"{who}: 출처 주소가 없으면 grade는 unverified(확인 못 함)여야 함")
    if "use" in c and not _text(c["use"]):
        problems.append(f"{who}: use가 비어 있지 않은 글이 아님")
    if "confirmed" in c and not _text(c["confirmed"]):
        problems.append(f"{who}: confirmed(묶을 때 확인한 것)가 비어 있지 않은 글이 아님")

    r = c.get("run")
    if "run" not in c:
        return problems, warnings
    if not isinstance(r, dict):
        return problems + [f"{who}: run이 객체가 아님"], warnings
    for k in sorted(set(r) - RUN_KEYS - (RUN_KEYS_2 if fmt >= 2 else set())):
        problems.append(_unknown(f"{who}: run에", k, RUN_KEYS_2, fmt) + "(설정 값은 쓰지 않고 env에 이름만)")
    if fmt >= 2:
        if "origin" not in r:
            problems.append(f"{who}: 컨테이너의 출처 칸(run.origin)이 없음. 이미지를 확인한 공식 주소와 본 날짜를 적을 것")
        else:
            problems += _origin_problems(who, "run", r["origin"])
    svc = r.get("service")
    if not (isinstance(svc, str) and SERVICE_RE.match(svc)):
        problems.append(f"{who}: run.service가 소문자·숫자·_.- 로 된 이름이 아님")
    elif svc in seen["services"]:
        problems.append(f"{who}: 서비스 이름 {svc}이 구성 {seen['services'][svc]}과 겹침")
    else:
        seen["services"][svc] = no
    img = r.get("image")
    m = IMAGE_RE.match(img) if isinstance(img, str) else None
    if not m:
        problems.append(f"{who}: run.image {img!r}가 이미지 참조 꼴([도메인/]경로[:태그][@sha256:64자리])이 아님")
    elif not m.group("digest"):
        if not m.group("tag"):
            warnings.append(f"{who}: 이미지 {img}에 판(태그·다이제스트)이 없음. 받을 때마다 다른 판이 올 수 있음")
        elif m.group("tag") == "latest":
            warnings.append(f"{who}: 이미지 {img}이 latest. 받을 때마다 다른 판이 올 수 있으니 판을 적을 것")
    for k in ("command", "profile", "ports", "env", "volumes"):
        if k in r and r[k] is None:     # null을 칸 없음으로 보고 검사를 건너뛰지 않음
            problems.append(f"{who}: run.{k}이 null. 쓰지 않으면 칸을 빼고, 쓰면 값을 적을 것")
    cmd = r.get("command")
    if cmd is not None:
        if not (isinstance(cmd, list) and cmd and all(_text(x) for x in cmd)):
            problems.append(f"{who}: run.command가 비어 있지 않은 글 목록이 아님")
        else:
            shell = _shell_inline(cmd)
            code = _inline_code(cmd)
            if shell:
                problems.append(f"{who}: run.command가 셸({shell})을 거쳐 명령 글을 돌리는 꼴. 프로그램과 인자를 "
                                "목록으로 바로 적을 것(셸 글 안은 검사할 수 없음)")
            elif code:
                problems.append(f"{who}: run.command가 인터프리터({code})에 코드 글을 인자로 넘기는 꼴. "
                                "스크립트 파일로 두고 그 파일을 실행할 것(인자 안 코드 글은 검사할 수 없음)")
            for x in cmd:
                for tok in x.split():             # 인자 글 하나 안에 든 비밀 인자도(python -c "… --password x")
                    if SECRET_FLAG_RE.match(tok):
                        problems.append(f"{who}: run.command에 비밀값 인자 {tok.split('=')[0]}. "
                                        "비밀값은 env 이름으로만 받음")
    env = r.get("env", [])
    if not isinstance(env, list) or not all(isinstance(x, str) and ENV_RE.match(x) for x in env):
        problems.append(f"{who}: run.env는 설정 이름(대문자·숫자·_) 목록이어야 함. 값은 쓰지 않음")
    elif len(set(env)) != len(env):
        problems.append(f"{who}: run.env에 같은 이름이 두 번")
    prof = r.get("profile")
    if prof is not None and not (isinstance(prof, str) and SERVICE_RE.match(prof)):
        problems.append(f"{who}: run.profile이 소문자·숫자·_.- 로 된 이름이 아님")
    ports = r.get("ports", [])
    if not isinstance(ports, list):
        problems.append(f"{who}: run.ports가 목록이 아님")
        ports = []
    for pt in ports:
        m = PORT_RE.match(pt) if isinstance(pt, str) else None
        if not m or not all(1 <= int(x) <= 65535 for x in m.groups() if x):
            problems.append(f"{who}: 포트 {pt!r}이 \"호스트:컨테이너\" 또는 \"컨테이너\" 꼴(1~65535)이 아님. 앞에는 127.0.0.1만 붙일 수 있음(이 PC에서만 열림)")
            continue
        if m.group(1):
            host = int(m.group(1))               # 08080과 8080은 같은 포트
            if host in seen["hosts"]:
                problems.append(f"{who}: 호스트 포트 {host}이 {seen['hosts'][host]}과 겹침")
            else:
                seen["hosts"][host] = who
    if r.get("volumes") is not None:
        problems += _volume_problems(who, r["volumes"])
    return problems, warnings


def _volume_problems(who, vols):
    """run.volumes: [{"name": 이름 붙인 저장 공간, "target": 컨테이너 안 절대 경로}]."""
    if not isinstance(vols, list) or not vols:
        return [f"{who}: run.volumes가 하나 이상 든 목록이 아님"]
    out, targets = [], set()
    for v in vols:
        if not isinstance(v, dict) or set(v) != {"name", "target"}:
            out.append(f"{who}: 저장 공간은 {{\"name\": 이름, \"target\": 컨테이너 안 경로}} 꼴이어야 함")
            continue
        name, target = v["name"], v["target"]
        if not (isinstance(name, str) and VOLUME_RE.match(name)):
            why = "소문자·숫자·_- 로 된 이름이 아님"
            if isinstance(name, str) and ("docker.sock" in name.lower() or "docker_engine" in name.lower()):
                why = "도커 소켓은 붙이지 않음"
            elif isinstance(name, str) and re.search(r"[/\\:~.$]", name):
                why = "이 PC의 폴더(호스트 경로)·상대·상위 경로는 붙이지 않음. 이름 붙인 저장 공간만"
            out.append(f"{who}: 저장 공간 이름 {why}")
        if not (isinstance(target, str) and TARGET_RE.match(target)) or any(
                x in (".", "..") for x in target.split("/")):
            out.append(f"{who}: 저장 공간을 붙일 곳(target)이 컨테이너 안 절대 경로(/로 시작, . .. 없이)가 아님")
        elif target in targets:
            out.append(f"{who}: 저장 공간을 붙일 곳 {target}이 두 번")
        else:
            targets.add(target)
    return out


def _pick_run(who, pick, ctx):
    """고름이 어느 조사의 것인지: (조사 이름, 그 조사의 사건, 문제). 형식 2의 pick.run(여러 기록 묶음은 필수)."""
    if not isinstance(pick, dict):
        return None, {}, []                        # 꼴 문제는 _pick_problems가 알림
    if "run" not in pick:
        if ctx["multi"]:
            return None, {}, [f"{who}: pick.run이 없음. 조사 기록이 여럿인 묶음은 고름마다 어느 조사의 것인지 적음"]
        return None, ctx["first"], []             # 기록 하나: 겹침 키의 조사는 없음(run이 글이 아니어도 예외 없이)
    if ctx["fmt"] < 2:
        return None, {}, [f"{who}: pick.run 칸은 \"format\": 2 정의에서만 씀(3도 받음)"]
    run = pick["run"]
    if ctx["multi"]:
        if not (isinstance(run, str) and run in ctx["events"]):
            return None, {}, [f"{who}: pick.run이 이 묶음의 조사(runs)가 아님(다른 조사의 고름, G7)"]
    elif run != ctx["run"]:
        return None, {}, [f"{who}: pick.run이 정의의 run과 다름(다른 조사의 고름, G7)"]
    return (run, ctx["events"][run]) + ([],) if ctx["multi"] else (None, ctx["first"], [])


def _pick_problems(who, no, pick, events, used, run=None):
    keys = {k for k in pick if k != "run"} if isinstance(pick, dict) else None
    if keys != {"seq", "item"} or not (_pos_int(pick.get("seq")) and _pos_int(pick.get("item"))):
        return [f"{who}: pick은 {{\"seq\": 고름 사건 번호, \"item\": 항목 번호}} 꼴(1 이상의 정수)이어야 함"]
    seq, item = pick["seq"], pick["item"]
    ev = events.get(seq)
    if ev is None:
        return [f"{who}: 조사 기록에 seq {seq} 사건이 없음(고름 사건 없음, G7)"]
    if ev.get("step") != "pick" or ev.get("result") != "picked":
        return [f"{who}: seq {seq} 사건은 고름(pick/picked)이 아니라 {ev.get('step')}/{ev.get('result')}(고름 사건 없음, G7)"]
    out = []
    if ev.get("item") != item:
        out.append(f"{who}: seq {seq} 고름 사건의 항목은 {ev.get('item')}인데 정의는 항목 {item}(다른 것의 고름, G7)")
    last = max((e for e in events.values() if e.get("step") == "pick" and e.get("item") == item),
               key=lambda e: e["seq"], default=None)
    if last is not None and last.get("result") != "picked":
        out.append(f"{who}: 항목 {item}의 마지막 고름 결정이 seq {last['seq']} {last.get('result')}(뺀 것은 넣지 않음, G7)")
    if (run, seq) in used:
        out.append(f"{who}: seq {seq} 고름 사건을 구성 {used[(run, seq)]}도 씀(한 고름은 한 구성)")
    else:
        used[(run, seq)] = no
    return out


ITEM_STEPS = ("collect", "rescue", "read")   # 항목 자체의 출처가 남는 사건(고름 사건의 출처는 고른 자리라 보지 않음)


def _item_source_problems(who, c, events):
    """고른 구성과 기록의 항목을 잇는 따로 된 근거: 구성의 출처 주소가 그 항목의 사건(모으기·되살림·읽음) 출처에
    있고, 다른 항목의 사건 출처에는 없어야 함. 항목 번호만 맞추면 고름 번호와 항목을 함께 바꿔 다른 것을
    대입할 수 있어서(검토 2/2 높음)."""
    pick = c.get("pick")
    if not (isinstance(pick, dict) and _pos_int(pick.get("item"))):
        return []                                  # 꼴 문제는 _pick_problems가 알림
    item = pick["item"]
    src = c.get("source")
    url = src.get("url") if isinstance(src, dict) else None
    if url is None:
        if "run" in c:
            return []                              # 컨테이너의 출처 주소 없음으로 이미 알림
        return [f"{who}: 고른 구성은 출처 주소(source.url)가 있어야 함. 그 항목 {item}의 기록 출처와 대조함(G7)"]
    if not (isinstance(url, str) and URL_RE.match(url)):
        return []                                  # 주소 꼴 문제로 이미 알림(글을 다시 보이지 않음: 비밀값이 들 수 있음)
    own = {e.get("source") for e in events.values() if e.get("item") == item and e.get("step") in ITEM_STEPS}
    if url not in own:
        return [f"{who}: 출처 주소(source.url)가 항목 {item}의 기록(모으기·되살림·읽음) 출처에 없음(다른 것의 고름, G7)"]
    other = sorted({e.get("item") for e in events.values() if e.get("item") != item
                    and e.get("step") in ITEM_STEPS and e.get("source") == url}, key=str)
    if other:
        return [f"{who}: 출처 주소(source.url)가 다른 항목({', '.join(map(str, other))})의 기록 출처이기도 해 "
                f"항목 {item}만 가리키지 못함. 그 항목만의 주소(읽은 곳)를 적을 것(G7)"]
    return []


# ---- 설치·실행하는 것과 고른 항목 잇기(검토 1/2 지적 1, 검토 2/2 지적 1·2, 검토 3/3 높음, 형식 2)
# 고름과 source.url은 그대로 두고 package.name이나 run.image만 바꾸면 고르지 않은 것이 설치·실행되던 길.
# ① origin 주소가 그 저장소 종류의 공식 주소이고 그 안의 이름이 패키지 이름·이미지 경로와 같음
# ② 이음의 근거는 조사 기록의 설치 대상 확인 사건(step target) 하나뿐: 고른 항목의 target 사건(result confirmed)의
#    target이 온전한 식별자(npm은 범위 포함 이름, pypi는 이름, 이미지는 정의에 적은 저장소 전체 경로)와 글자 그대로
#    같고 그 source가 그 대상의 공식 주소여야 함. 이름·출처·이유·덧붙임 같은 자유 글에 나온 것은 근거가 아님
#    ('star-calc 채택, evil-calc 제외'라는 이유 글로 evil-calc가 통과하던 길을 막음)

_NPM_ORIGIN = re.compile(r"^https://(?:registry\.npmjs\.org|www\.npmjs\.com/package)/"
                         r"(?P<n>@[^/?#]+/[^/?#]+|[^@/?#][^/?#]*)(?:[/?#].*)?$")
_PYPI_ORIGIN = re.compile(r"^https://pypi\.org/(?:pypi|project)/(?P<n>[^/?#]+)(?:[/?#].*)?$")
_HUB_DOMAINS = (None, "docker.io", "index.docker.io", "registry-1.docker.io")


def _pypi_norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()                 # PEP 503 이름 맞춤


def _target(c):
    """설치·실행 대상: (무엇, 온전한 식별자, origin 주소, 공식 주소 견주는 함수, 칸 이름) 또는 None."""
    pkg, r = c.get("package"), c.get("run")
    if "package" in c and "run" in c:
        return None                                               # 함께 쓰지 않음으로 이미 알림
    if isinstance(pkg, dict) and pkg.get("registry") in ("npm", "pypi") and isinstance(pkg.get("name"), str) \
            and REGISTRIES[pkg["registry"]][0].match(pkg["name"]):
        name, reg = pkg["name"], pkg["registry"]
        url = pkg["origin"].get("url") if isinstance(pkg.get("origin"), dict) else None
        return f"패키지 {name}", name, url, lambda u: _package_origin_ok(u, reg, name), "package"
    if isinstance(r, dict) and isinstance(r.get("image"), str):
        m = IMAGE_RE.match(r["image"])
        if not m:
            return None                                           # 이미지 꼴 문제로 이미 알림
        dom, path = m.group("domain"), m.group("path")
        url = r["origin"].get("url") if isinstance(r.get("origin"), dict) else None
        ident = f"{dom}/{path}" if dom else path
        return f"이미지 {r['image']}", ident, url, lambda u: _image_origin_ok(u, dom, path), "run"
    return None


def _package_origin_ok(url, reg, name):
    if not isinstance(url, str):
        return False
    m = (_NPM_ORIGIN if reg == "npm" else _PYPI_ORIGIN).match(url.replace("%2F", "/").replace("%2f", "/"))
    return bool(m) and (m.group("n") == name if reg == "npm" else _pypi_norm(m.group("n")) == _pypi_norm(name))


def _image_origin_ok(url, dom, path):
    """이미지 저장소의 공식 주소이고 그 안의 경로가 이미지 경로와 같은지."""
    if not isinstance(url, str):
        return False
    low = url.lower()
    if dom in _HUB_DOMAINS:
        full = path if "/" in path else "library/" + path
        heads = [f"https://hub.docker.com/v2/repositories/{full}", f"https://hub.docker.com/r/{full}"]
        if "/" not in path:
            heads.append(f"https://hub.docker.com/_/{path}")
    elif dom == "ghcr.io":
        owner, _, rest = path.partition("/")
        heads = [f"https://ghcr.io/v2/{path}"]
        if rest:
            heads.append(f"https://github.com/orgs/{owner}/packages/container/package/{rest}")
            if re.match(rf"^https://github\.com/{re.escape(owner)}/[^/?#]+/pkgs/container/{re.escape(rest)}(?:[/?#]|$)", low):
                return True
    elif dom == "quay.io":
        heads = [f"https://quay.io/repository/{path}", f"https://quay.io/v2/{path}"]
    else:
        heads = [f"https://{dom.lower()}/v2/{path}"]
    return any(low == h or low.startswith(h + "/") or low.startswith(h + "?") for h in heads)


def _target_problems(who, c, events):
    t = _target(c)
    if t is None:
        return []
    what, ident, url, official, where = t
    out = []
    if url is not None and not official(url):
        out.append(f"{who}: {where}.origin 주소가 {what}의 공식 저장소 주소가 아니거나 그 안의 이름이 다름"
                   "(고른 것과 다른 것을 설치·실행하지 않게)")
    item = c["pick"]["item"]
    for e in events.values():
        if e.get("item") == item and e.get("step") == "target" and e.get("result") == "confirmed" \
                and e.get("target") == ident and official(e.get("source")):
            return out
    return out + [f"{who}: 항목 {item}의 기록에 {what}의 설치 대상 확인 사건이 없음(step target, result confirmed, "
                  f"target {ident} 글자 그대로, source는 그 대상의 공식 주소). 이름·이유·덧붙임 글은 근거가 아님. "
                  f"조사 기록에 그 확인 사건을 덧붙일 것(G7)"]


def _exe_name(x):
    return re.split(r"[\\/]", x)[-1].lower().removesuffix(".exe")


def _shell_inline(cmd):
    """명령 목록에 셸과 그 뒤 인라인 명령 표시가 있으면 그 셸 이름(env sh -c, busybox sh -c도). 없으면 None."""
    for i, x in enumerate(cmd):
        name = _exe_name(x)
        if name not in SHELLS:
            continue
        for a in cmd[i + 1:]:
            low = a.lower()
            if name in ("powershell", "pwsh"):
                if low == "-ec" or (len(low) > 1 and any(w.startswith(low) for w in PS_INLINE)):
                    return name
            elif name == "cmd":
                if CMD_INLINE_RE.match(a):
                    return name
            elif POSIX_INLINE_RE.match(a):
                return name
    return None


# 인터프리터의 한 줄 실행(검토 3/3 높음: python -c "…['--password','abc123']…"는 낱말 나누기로도 못 봄).
# (실행 파일 이름, 코드를 받는 짧은 옵션 글자, 값을 받는 짧은 옵션 글자(뒤 글자는 값), 코드를 받는 긴 옵션·하위 명령,
#  뒤는 모듈 인자라 그만 볼 글자)
INTERPRETERS = [
    (re.compile(r"^(?:python|pypy)[0-9.]*$|^py$"), "c", "WX", (), "m"),
    (re.compile(r"^(?:node|nodejs|bun)$"), "ep", "rC", ("--eval", "--print"), ""),
    (re.compile(r"^deno$"), "", "", ("eval",), ""),
    (re.compile(r"^perl[0-9.]*$"), "eE", "IMmix", (), ""),
    (re.compile(r"^ruby[0-9.]*$"), "e", "IrCEKTx", (), ""),
    (re.compile(r"^php[0-9.]*$"), "rBRE", "cdzfF", ("--run",), ""),
    (re.compile(r"^(?:lua[0-9.]*|luajit)$"), "e", "l", (), ""),
    (re.compile(r"^(?:rscript|osascript|groovy)$"), "e", "", (), ""),
]
AWKS = {"awk", "gawk", "mawk", "nawk"}
SCRIPT_FILE_RE = re.compile(r"^[^-\s][^\s]*\.[A-Za-z0-9]+$")     # get.py, /app/run.js: 여기부터는 스크립트의 인자


def _inline_code(cmd):
    """명령 목록에 인터프리터와 그 뒤 한 줄 실행 옵션이 있으면 그 이름(env python -c도). 없으면 None."""
    for i, x in enumerate(cmd):
        name = _exe_name(x)
        args = cmd[i + 1:]
        if name in AWKS:
            if not any(a in ("-f", "--file") or a.startswith("--file=") for a in args):
                return name                         # awk는 -f 파일이 없으면 첫 인자가 프로그램 글
            continue
        rule = next((r for r in INTERPRETERS if r[0].match(name)), None)
        if rule and _has_inline(args, *rule[1:]):
            return name
    return None


def _has_inline(args, inline, value, longs, stop):
    skip = False
    for a in args:
        if skip:
            skip = False
            continue
        if a == "--" or SCRIPT_FILE_RE.match(a):
            return False
        if a in longs or any(a.startswith(w + "=") for w in longs if w.startswith("-")):
            return True
        if a.startswith("-") and not a.startswith("--"):
            for j, ch in enumerate(a[1:], 1):
                if ch in inline:
                    return True
                if ch in stop:
                    return False
                if ch in value:
                    skip = j == len(a) - 1           # 값이 다음 인자에 있음
                    break
    return False


def _repo_error(kind, p, repo):
    """repo_path가 이 저장소의 조사 스킬 폴더·분야 부품 문서인지. 맞으면 None."""
    if kind not in ("general_skill", "domain_pack"):
        return "repo_path(고름 면제)는 범용 스킬(general_skill)·분야 부품(domain_pack)만. 고른 도구는 고름 사건이 있어야 함"
    if not isinstance(p, str) or "\\" in p or p.startswith("/") or ":" in p:
        return "repo_path는 저장소 안 상대 경로(/로 구분)여야 함"
    parts = p.split("/")
    if any(x in ("", ".", "..") for x in parts):
        return "repo_path에 빈 칸·.·..이 있음"
    full = (Path(repo) / p).resolve()
    if Path(repo).resolve() not in full.parents:
        return "repo_path가 저장소 밖을 가리킴"
    if kind == "general_skill":
        if len(parts) != 2 or parts[0] != "skills" or not (full / "SKILL.md").is_file():
            return f"범용 스킬의 repo_path {p}가 이 저장소 skills/ 아래의 스킬 폴더(SKILL.md 있음)가 아님"
    elif len(parts) != 3 or parts[:2] != ["docs", "research"] or not PACK_RE.match(parts[2]) or not full.is_file():
        return f"분야 부품의 repo_path {p}가 이 저장소의 분야 부품 문서(docs/research/분야부품_*.md)가 아님"
    return None


# 스킬 폴더에서 묶음에 복사하는 파일 종류(확장자, 머리말 목록과 같음). 나쁜 이름을 하나씩 막는 대신 받는 것만 정함
# (검토 3/3 높음: .pgpass처럼 막는 목록에 없던 비밀 파일이 복사되던 길). 점으로 시작하는 파일·폴더는 늘 뺌
COPY_EXTS = {".md", ".txt", ".rst", ".json", ".jsonl", ".yaml", ".yml", ".toml", ".csv", ".tsv",
             ".py", ".sh", ".ps1", ".js", ".mjs", ".ts", ".sql", ".html", ".css"}


def _copyable(name):
    return not name.startswith(".") and os.path.splitext(name)[1].lower() in COPY_EXTS


def _is_link(path):
    """링크·정션 같은 다시 가리키기: 실제 경로가 (부모의 실제 경로 + 이름)과 다르면 링크로 봄(운영체제 가리지 않음)."""
    parent, name = os.path.split(os.path.abspath(path))
    return os.path.islink(path) or os.path.normcase(os.path.realpath(path)) != \
        os.path.normcase(os.path.join(os.path.realpath(parent), name))


def _repo_walk(c, repo):
    """저장소 구성이 묶음에 넣을 파일: (넣을 것 [(묶음 안 경로, 실제 경로)], 문제, 받는 종류가 아니라 뺀 것).
    링크는 거부하고, 파일마다 실제 경로가 그 스킬 폴더(분야 부품은 그 문서) 안인지, UTF-8 글인지 확인(검토 2/2 높음)."""
    repo_real = os.path.realpath(repo)
    full = os.path.join(repo, *c["repo_path"].split("/"))
    parts = c["repo_path"].split("/")
    for i in range(1, len(parts) + 1):            # 저장소에서 그 경로까지 가는 길에 링크가 없어야 함
        if _is_link(os.path.join(repo, *parts[:i])):
            return [], [f"repo_path {c['repo_path']}의 {'/'.join(parts[:i])}가 링크(링크는 묶음에 넣지 않음)"], []
    if c["kind"] == "domain_pack":
        found = [(f"files/packs/{parts[-1]}", full)]
        base = os.path.realpath(full)
    else:
        found, base = [], os.path.realpath(full)
    problems, skipped = [], []
    if c["kind"] == "general_skill":
        for dirpath, dirs, names in os.walk(full):
            dirs.sort()
            for d in list(dirs):
                if d == "__pycache__":
                    dirs.remove(d)
                elif d.startswith("."):
                    dirs.remove(d)
                    skipped.append(_rel(full, os.path.join(dirpath, d)) + "/")
                elif _is_link(os.path.join(dirpath, d)):
                    dirs.remove(d)
                    problems.append(f"스킬 폴더 안 {_rel(full, os.path.join(dirpath, d))}가 링크(링크는 묶음에 넣지 않음)")
            for n in sorted(names):
                path = os.path.join(dirpath, n)
                rel = _rel(full, path)
                if _is_link(path):
                    problems.append(f"스킬 폴더 안 {rel}가 링크(링크는 묶음에 넣지 않음)")
                elif not _copyable(n):
                    skipped.append(rel)
                else:
                    found.append((f"files/skills/{parts[-1]}/{rel}", path))
    for name, path in found:
        real = os.path.realpath(path)
        inside = real == base if c["kind"] == "domain_pack" else os.path.commonpath([real, base]) == base
        if not inside or os.path.commonpath([real, repo_real]) != repo_real:
            problems.append(f"{name}의 실제 경로가 {c['repo_path']} 밖")
            continue
        try:
            with open(path, encoding="utf-8") as f:
                f.read()
        except (UnicodeDecodeError, OSError):
            problems.append(f"{name}이 UTF-8 글 파일이 아님(묶음에는 글 파일만 넣음)")
    return found, problems, skipped


def _rel(base, path):
    return Path(os.path.relpath(path, base)).as_posix()


def _repo_files(c, repo):
    """저장소 구성이 묶음에 넣는 파일 {묶음 안 경로: 글}. 검사(_repo_walk)를 통과한 것만 부름."""
    found, problems, _ = _repo_walk(c, repo)
    if problems:
        raise BundleError(problems)
    out = {}
    for name, path in found:
        with open(path, encoding="utf-8") as f:      # 전과 같이 줄바꿈은 \n으로 읽음(Path.read_text와 같음)
            out[name] = f.read()
    return out


def _strings(x, path):
    """객체 안의 모든 글 (경로, 글)."""
    if isinstance(x, str):
        yield path, x
    elif isinstance(x, dict):
        for k, v in x.items():
            yield from _strings(v, f"{path}.{k}" if path else str(k))
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from _strings(v, f"{path}[{i}]")


ASSIGNED = "비밀 이름에 값 대입"


def _secret_hits(text):
    text = text.replace(f"={CUT}", " ").replace(f"//{CUT}@", "//")      # 기록에 적을 때 이미 값을 지운 자리. 같은 주소의 다른 칸은 그대로 본다
    hits = [(label, m.group(0)) for label, rx in SECRET_RES for m in rx.finditer(text)]
    for m in ASSIGN_RE.finditer(text):
        val = m.group(2).strip("\"',;")
        if val and not REF_RE.match(val):
            hits.append((ASSIGNED, m.group(0)))
    return hits


def _hits_in(name, text):
    """파일 하나의 비밀값 모양. npm의 두 파일은 {이름: 판}이라 jsonwebtoken 같은 꾸러미가 '비밀 이름에 값 대입'으로 보인다. 여기서는 토큰 꼴과 주소의 사용자 정보만 본다.
    적히는 값은 이름, 판, 공식 등록소의 주소, 지문뿐임을 npm_lock_problems가 따로 본다"""
    return [h for h in _secret_hits(text) if name not in ("package.json", "package-lock.json") or h[0] != ASSIGNED]


def _mask(hit):
    return hit[:6] + "…"


def _text(x):
    return isinstance(x, str) and x.strip() != ""


def _pos_int(x):
    return isinstance(x, int) and not isinstance(x, bool) and x >= 1


# ---------------------------------------------------------------- 만들기

def make_files(defn, rows, record_name="", written_at=None, at=None, repo=REPO, more=(), base=None, missed=True):
    """정의를 검사하고 통과하면 (묶음 폴더의 파일 {경로: 글}, 경고)를 만든다(쓰지 않음). 거부면 BundleError.
    more: 조사 기록이 여럿인 묶음의 나머지 기록 [(rows, written_at, 기록 파일 이름)].
    missed: 거짓이면 넷째 숫자가 없던 이전 판 모양으로(이전 판 폴더 검사에만 씀)."""
    more = [(tuple(m) + ("",))[:3] for m in more]
    problems, warnings = check_definition(defn, rows, written_at, repo, more, base)
    if at is not None and not valid_date(at):
        problems.append(f"센 시각 {at!r}이 날짜·시각(ISO 8601) 꼴이 아님")
    if any(name and CTRL_RE.search(name) for name in [record_name] + [m[2] for m in more]):
        problems.append("기록 파일 이름에 줄바꿈·제어 글자가 있음")
    if problems:
        raise BundleError(problems)
    multi = "runs" in defn
    recs = [(defn["run"] if not multi else _only_run(rows), rows, written_at, record_name)]
    recs += [(_only_run(r), r, w, n) for r, w, n in more]
    counts = [{"run": run, "record_file": name, "count": count_events(r, True, w)} for run, r, w, name in recs]
    if not missed:
        for x in counts:
            del x["count"]["missed"]
    if multi:                                     # 정의의 runs 차례로
        counts.sort(key=lambda x: defn["runs"].index(x["run"]))
    at = at or datetime.now().astimezone().isoformat(timespec="seconds")
    by_run = {run: {ev["seq"]: ev for _, ev, _ in r if ev} for run, r, _, _ in recs}
    comps, extra = [], {}
    listed = [x for c in defn["components"] for x in ({k: v for k, v in c.items() if k != "parts"}, *(_attached(c, p) for p in c.get("parts", [])))]
    for no, comp in enumerate(listed, 1):
        row = {"component_no": no, **comp}
        if "pick" in comp:
            run = comp["pick"].get("run", recs[0][0]) if multi else recs[0][0]
            events = by_run[run]
            names = {ev["item"]: ev["name"] for ev in events.values()
                     if ev["step"] in ("collect", "rescue") and ev.get("name")}
            ev = events[comp["pick"]["seq"]]
            row["picked"] = ({"run": run} if multi else {}) | {
                "seq": ev["seq"], "item": ev["item"], "item_name": names.get(ev["item"]),
                "reason": ev["reason"], "by": ev["by"], "at": ev["at"], "source": ev["source"]}
        if "repo_path" in comp:
            got = _repo_files(comp, repo)
            row["files"] = sorted(got)
            extra.update(got)
        comps.append(row)
    head = {"bundle": defn["bundle"], "version": defn["version"], "project": defn["project"]}
    if multi:
        head.update(runs=[x["run"] for x in counts], record_files=[x["record_file"] for x in counts])
    else:
        head.update(run=defn["run"], record_file=record_name)
    if defn.get("format", 1) >= 2:
        head = {"format": defn["format"], **head}
    example = None
    if defn.get("format", 1) >= 3 and "example" in defn:
        from .bundle_example import example_files, example_row
        example = example_row(defn, by_run)
        found, _ = example_files(defn["example"], base)
        for name, path in found:
            with open(path, encoding="utf-8") as f:
                extra[name] = f.read()
    comps, warnings, counts = _public(comps), _public(warnings), _public(counts)      # 여기부터는 적기만 한다
    proof_count = {"counts": counts} if multi else {"count": counts[0]["count"]}
    ex_proof = {"example": {k: example[k] for k in ("title", "data", "method", "metric") if k in example}} if example else {}
    practice = bool(example) and "service" not in example
    for k in ("no_example", "resolved", "python", "python_version", "locked", "everywhere", "container_python", "container_node"):
        if k in defn:
            head[k] = _public(defn[k])
    lock = _json(defn["npm_lock"]) if "npm_lock" in defn else None
    if lock:
        head["npm_lock"] = {"packages": len(defn["npm_lock"]["packages"]) - 1, "sha256": hashlib.sha256(lock.encode()).hexdigest()}
    ex_bundle = {"example": example} if practice else {"example": {k: v for k, v in example.items() if k not in ("data", "method", "metric")}
                 | {"data": [{"pick": _pick_ref(d["picked"]), "url": d["url"], "max_mb": d["max_mb"]} for d in example["data"]],
                    "method": [_pick_ref(p) for p in example["method"]],
                    "metric": [_pick_ref(p) for p in example["metric"]]}} if example else {}
    agents, agent_guide = _agent_files(head, comps, by_run, example) if defn.get("format", 1) >= 7 else ({}, [])
    files = {
        "docker-compose.yml": compose_text(head, comps),
        ".env.example": env_example(comps),
        "GUIDE.md": guide_text(head, comps, counts, warnings, example, _similar(defn, by_run), agent_guide),
        "PROOF.md": proof_md(head, comps, counts, at, example),
        "proof.json": _json({**head, "proof_counted_at": at, **proof_count,
                             "components": [{k: x[k] for k in ("component_no", "name", "kind", "picked") if k in x}
                                            for x in comps], **ex_proof}),
        "bundle.json": _json({**head, "status": "draft", "status_note": "뜨는지 검사(G8)를 하지 않아 draft",
                              "created_at": at, "proof": "proof.json", "guide": "GUIDE.md",
                              "components": [{k: v for k, v in x.items() if k != "picked"} for x in comps],
                              **ex_bundle, "warnings": warnings}),
        **agents,
        **(python_files(head, comps, example) if defn.get("format", 1) >= 8 else {}),
        **(npm_files(head, comps, example, lock) if defn.get("format", 1) >= 10 else {}),
        **extra,
    }
    if defn.get("format", 1) >= 6 and not multi:
        from . import slides, slides_6
        files["slides.html"] = (slides if defn["format"] >= 7 else slides_6).build([e for _, e, _ in rows if e], counts[0]["count"], setup=json.loads(files["bundle.json"]), private=True)
    found = [f"{name}에 비밀값처럼 보이는 글({label}: {_mask(hit)})"
             for name, text in files.items() for label, hit in _hits_in(name, text)]
    if found:
        raise BundleError(found + ["비밀값이 있어 아무 파일도 만들지 않음"])
    return files, warnings


def _public(x):
    """묶음 파일에 적을 글의 주소에서 로그인 정보와 열쇠를 뺀 것(이슈 #544). 비밀값 검사는 token= 은 막지만 key=, sig=, X-Amz-Signature= 는 지나간다.
    깔고 띄우는 데 쓰는 것(run, package, 파일 이름)은 확인한 주소(origin)만 고친다. 명령과 이미지를 바꾸면 돌지 않는다."""
    if isinstance(x, str):
        return public_urls(x)
    if isinstance(x, list):
        return [_public(v) for v in x]
    if not isinstance(x, dict):
        return x
    return {k: {**v, "origin": _public(v["origin"])} if k in ("run", "package") and isinstance(v, dict) and "origin" in v
            else v if k in ("run", "package", "files", "repo_path") else _public(v) for k, v in x.items()}


def _pick_ref(p):
    """묶음 파일에 적는 고름 참조. 여러 기록 묶음이면 어느 조사의 고름인지(run)도 남김(검토 1/2 지적 2:
    seq·item이 겹치는 두 기록을 가리지 못하던 것)."""
    return ({"run": p["run"]} if "run" in p else {}) | {"seq": p["seq"], "item": p["item"]}


def _only_run(rows):
    """검사를 통과한 여러 기록 묶음의 기록 하나: 그 기록의 run 이름(하나뿐임을 검사가 확인함)."""
    return next(ev["run"] for _, ev, _ in rows if ev)


def build(defn, rows, out_dir, record_name="", written_at=None, at=None, repo=REPO, more=(), base=None):
    """검사하고 모든 파일을 만들어 본 뒤 통과하면 묶음 폴더에 쓴다. 돌려줌: 경고 목록. 거부면 BundleError(아무것도 쓰지 않음)."""
    files, warnings = make_files(defn, rows, record_name, written_at, at, repo, more, base)
    for name, text in files.items():
        path = os.path.join(out_dir, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return warnings


def _json(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1) + "\n"


def _q(x):
    """YAML 스칼라: JSON 글은 YAML 1.2에서도 같은 값이라 그대로 쓴다."""
    return json.dumps(x, ensure_ascii=False)


def _qc(x):
    """컴포즈 값: $는 컴포즈가 설정값으로 바꾸므로 $$로 적어 글자 그대로 둔다."""
    if isinstance(x, list):
        return _q([s.replace("$", "$$") for s in x])
    return _q(x.replace("$", "$$"))


def compose_text(head, comps):
    out = [f"# {head['bundle']} v{head['version']} (조사 기록 {', '.join(_runs(head))}). python -m fogmap.bundle build 로 만듦",
           "# 비밀값은 여기 쓰지 않음. .env.example을 .env로 복사해 값을 채움", "services:"]
    svcs = [x for x in comps if x.get("run")]
    if boxed(head, comps):
        out += _box_services(head, comps)
    elif not svcs:
        if head.get("format", 1) >= 8:
            out.insert(-1, "# 띄울 컨테이너가 없어 비어 있음" + (". 라이브러리는 requirements.txt" if _pypi(comps) else ""))
        out[-1] = "services: {}"
    for x in svcs:
        r = x["run"]
        out.append(f"  {r['service']}:")
        out.append(f"    image: {_q(r['image'])}")
        if r.get("command"):
            out.append(f"    command: {_qc(r['command'])}")
        if r.get("ports"):
            out.append("    ports:")
            out += [f"      - {_q(_only_here(p) if head.get('format', 1) >= 4 else p)}" for p in r["ports"]]
        if r.get("env"):
            out.append("    environment:")
            out += [f"      {e}: {_q('${' + e + '}')}" for e in r["env"]]
        if r.get("profile"):
            out.append(f"    profiles: {_q([r['profile']])}")
        if r.get("volumes"):
            out.append("    volumes:")
            out += [f"      - {_q(v['name'] + ':' + v['target'])}" for v in r["volumes"]]
        out.append("    labels:")
        out.append(f"      fogmap.component: {_qc(x['name'])}")
        if x.get("picked"):
            run = x["picked"].get("run", head.get("run"))
            out.append(f"      fogmap.pick: {_qc(run + '#' + str(x['picked']['seq']))}")
    vols = sorted({v["name"] for x in svcs for v in x["run"].get("volumes", [])})
    if vols:
        out.append("volumes:")
        out += [f"  {_q(v)}: {{}}" for v in vols]          # true·null·001 같은 이름도 글로 읽히게
    return "\n".join(out) + "\n"


BOX_UP = "docker compose up --build"
BOX_WORK = {"python": "/work", "node": "/setup/work"}      # node 는 위로 올라가며 node_modules 를 찾아, 깔린 자리(/setup)의 아래여야 한다
BOX_WORDS = {"python": "파이썬", "node": "npm"}


def boxed(head, comps):
    """라이브러리가 깔린 이미지를 짓는 묶음인가(형식 9부터, 파이썬 꾸러미가 있을 때)"""
    return bool(boxes(head, comps))


def boxes(head, comps):
    """지을 이미지들 [(python 이나 node, 서비스 이름, Dockerfile의 이름)]. 하나면 setup, 둘이면 이름으로 가른다. 고른 컨테이너의 이름과 겹치지 않게"""
    fmt, used = head.get("format", 1), {x["run"]["service"] for x in comps if x.get("run")}
    kinds = (["python"] if fmt >= 9 and _pypi(comps) else []) + (["node"] if fmt >= 10 and _npm(comps) else [])
    out = []
    for n, kind in enumerate(kinds):
        base = f"setup-{kind}" if len(kinds) > 1 else "setup"
        name = next(x for x in (base, *(f"{base}-{i}" for i in range(2, len(used) + 3))) if x not in used)
        out.append((kind, name, "Dockerfile.node" if n else "Dockerfile"))
    return out


def _box_services(head, comps):
    keys = list(dict.fromkeys(k["name"] for x in comps for k in x.get("keys", [])))      # 바깥 API 처럼 까는 것이 없는 부품의 키도 이 안의 코드가 쓴다
    out = []
    for kind, name, file in boxes(head, comps):
        out += [f"  # 고른 {BOX_WORDS[kind]} 라이브러리를 깔 이미지. 옆의 {file}로 지음(아직 지어 보지 않음)", f"  {name}:",
                *(['    build: "."'] if file == "Dockerfile" else ['    build:', '      context: "."', f'      dockerfile: "{file}"']),
                *_waits(comps), *(["    environment:", *(f"      {k}: {_q('${' + k + '}')}" for k in keys)] if keys else [])]
    return out


def _waits(comps):
    """함께 뜨는 컨테이너가 시작된 뒤에 돈다. 프로필이 있는 것은 켤 때만 뜨므로 기다리지 않는다. 묶음에는 준비됐는지 보는 법(healthcheck)을 적는 칸이 없어 '시작됨'까지만 안다"""
    names = [x["run"]["service"] for x in comps if x.get("run") and not x["run"].get("profile")]
    return ["    depends_on:", *(x for n in names for x in (f"      {n}:", '        condition: "service_started"'))] if names else []


def profile_up(head, comps, profile):
    """그 프로필의 것만 켜는 줄. 라이브러리의 이미지를 짓는 묶음에서는 서비스의 이름을 적는다. 적지 않으면 setup 까지 짓고 예제를 돌린다"""
    names = [x["run"]["service"] for x in comps if x.get("run") and x["run"].get("profile") == profile] if boxed(head, comps) else []
    return " ".join([f"docker compose --profile {profile} up -d", *names])


def beside(comps):
    """고른 컨테이너만 띄우는 줄. 프로필이 있는 것은 켤 때만이라 뺀다. 없으면 None"""
    names = [x["run"]["service"] for x in comps if x.get("run") and not x["run"].get("profile")]
    return "docker compose up -d " + " ".join(names) if names else None


GPU_RE = re.compile(r"(?:torch|tensorflow|jax|jaxlib|vllm|bitsandbytes|xformers|flash-attn|deepspeed|cupy|cudf|cuml|nvidia|cuda|rapids)(?:-.*)?|.*-(?:gpu|cuda\w*|cu\d+)|cupy-.*")


def _gpu(head, comps):
    """그래픽카드를 쓸 수 있는 라이브러리. 고른 것에 없고 딸려 온 것에만 있으면 그 이름"""
    mine = [p["name"] for p in _pypi(comps) if GPU_RE.fullmatch(_pypi_norm(p["name"]))]
    return mine or [x["name"] for x in head.get("locked", []) if GPU_RE.fullmatch(_pypi_norm(x["name"]))][:3]


def _box_example(example, kind="python"):
    """그 이미지 안에서 돌릴 예제의 줄. 없거나 다른 이미지의 것이면 None"""
    return example["command"] if example and "service" not in example and example["command"][0] == kind else None


def dockerfile(head, comps, example=None):
    """고른 파이썬 라이브러리가 깔린 이미지를 짓는 법. 비밀값은 넣지 않는다(.env 는 .dockerignore 가 막고, 값은 컴포즈가 돌 때 넘긴다)"""
    run = _box_example(example)
    out = ["# 고른 파이썬 라이브러리를 깔 이미지. 짓고 돌리기: docker compose up --build", "# 아직 지어 보거나 띄워 보지 않음. 공식 파이썬 이미지에서 시작"]
    if gpu := _gpu(head, comps):
        out += [f"# 그래픽카드를 쓰려면({', '.join(gpu)}) 바탕 이미지(FROM 줄)를 그것에 맞는 것으로 바꿔야 함. 이대로는 그래픽카드 없이 돎"]
    out += [f"FROM python:{head['container_python']}-slim", "", "WORKDIR /setup", "RUN useradd --create-home app && chown app /setup", "",
            "COPY requirements.txt ./", "RUN pip install --no-cache-dir -r requirements.txt", ""]
    if run:
        out += ["COPY --chown=app files/example ./files/example", ""]
    return "\n".join([*out, "# 뿌리 권한이 아닌 사용자로 돎", "USER app", f"CMD {json.dumps(run or ['python', '-m', 'pip', 'check'], ensure_ascii=False)}"]) + "\n"


def node_dockerfile(head, comps, example=None):
    """고른 npm 라이브러리가 깔린 이미지를 짓는 법. 공식 이미지에 든 node 사용자로 돈다"""
    run, file = _box_example(example, "node"), next(f for k, _, f in boxes(head, comps) if k == "node")
    lock = bool(head.get("npm_lock"))
    out = [f"# 고른 npm 라이브러리를 깔 이미지. 짓고 돌리기: {BOX_UP}", "# 아직 지어 보거나 띄워 보지 않음. 공식 Node.js 이미지에서 시작", f"FROM node:{head['container_node']}-slim", "",
           "WORKDIR /setup", "RUN chown node /setup", "", f"COPY package.json {'package-lock.json ' if lock else ''}./", f"RUN {npm_way(head)} --no-audit --no-fund", ""]
    if run:
        out += ["COPY --chown=node files/example ./files/example", ""]
    return "\n".join([*out, "# 뿌리 권한이 아닌 사용자로 돎", "USER node", f"CMD {json.dumps(run or ['npm', 'ls'], ensure_ascii=False)}"]) + "\n"


def npm_way(head):
    """npm 꾸러미를 까는 줄. 형식 10부터 package.json으로 깔고, 잠금 파일이 있으면 그대로 깖. 앞 형식은 None"""
    return None if head.get("format", 1) < 10 else "npm ci" if head.get("npm_lock") else "npm install"


def npm_files(head, comps, example=None, lock=None):
    """npm 꾸러미의 파일(형식 10부터). 이미지를 지을 때 보이는 파일의 목록도 여기서 다시 적는다. 꾸러미가 없으면 없다"""
    from .resolve import package_json
    mine = _npm(comps)
    if not mine:
        return {}
    file = next(f for k, _, f in boxes(head, comps) if k == "node")
    seen = [*(["requirements.txt"] if _pypi(comps) else []), "package.json", *(["package-lock.json"] if lock else []), "files/example"]
    return {"package.json": _json(package_json({p["name"]: p["version"] for p in mine})), **({"package-lock.json": lock} if lock else {}), file: node_dockerfile(head, comps, example),
            ".dockerignore": "# 이미지를 지을 때 이것들만 봄. 비밀값이 든 .env가 이미지로 들어가지 않게\n*\n" + "".join(f"!{x}\n" for x in seen)}


def _box_guide(head, comps, example):
    """가이드 '까는 법'의 첫 길: 컨테이너로"""
    made, others = boxes(head, comps), [x["run"]["service"] for x in comps if x.get("run") and not x["run"].get("profile")]
    ran = any(_box_example(example, kind) for kind, _, _ in made)
    out = ["", "## 까는 법", "", "두 길 가운데 하나만 하면 됨.", "", "### 컨테이너로 (도커가 있을 때)", ""]
    if any(x.get("keys") or (x.get("run") or {}).get("env") for x in comps):
        out += ["먼저 `.env.example`을 `.env`로 복사하고 아래 '필요한 계정과 키'의 값을 채움. 값은 이미지에 들어가지 않고 돌 때만 넘어감.", ""]
    out += ["```", BOX_UP, "```", "", "**아직 지어 보거나 띄워 보지 않음.** 처음 지을 때 멈출 수 있고, 그러면 나온 글을 쓰던 AI에게 보여 주고 고쳐 달라고 하면 됨.", "",
            ", ".join(f"`{f}`" for _, _, f in made) + "로 라이브러리가 깔린 이미지를 짓고(처음에는 몇 분), " + ("첫 작업 예제를 한 번 돌리고 끝남." if ran else "깔린 판이 서로 맞는지 확인하고 끝남.")
            + (f" 이미지는 둘: 파이썬 `{made[0][1]}`, npm `{made[1][1]}`." if len(made) > 1 else "")
            + (f" 고른 컨테이너({', '.join(others)})도 함께 뜸." if others else "")
            + (" 예제는 그것이 시작된 뒤에 돌지만, 안이 다 준비될 때까지 기다리지는 않음. 연결하지 못해 끝나면 " + ", ".join(f"`docker compose run --rm {n}`" for _, n, _ in made) + "로 다시 돌림." if beside(comps) else ""), "",
            f"내 코드를 그 안에서 돌리기(이 폴더의 파일이 {' 또는 '.join('`' + BOX_WORK[k] + '`' for k, _, _ in made)}로 보임):", "", "```",
            *(f'docker compose run --rm -v "${{PWD}}:{BOX_WORK[k]}" -w {BOX_WORK[k]} {name} ' + ("python 내파일.py" if k == "python" else "node 내파일.mjs") for k, name, _ in made), "```"]
    if head.get("locked") and not head.get("everywhere"):
        out += ["", "`requirements.txt`는 이 셋업을 만든 PC의 운영체제에서 푼 것이라, 컨테이너(리눅스)에서 짓다가 없는 꾸러미로 멈출 수 있음. 그러면 '딸려 온 것' 아래의 줄을 지우고 다시 지음."]
    if gpu := _gpu(head, comps):
        out += ["", f"그래픽카드를 쓸 수 있는 라이브러리({', '.join(map(_code, gpu))})가 있음. 이 이미지는 그래픽카드 없이 도는 것이라, 쓰려면 `Dockerfile`의 바탕 이미지(FROM 줄)를 바꿔야 함. "
                "어느 이미지가 맞는지는 확인하지 않아 적지 않음."]
    if npm_way(head) == "npm install" and _npm(comps):
        out += ["", "npm 꾸러미가 딸려 오는 것까지 함께 풀리는지는 보지 못해 잠금 파일(`package-lock.json`)이 없음. 지을 때마다 딸려 오는 것의 판이 달라질 수 있음."]
    inside = {"pypi", *(["npm"] if head.get("format", 1) >= 10 else [])}
    left = [x["name"] for x in comps if not x.get("run") and (x.get("package") or {}).get("registry") not in inside]
    if left:
        out += ["", f"이미지에 넣지 않은 것: {', '.join(map(_md, left))}. 쓰던 AI에 등록하거나, 기기에 직접 깔거나, 따로 받는 것이라 이 이미지에는 들지 않음. 쓰는 법은 아래에 있음."]
    if any(x.get("form") in ("mcp_server", "skill") and x.get("package") for x in comps):
        out += ["", "MCP 서버와 스킬은 이미지에 깔려도 쓰던 AI에 등록하는 일은 따로 해야 함."]
    return out


def _only_here(port):
    """이 PC에서만 열리는 포트. 호스트 포트를 안 적은 것은 빈 채로 두어 도커가 고르게 한다."""
    return port if port.startswith(HERE + ":") else f"{HERE}:{port}" if ":" in port else f"{HERE}::{port}"


def env_example(comps):
    out = ["# 필요한 설정 이름. 값은 받은 사람이 채움(이 파일에는 값을 쓰지 않음)"]
    seen = set()
    for x in comps:
        keys = {k["name"]: k for k in x.get("keys", [])}
        for e in [*(x.get("run") or {}).get("env", []), *keys]:
            if e not in seen:
                seen.add(e)
                out.append(f"# {x['name']}")
                if e in keys:
                    out.append(f"# 받는 곳: {keys[e]['url']}")
                out.append(f"{e}=")
    return "\n".join(out) + "\n"


_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]()<>#+!|~&])")


def _md(s):
    """마크다운 글 안(줄 머리가 아닌 곳): 서식·링크·HTML이 되지 않게 특수 글자를 \\로 이스케이프."""
    return _MD_SPECIAL.sub(r"\\\1", str(s))


def _code(s):
    """인라인 코드: 글 안의 가장 긴 ` 줄보다 하나 긴 울타리로 감쌈."""
    s = str(s)
    n = max((len(m) for m in re.findall(r"`+", s)), default=0) + 1
    pad = " " if s.startswith("`") or s.endswith("`") else ""
    return "`" * n + pad + s + pad + "`" * n


def _three_lines(c):
    """세 숫자 줄. 숫자는 모두 count 결과에서."""
    s, t = c["three"]["seen"], c["three"]
    out = [f"- ① 범위 안에서 본 수: {s['read']:,} / {s['in_scope']:,} ({_pct(s['rate'])})"]
    if not t["overlap"]:
        out.append("- ② 다른 목록과 겹침: 맞춰 본 목록 없음")
    for name, v in t["overlap"].items():
        out.append(f"- ② 다른 목록과 겹침({_md(name)}): {v['found']:,} / {v['entries']:,} ({_pct(v['rate'])})")
    names = ", ".join(_md(n) for n in t["unexplored"]["names"]) or "없음"
    out.append(f"- ③ 어느 목록에도 없는 곳(이름만 앎): {t['unexplored']['count']:,}곳({names})")
    return out


def _runs(head):
    return head["runs"] if "runs" in head else [head["run"]]


def _similar(defn, by_run):
    """가이드 맨 위의 두 칸(형식 5부터). 조사 기록이 여럿이면 기록마다."""
    if defn.get("format", 1) < 5:
        return []
    from . import alike
    return [x for run, events in by_run.items()
            for x in ([f"조사 기록 {_md(run)}", ""] if len(by_run) > 1 else []) + alike.lines([events[n] for n in sorted(events)], _md)]


def _agent_files(head, comps, by_run, example):
    """(쓰던 AI가 저절로 읽는 파일, 가이드에 넣는 그 절)(형식 7부터). 고른 것의 자리와 목적은 조사 기록에서."""
    from . import agent_files
    from .record import ALL_SLOTS
    purposes, places, left = [], {}, []
    inside = {(x["picked"].get("run", head.get("run")), x["picked"]["item"]) for x in comps if x.get("picked")}
    for run, events in by_run.items():
        ordered = [events[n] for n in sorted(events)]
        purposes += [e["plan"]["purpose"] for e in ordered if e["step"] == "scope" and e.get("plan")][-1:]
        names = {e["item"]: e["name"] for e in ordered if e["step"] in ("collect", "rescue") and e.get("name")}
        last = {e["item"]: e for e in ordered if e["step"] == "pick"}
        for item, e in sorted(last.items()):
            if e["result"] == "picked":
                places[run, item] = e.get("slot")
                if (run, item) not in inside:
                    left.append({"place": ALL_SLOTS.get(e.get("slot"), "고른 것"), "name": names.get(item) or f"항목 {item}"})
    rows, servers = [], []
    for x in comps:
        slot = places.get((x["picked"].get("run", head.get("run")), x["picked"]["item"])) if x.get("picked") else None
        package, run = x.get("package"), x.get("run")
        rows.append({"place": ALL_SLOTS.get(slot) or (FORM_NAMES[x["form"]] if x.get("form") else KIND_NAMES[x["kind"]]), "name": x["name"], "use": x.get("use"),
                     "version": run["image"] if run else _pkg_spec(package, 3) if package else None})
        if x.get("form") == agent_files.SERVER:
            servers.append({"name": x["name"], "url": x["source"].get("url"), "run": run, "keys": [k["name"] for k in x.get("keys", [])]})
    packages, up = [x["package"] for x in comps if x.get("package")], [x["run"] for x in comps if x.get("run")]
    profiles = sorted({r["profile"] for r in up if r.get("profile")})
    launch = [beside(comps)] if boxed(head, comps) and beside(comps) else [] if boxed(head, comps) else ["docker compose up -d"] if up else []
    commands = commands_of(head, comps) + launch + [profile_up(head, comps, p) for p in profiles]
    if example:
        from .bundle_example import run_line, service_line
        expect = ", ".join(f"{_code(e['key'])} {e['min']:g} ~ {e['max']:g}" for e in example["expect"])
        check = {"command": service_line(example, comps) if "service" in example else run_line(example),
                 "expect": "첫 작업 예제. " + (f"서비스 {_code(example['service'])}의 컨테이너 안에서 돎. " if "service" in example else "") + f"끝에 나오는 JSON이 이 범위면 맞음: {expect}."}
    elif any(p["registry"] == "pypi" for p in packages):
        check = {"command": ".venv\\Scripts\\python -m pip check", "expect": "부딪치는 판이 없으면 맞음."}
    elif packages:
        check = {"command": "npm ls", "expect": "빠지거나 어긋난 판이 없으면 맞음."}
    elif up:
        check = {"command": "docker compose ps", "expect": "모두 떠 있으면 맞음."}
    else:
        check = {"why": head.get("no_example") or "깔거나 띄우는 것이 없음"}
    return agent_files.build(f"{head['bundle']} v{head['version']}", _public(purposes), rows, commands, check, servers, left=_public(left)), agent_files.guide_lines(servers)


def guide_text(head, comps, counts, warnings, example=None, similar=(), agent_guide=()):
    out = [f"# {_md(head['bundle'])} v{head['version']} 가이드", "",
           f"프로젝트 {_md(head['project'])}, 조사 기록 {', '.join(_md(r) for r in _runs(head))}에서 고른 것으로 "
           "만든 환경 묶음.", "", *similar]
    practice = bool(example) and "service" not in example
    if example and not practice:
        from .bundle_example import guide_lines
        out += guide_lines(example, comps, inside=head.get("format", 1) >= 7)
    out += ["## 들어 있는 것", "",
           "| 이름 | 종류 | 출처 등급 | 판 | 고른 이유 |", "|---|---|---|---|---|"]
    for x in comps:
        kind = KIND_NAMES[x["kind"]] + (f"({FORM_NAMES[x['form']]})" if x.get("form") else "")
        grade = GRADES[x["source"]["grade"]]
        if x["source"].get("url"):
            grade += f" [출처](<{x['source']['url']}>)"
        if x.get("run"):
            ver = _code(x["run"]["image"])
        elif x.get("repo_path"):
            ver = "이 저장소 " + _code(x["repo_path"])
        elif x.get("package"):
            ver = f"{x['package']['registry']} " + _code(_pkg_spec(x["package"], 3))
        else:
            ver = "컨테이너 없음"
        if x.get("picked"):
            why = _md(x["picked"]["reason"])
            if "runs" in head:
                why += f" (조사 {_md(x['picked']['run'])})"
        elif x.get("repo_path"):
            why = "이 저장소가 가진 것(고름 면제)"
        elif x["kind"] == PART:
            why = _md(x["use"]) + " (조사에서 고른 것이 아니라 셋업을 만든 AI가 적음)"
        else:
            why = "고름 사건 없음"
        out.append(f"| {_md(x['name'])} | {kind} | {grade} | {ver.replace('|', chr(92) + '|')} | {why} |")
    confirmed = [x for x in comps if x.get("confirmed")]
    if confirmed:
        out += ["", "묶을 때 확인한 것(위 '고른 이유'는 조사 기록 그대로, 아래는 묶음 정의에 적은 뒤의 확인):"]
        out += [f"- {_md(x['name'])}: {_md(x['confirmed'])}" for x in confirmed]
    if boxed(head, comps):
        out += _box_guide(head, comps, example)
        if any((x.get("run") or {}).get("ports") for x in comps):
            out += ["", "포트는 이 PC에서만 열림(`127.0.0.1`). 다른 기기에서도 보려면 비밀번호를 건 뒤 `docker-compose.yml`에서 그 앞부분을 지움."]
    elif any(x.get("run") for x in comps):
        out += ["", "## 띄우는 법", "",
                "1. `.env.example`을 `.env`로 복사하고 아래 '필요한 계정과 키'의 값을 채움",
                "2. `docker compose config -q`로 파일이 맞는지 확인",
                "3. `docker compose up -d`로 띄움"]
        if head.get("format", 1) >= 4 and any((x.get("run") or {}).get("ports") for x in comps):
            out += ["", "포트는 이 PC에서만 열림(`127.0.0.1`). 다른 기기에서도 보려면 비밀번호를 건 뒤 `docker-compose.yml`에서 그 앞부분을 지움."]
    else:                    # 빈 컴포즈를 띄우라고 하지 않게(#295, 실제로 돌려 본 조사에서 나옴)
        out += ["", "## 까는 법", "", "컨테이너로 띄우는 것이 없어 도커는 필요 없음."]
    profiles = sorted({x["run"]["profile"] for x in comps if (x.get("run") or {}).get("profile")})
    if profiles:
        out += [""] if boxed(head, comps) else []
        out.append(("프로필이 있는 것은 켤 때만: " if boxed(head, comps) else "4. 프로필이 있는 것은 켤 때만: ") + ", ".join(f"`{profile_up(head, comps, p)}`" for p in profiles))
    vols = [(x, v) for x in comps for v in (x.get("run") or {}).get("volumes", [])]
    if vols:
        out += ["", "붙이는 저장 공간(컨테이너를 지워도 남음. `docker compose down -v`로 함께 지움):"]
        out += [f"- {_code(v['name'])} → {_code(v['target'])} ({_md(x['name'])})" for x, v in vols]
    pkgs = [x for x in comps if x.get("package")]
    if pkgs:
        if boxed(head, comps):
            out += ["", "### 이 PC에 바로"] + (["", f"함께 쓰는 컨테이너만 띄우기: `{beside(comps)}`"] if beside(comps) else [])
        out += ["", "설치하는 라이브러리·패키지(판 고정):"]
        filed = head.get("format", 1) >= 8          # 파이썬 것은 파일 하나로 함께 깐다. 낱개로 까는 줄을 두지 않는다
        out += [f"- {_md(x['name'])}: {_code(_pkg_spec(x['package'], 3 if filed and (x['package']['registry'] == 'pypi' or npm_way(head)) else 2))}" for x in pkgs]
        if head.get("resolved"):
            out += ["", _md(head["resolved"])]
        out += _install_from_file([x["package"] for x in pkgs], head.get("python"), npm_way(head), venv_python(head), head.get("container_python") if head.get("format", 1) >= 10 else None) if filed else _install_at_once([x["package"] for x in pkgs], head.get("python"))
    nocon = [x for x in comps if not x.get("run")]
    if nocon:
        out += ["", "컨테이너 없이 쓰는 것:"]
        for x in nocon:
            line = f"- {_md(x['name'])}: {_md(x.get('use', '쓰는 법 기록 없음'))}"
            if x.get("files"):
                line += " (묶음 안 " + ", ".join(_code(p) for p in x["files"]) + ")"
            out.append(line)
    con_use = [x for x in comps if x.get("run") and x.get("use")]
    if con_use:
        out += ["", "쓰는 법:"]
        out += [f"- {_md(x['name'])}: {_md(x['use'])}" for x in con_use]
    if practice:
        from .bundle_example import practice_lines
        out += practice_lines(example)
    elif head.get("no_example"):
        out += ["", "## 처음 해 볼 것", "", f"돌려 볼 예제 없음. 까닭: {_md(head['no_example'])}"]
    origins = _origin_lines(comps)
    if origins:
        out += ["", "## 확인한 공식 주소", "", "이미지·패키지마다 묶음 정의에 적은 공식 주소와 본 날짜.", ""] + origins
    out += ["", "## 필요한 계정과 키", ""]
    envs = [(x["name"], e) for x in comps for e in (x.get("run") or {}).get("env", []) if e not in {k["name"] for k in x.get("keys", [])}]
    keys = {}
    for x in comps:                               # 두 구성이 같은 키를 쓰면 한 줄로
        for k in x.get("keys", []):
            keys.setdefault(k["name"], (k, []))[1].append(x["name"])
    out += [f"- `{e}`: {_md(n)}" for n, e in envs]
    out += [f"- `{k['name']}`: {_md(', '.join(names))}. [받는 곳](<{k['url']}>)" + (f". {_md(k['note'])}" if k.get("note") else "") for k, names in keys.values()]
    if keys:
        out += ["- 채우는 법: `.env.example`을 `.env`로 복사해 값을 적음. 컨테이너가 아닌 프로그램은 `.env`를 저절로 읽지 않으니 "
                "환경 변수로 넣거나 코드에서 읽음. `.env`는 저장소에 올리지 않음"]
    free = [x["name"] for x in comps if x.get("keys") == [] and not (x.get("run") or {}).get("env")]
    if free:
        out.append("- 키 없이 쓰는 것(셋업을 만든 AI가 적음): " + ", ".join(_md(n) for n in free))
    # 묶음이 아는 것은 컨테이너에 넣는 이름뿐이다. 웹 서비스와 라이브러리도 가입이나 키가 필요할 수 있어 '없음'이라고 하지 않는다
    unknown = [x for x in nocon if not x.get("repo_path") and "keys" not in x]
    if unknown and head.get("format", 1) >= 4:
        out.append("- 계정이나 키가 필요한지 확인하지 않은 것: " + ", ".join(_md(x["name"]) for x in unknown) + ". 위의 쓰는 법과 출처 페이지를 볼 것")
    elif unknown:
        out.append("- 컨테이너 없이 쓰는 것에 계정이나 키가 필요한지는 이 묶음이 확인하지 않음. 위 '컨테이너 없이 쓰는 것'의 쓰는 법과 출처 페이지를 볼 것")
    elif not envs and not keys and not free:
        out.append("- 없음")
    if agent_guide:
        out += ["", *agent_guide][:-1]
    out += ["", "## 어떻게 골랐나", ""]
    if "runs" in head:
        out += ["조사 기록마다 따로 센 숫자(합치지 않음).", ""]
    for x in counts:
        c, f = x["count"], x["count"]["flow"]
        out += [f"조사 기록 {_md(x['run'])}의 숫자(`python -m fogmap count`와 같은 값).", ""]
        out += _three_lines(c)
        out += [f"- 흐름: 후보 {f['candidates']:,}, 읽음 {f['read']:,}, 쓸모 {f['useful']:,}, 고름 {c['picks']['count']:,}",
                ""]
    out += ["고른 이유와 계보, 전체 흐름은 `PROOF.md`.", "", "## 확인하지 않은 것", "",
            "- 뜨는지 검사(G8)는 하지 않음. 묶음 판은 draft"]
    if practice:
        out.append("- 첫 작업 예제는 AI가 쓴 코드이고 이 셋업을 만들 때 돌려 보지 않음. 코드 글에서 셋업 밖의 꾸러미, 인터넷, 키를 쓰는 곳이 "
                   "없는지만 봄. 꾸러미가 안에서 하는 일은 보지 못함")
    elif example:
        out.append("- 첫 작업 예제를 실제로 돌려 기대 결과가 나오는지는 이 명령이 보지 않음(띄우기 검사가 봄). "
                   "받는 자료 주소는 조사 기록의 출처와 대조만 하고 열어 보지 않음. 자료 크기 한도는 정의에 적은 값이고 "
                   "실제로 받은 양을 재지 않음")
    out.append("- 출처 등급은 묶음 정의에 적힌 값. 공식 저장소를 열어 다시 확인하지 않음")
    if any((x.get("run") or {}).get("command") for x in comps):
        out.append("- 실행 명령 인자 안의 글은 검사에 한계가 있음. 코드 글을 넘기는 꼴(sh -c, python -c 등)과 "
                   "비밀 인자 모양만 막고, 프로그램이 인자를 어떻게 읽는지는 확인하지 않음")
    if origins:
        out.append("- 확인한 공식 주소와 본 날짜는 묶음 정의에 적힌 값. 이 명령이 그 주소를 열어 다시 확인하지 않음")
    out += [f"- 경고: {_md(w)}" for w in warnings]
    return "\n".join(out) + "\n"


def _origin_lines(comps):
    out = []
    for x in comps:
        r = x.get("run") or {}
        if r.get("origin"):
            o = r["origin"]
            out.append(f"- {_md(x['name'])}: 이미지 {_code(r['image'])}, [확인한 곳](<{o['url']}>), 본 날짜 {o['seen']}"
                       )
        if x.get("package"):
            p, o = x["package"], x["package"]["origin"]
            out.append(f"- {_md(x['name'])}: 패키지 {p['registry']} {_code(_pkg_spec(p, 3))}, "
                       f"[확인한 곳](<{o['url']}>), 본 날짜 {o['seen']}")
    return out


def commands_of(head, comps):
    """그 묶음의 꾸러미를 이 PC에 까는 명령들. 가이드, AGENTS.md, 지도, 슬라이드가 함께 쓴다. head: 정의나 bundle.json"""
    return install_commands([x["package"] for x in comps if x.get("package")], head.get("python"), head.get("format", 1) >= 8, npm_way(head), venv_python(head))


def venv_python(head):
    """가상환경을 만들 파이썬 판(형식 10부터). 모르거나 앞 형식이면 None이고, 그때는 그 PC의 python으로 만든다"""
    return head.get("python_version") if head.get("format", 1) >= 10 else None


def install_commands(packages, python=None, filed=False, npm=None, version=None):
    """꾸러미를 셋업 폴더에 까는 명령들. 파이썬은 새 가상환경에. python: 가상환경을 만들 명령(처음 값 python). filed: requirements.txt로 깖(형식 8부터). npm: package.json으로 까는 줄(형식 10부터). version: 그 판의 파이썬으로 만들고, 깔기 전에 판을 본다(형식 10부터)."""
    py, js = ([_pkg_spec(p, 3) for p in packages if p["registry"] == r] for r in ("pypi", "npm"))
    venv = [f"py -{version} -m venv .venv", ".venv\\Scripts\\python --version"] if version else [f"{python or 'python'} -m venv .venv"]
    return (([*venv, ".venv\\Scripts\\python -m pip install " + ("-r requirements.txt" if filed else " ".join(dict.fromkeys(py)))] if py else [])
            + ([npm or "npm install " + " ".join(dict.fromkeys(js))] if js else []))


def _install_at_once(packages, python=None):
    """파이썬 꾸러미를 새 가상환경에 한 줄로. 하나씩 깔면 뒤의 것이 앞의 판을 바꿔 놓을 수 있다."""
    commands = install_commands([p for p in packages if p["registry"] == "pypi"], python)
    if not commands:
        return []
    return ["", "파이썬 꾸러미를 이 폴더의 새 가상환경에 한 번에 설치(쓰던 파이썬은 바뀌지 않음):", "", "```", *commands, "```", "",
            "macOS와 Linux에서는 `.venv\\Scripts\\python` 자리에 `.venv/bin/python`."]


def _install_from_file(packages, python=None, way=None, version=None, solved=None):
    """requirements.txt로 까는 두 길(형식 8부터). version: 가상환경을 만들 판. solved: 그것을 모를 때 풀어 본 판(형식 10부터). uv로 만든 가상환경에는 pip이 없어 확인하는 명령도 따로 적는다."""
    commands = install_commands([p for p in packages if p["registry"] == "pypi"], python, True, version=version)
    npm = install_commands([p for p in packages if p["registry"] == "npm"], npm=way)
    npm = ["", ("npm 꾸러미는 `package.json`에 있음. " if way else "npm 꾸러미를 ") + "이 폴더에 한 번에 설치(Node.js가 있어야 함):", "", "```", *npm, "```"] if npm else []
    if not commands:
        return npm
    return ["", "파이썬 꾸러미는 `requirements.txt`에 있음. 이 폴더의 새 가상환경에 한 번에 설치(쓰던 파이썬은 바뀌지 않음).", "",
            "uv가 있으면(확인은 `uv pip check`):", "", "```", "uv venv", "uv pip install -r requirements.txt", "```", "", f"uv가 없으면(파이썬 {version}이 깔려 있어야 함):" if version else "uv가 없으면:", "", "```", *commands, "```", "",
            *([f"둘째 줄에서 `Python {version}`으로 시작하는 글이 나와야 함. **다르면 셋째 줄로 가지 않음**: `requirements.txt`는 파이썬 {version}에서 풀어 판을 고정한 것이라 다른 판에서는 설치가 멈출 수 있음. "
               f"`py`가 없다고 나오면 `python --version`이 {version}인지 보고 첫 줄을 `python -m venv .venv`로 바꿈.", "",
               f"macOS와 Linux에서는 첫 줄을 `python{version} -m venv .venv`로 바꾸고, `.venv\\Scripts\\python` 자리에 `.venv/bin/python`."] if version
              else [*([f"풀어 본 판은 파이썬 {solved}. `python --version`이 이와 다르면 설치가 멈출 수 있음.", ""] if solved else []), "macOS와 Linux에서는 `.venv\\Scripts\\python` 자리에 `.venv/bin/python`."]), *npm]


def _from(registry, comps):
    return [x["package"] for x in comps if isinstance(x.get("package"), dict) and x["package"].get("registry") == registry]


def _pypi(comps):
    return _from("pypi", comps)


def _npm(comps):
    return _from("npm", comps)


def python_files(head, comps, example=None):
    """파이썬 꾸러미의 파일(형식 8부터): requirements.txt와, 풀어 본 파이썬 판을 알면 .python-version. 형식 9부터 Dockerfile과 .dockerignore. 꾸러미가 없으면 없다."""
    mine = _pypi(comps)
    if not mine:
        return {}
    chosen = {_pypi_norm(p["name"]): f"{p['name']}=={p['version']}" for p in mine}
    along = sorted(f"{x['name']}=={x['version']}" + (f" ; {x['marker']}" if x.get("marker") else "") for x in head.get("locked", []) if _pypi_norm(x["name"]) not in chosen)
    version = head.get("python_version")
    first, *rest = ([f"# 딸려 오는 것까지 판을 고정함({f'파이썬 {version}에서 ' if version else ''}uv로 풀어 본 결과. 깔아 보지는 않음)",
            "# 윈도, 맥, 리눅스에서 모두 맞게 풂. 한 곳에서만 필요한 것에는 조건(;)이 붙음" if head.get("everywhere") else "# 다른 운영체제나 파이썬 판에서는 딸려 오는 것이 다를 수 있음"] if "locked" in head
           else ["# 고른 것만 판을 고정함. 딸려 오는 것은 풀어 보지 못해 깔 때 정해짐(까닭은 GUIDE.md)"])
    out = [first, CODING, *rest, "", "# 고른 것", *sorted(chosen.values())] + (["", "# 딸려 온 것(고른 것이 함께 까는 것)", *along] if along else [])
    box = {"Dockerfile": dockerfile(head, comps, example), ".dockerignore": DOCKERIGNORE} if head.get("format", 1) >= 9 else {}
    return {"requirements.txt": "\n".join(out) + "\n"} | ({".python-version": version + "\n"} if version else {}) | box


def _pkg_spec(p, i):
    """REGISTRIES의 i번째 틀(2 설치 줄, 3 이름과 판)에 패키지 이름과 판을 넣음."""
    return REGISTRIES[p["registry"]][i].format(name=p["name"], version=p["version"])


def proof_md(head, comps, counts, at, example=None):
    multi = "runs" in head
    if multi:
        made = ", ".join(_md(x["run"]) + (f" ({_code(x['record_file'])})" if x["record_file"] else "") for x in counts)
    else:
        made = _md(head["run"]) + (f" ({_code(head['record_file'])})" if head["record_file"] else "")
    out = [f"# {_md(head['bundle'])} v{head['version']} 증명 묶음", "",
           f"이 묶음을 만든 조사 기록: {made}",
           f"센 시각: {_md(at)}. 묶음 판에 고정한 값이라 기록이 뒤에 바뀌어도 이 숫자는 바뀌지 않음(SD_03 2-3).", "",
           "## 세 숫자", ""]
    if multi:
        out += ["조사 기록마다 따로 센 숫자(합치지 않음).", ""]
        for x in counts:
            out += [f"### 조사 기록 {_md(x['run'])}", ""] + _three_lines(x["count"]) + [""]
        out.pop()
    else:
        out += _three_lines(counts[0]["count"])
    out += ["", "## 구성마다 고른 근거", ""]
    for x in comps:
        p = x.get("picked")
        if p:
            run = p.get("run", head.get("run"))
            out.append(f"- {_md(x['name'])}: 고름 사건 {_md(run)}#{p['seq']}, 항목 {p['item']}"
                       f"({_md(p['item_name'])}), {_md(p['by'])}, {_md(p['at'])}. 이유: {_md(p['reason'])}")
        elif x.get("repo_path"):
            out.append(f"- {_md(x['name'])}: 고름 사건 없음, 이 저장소의 {_code(x['repo_path'])}({KINDS[x['kind']]})")
        else:
            out.append(f"- {_md(x['name'])}: 고름 사건 없음({KIND_NAMES[x['kind']]})")
        if x.get("confirmed"):
            out.append(f"  - 묶을 때 확인한 것(기록이 아니라 묶음 정의): {_md(x['confirmed'])}")
    if example and "service" in example:
        from .bundle_example import proof_lines
        out += [""] + proof_lines(example, head)
        out.pop()
    out += ["", "## 흐름과 세 숫자 전체", ""]
    for x in counts:
        text = report(x["count"])
        fence = "`" * max(3, max((len(m) for m in re.findall(r"`+", text)), default=0) + 1)
        if multi:
            out += [f"### 조사 기록 {_md(x['run'])}", ""]
        out += [fence, text, fence, ""]
    out.pop()
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- 폴더 검사

def parse_compose(text):
    """이 모듈이 쓰는 YAML 부분집합(들여쓰기 두 칸, 키: JSON 값, - JSON 값, 줄 전체 주석)을 읽는다.
    자식은 부모 키보다 정확히 두 칸 더 들여 쓰고, 값이 있는 키 아래에는 더 들여 쓴 줄이 올 수 없다.
    어긋나면 ValueError(줄 번호와 함께)."""
    root = {}
    stack = [(0, root)]           # (자식 줄의 들여쓰기, 담는 곳)
    pending = None                # 값 없이 끝난 키: (그 키의 들여쓰기, 부모, 키)
    for no, line in enumerate(text.split("\n"), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        ind = len(line) - len(line.lstrip(" "))
        if "\t" in line[:ind + 1] or ind % 2:
            raise ValueError(f"{no}줄: 들여쓰기가 공백 두 칸 단위가 아님")
        body = line[ind:]
        if pending:
            pind, parent, key = pending
            if ind != pind + 2:
                raise ValueError(f"{no}줄: {key} 아래 줄은 {pind + 2}칸 들여써야 함")
            parent[key] = [] if body.startswith("- ") else {}
            stack.append((ind, parent[key]))
            pending = None
        while len(stack) > 1 and ind < stack[-1][0]:
            stack.pop()
        if ind != stack[-1][0]:
            raise ValueError(f"{no}줄: 들여쓰기가 맞지 않음(값이 있는 키 아래이거나 부모보다 두 칸이 아님)")
        cur = stack[-1][1]
        if body.startswith("- "):
            if not isinstance(cur, list):
                raise ValueError(f"{no}줄: 목록이 올 자리가 아님")
            cur.append(_scalar(body[2:], no))
            continue
        m = re.match(r'^([A-Za-z0-9_.-]+|"(?:[^"\\]|\\.)*"):(?: (.*))?$', body)
        if not m or not isinstance(cur, dict):
            raise ValueError(f"{no}줄: '키: 값' 꼴이 아님")
        key = json.loads(m.group(1)) if m.group(1).startswith('"') else m.group(1)
        if key in cur:
            raise ValueError(f"{no}줄: 키 {key}가 두 번")
        if m.group(2) is None or m.group(2) == "":
            pending = (ind, cur, key)
        else:
            cur[key] = _scalar(m.group(2), no)
    if pending:
        raise ValueError(f"끝: {pending[2]} 아래에 값이 없음")
    return root


def _scalar(s, no):
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        raise ValueError(f"{no}줄: 값 {s!r}을 읽을 수 없음") from None


def _folder_files(folder):
    out = {}
    for dirpath, dirs, names in os.walk(folder):
        dirs.sort()
        for n in sorted(names):
            path = os.path.join(dirpath, n)
            out[Path(os.path.relpath(path, folder)).as_posix()] = path
    return out


def _before_missed(proof):
    """넷째 숫자가 없던 이전 판의 proof.json인가: 센 결과가 하나 이상이고 그 어디에도 missed 칸이 없음."""
    rows = proof["counts"] if isinstance(proof.get("counts"), list) else [proof]
    counts = [x.get("count") if isinstance(x, dict) else None for x in rows]
    return bool(counts) and all(isinstance(c, dict) and "missed" not in c for c in counts)


def check_folder(folder, defn, rows, record_name="", written_at=None, docker=False, repo=REPO, more=(), base=None):
    """묶음 폴더 검사: (문제 목록, 경고 목록). 기록과 정의로 다시 만든 것과 파일 목록·글자가 그대로 같아야 함."""
    problems, warnings = [], []
    have = _folder_files(folder)
    texts = {}
    for name, path in have.items():
        try:
            with open(path, encoding="utf-8", newline="") as f:
                texts[name] = f.read()
        except (UnicodeDecodeError, OSError):
            texts[name] = None
            continue
        for label, hit in _hits_in(name, texts[name]):
            problems.append(f"{name}에 비밀값처럼 보이는 글({label}: {_mask(hit)})")
    if texts.get("docker-compose.yml") is not None:
        try:
            parse_compose(texts["docker-compose.yml"])
        except ValueError as e:
            problems.append(f"docker-compose.yml 문법: {e}")

    # 꼭 있어야 하는 파일은 센 시각을 읽지 못해도 따로 봄(다시 만들어 볼 수 없을 때도 빠짐을 알림)
    missing = [n for n in FILES if n not in have]
    if missing:
        problems.append(f"묶음 폴더에 없는 파일: {', '.join(missing)}")
    # 센 시각이 올바른 날짜·시각 글이 아니면(null·숫자·빈 글·칸 없음) 다시 만들어 볼 수 없어 바로 거부.
    # 건너뛰고 넘어가면 나머지 파일(컴포즈 등)을 고쳐도 통과해 버림(검토 2/2 높음)
    at = None
    try:
        proof = json.loads(texts.get("proof.json") or "null")
        at = proof["proof_counted_at"]
    except (ValueError, TypeError, KeyError):
        problems.append("proof.json에서 센 시각(proof_counted_at)을 읽지 못해 다시 만들어 볼 수 없음")
    else:
        if not valid_date(at):
            problems.append(f"proof.json의 센 시각(proof_counted_at) {at!r}이 날짜·시각 글이 아니라 다시 만들어 볼 수 없음")
            at = None
    if at is not None:
        old = _before_missed(proof)
        if old:
            warnings.append(NO_MISSED)
        try:
            want, _ = make_files(defn, rows, record_name, written_at, at, repo, more, base, missed=not old)
        except BundleError as e:
            problems.append(f"정의·기록 문제로 다시 만들어 볼 수 없음({e.args[0][0]})")
        else:
            missing = [n for n in want if n not in have and n not in FILES]
            if missing:
                problems.append(f"묶음 폴더에 없는 파일: {', '.join(missing)}")
            for n in have:
                if n not in want:
                    problems.append(f"묶음 폴더에 기록과 정의로 만들 수 없는 파일 {n}이 있음(값이 든 .env 등은 넣지 않음)")
                elif texts[n] != want[n]:
                    problems.append(f"{n}이 기록과 정의로 다시 만든 것과 다름(만든 뒤 바뀜)")
    cpath = os.path.join(folder, "docker-compose.yml")
    if docker and os.path.isfile(cpath):
        p, w = docker_config(cpath)
        problems += p
        warnings += w
    return problems, warnings


def docker_config(compose_path):
    """`docker compose config -q`(파일만 읽음, 컨테이너는 띄우지 않음). 도커가 없으면 경고."""
    exe = shutil.which("docker")
    compose_path = os.path.abspath(compose_path)
    if not exe:
        return [], ["도커가 없어 docker compose config로는 확인 못 함"]
    try:
        r = subprocess.run([exe, "compose", "-f", compose_path, "config", "-q"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=60,
                           cwd=os.path.dirname(compose_path))
    except (OSError, subprocess.TimeoutExpired) as e:
        return [], [f"docker compose config를 돌리지 못함({e})"]
    if r.returncode != 0:
        return [f"docker compose config 실패: {(r.stderr or r.stdout).strip()[:300]}"], []
    return [], []


# ---------------------------------------------------------------- 명령

def load_definition(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.bundle", description="고른 것을 환경 묶음으로 만들고 검사")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pc = sub.add_parser("check", help="묶음 정의(와 폴더) 검사")
    pb = sub.add_parser("build", help="검사 뒤 묶음 폴더 만들기")
    for p in (pc, pb):
        p.add_argument("record")
        p.add_argument("definition")
        p.add_argument("--repo", default=str(REPO), help="repo_path를 찾을 저장소(기본: 이 저장소)")
        p.add_argument("--record", action="append", default=[], dest="more",
                       help="조사 기록이 여럿인 묶음(정의의 runs)의 다음 기록. 기록마다 한 번씩")
    pc.add_argument("folder", nargs="?")
    pc.add_argument("--docker", action="store_true", help="docker compose config -q 도 돌림(컨테이너는 띄우지 않음)")
    pb.add_argument("folder")
    pb.add_argument("--at", help="증명의 센 시각(기본: 지금)")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    for label, path in [("기록", a.record), ("묶음 정의", a.definition)] + [("기록", m) for m in a.more]:
        if not os.path.isfile(path):
            print(f"{label} 파일을 열 수 없음: {path}. 경로를 확인하세요", file=sys.stderr)
            return 2
    try:
        rows = load(a.record)
        more = [(load(m), file_written_at(m), os.path.basename(m)) for m in a.more]
        defn = load_definition(a.definition)
    except (OSError, UnicodeDecodeError) as e:
        print(f"파일을 열 수 없음: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"묶음 정의가 JSON이 아님: {e}")
        return 1
    written_at = file_written_at(a.record)
    name = os.path.basename(a.record)
    base = os.path.dirname(os.path.abspath(a.definition))       # 형식 3 예제 파일(example.dir)을 찾는 곳
    if a.cmd == "build":
        try:
            warnings = build(defn, rows, a.folder, name, written_at, a.at, a.repo, more, base)
        except BundleError as e:
            for p in e.args[0]:
                print(f"거부: {p}")
            print(f"묶음을 만들지 않음: 문제 {len(e.args[0])}개")
            return 1
        for w in warnings:
            print(f"경고: {w}")
        print(f"묶음을 만듦: {a.folder} (경고 {len(warnings)}개)")
        return 0
    problems, warnings = check_definition(defn, rows, written_at, a.repo, more, base)
    if a.folder:
        if not os.path.isdir(a.folder):
            print(f"묶음 폴더를 열 수 없음: {a.folder}", file=sys.stderr)
            return 2
        if not problems:
            p, w = check_folder(a.folder, defn, rows, name, written_at, a.docker, a.repo, more, base)
            problems += p
            warnings += w
    for p in problems:
        print(f"거부: {p}")
    for w in warnings:
        print(f"경고: {w}")
    print(f"검사 끝: 문제 {len(problems)}개, 경고 {len(warnings)}개")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
