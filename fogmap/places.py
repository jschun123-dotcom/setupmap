"""미리 열어 확인해 둔 볼 곳(결정 069 의 2). 어디를 볼지 모르는 사람의 출발점이고, 조사를 대신하지 않는다.

줄마다 (자리, 이름, 주소, 거기서 볼 것, 어떤 목적에 맞는지). 맞는 목적은 작은 모델이 번호로 고를 때 보는 근거다(결정 072).
- GENERAL  어느 프로젝트에나. 자리마다 셋은 있다. 2026-12-22 에 조사와 같은 예절(polite.Fetcher)로 주소가 열리는 것을 확인함.
  아키텍처(13)와 표준과 파일 형식(15)의 열한 곳은 2026-12-24 에, PyTorch·TensorFlow·scikit-learn 은 2026-12-23 에 같은 방법으로 확인하고 더함.
  인프라의 아래 항목(16~19)의 열두 곳은 2026-12-26 에 주소가 열리는 것과 robots.txt 가 막지 않는 것을 확인하고 더함(이슈 #540).
  뺀 곳: npm·Product Hunt·AlternativeTo·ACM·GBIF(프로그램에는 403), KCI·TTA 용어사전(robots)
- SPACE    우주 분야. docs/research/분야부품_우주_새판_2026-12-16.md 의 62곳에서 [확인]이고 가입·키·돈 없이 볼 수 있는 곳만 옮겼다.
  뺀 까닭의 예: Space-Track(가입), Copernicus·EarthExplorer(받을 때 가입), SatNOGS DB(큰 양은 계정이
  필요해 보임), Gaia·CDAWeb(열어 확인하지 못함), CDS(보안 사고
  대응 중), ASCL·IVOA(robots), astroquery 문서(403). 고칠 때는 그 문서를 먼저 고친다
           2026-12-23 에 주요 논문 두 편 이상에 나온 17곳을 더함: docs/research/우주_주요논문_셋업항목_2026-12-23.md (한 곳은 평가 뒤에 더함)
교통, 자연어 처리, 의료 영상, 생명과학, 무역의 볼 곳은 places_fields.py 에 같은 꼴로 있다.
쓰던 AI 안의 도구와 웹이 함께 읽는다(웹은 service 의 m03_scope/field_places.py).
자리 번호는 웹의 것이다. SLOT 은 그 번호의 이름(fogmap/record.py). 1번은 14번과 15번으로 나뉘어 쓰지 않는다.
"""
import re

from .record import SLOT_NO, SLOTS

SLOT = {SLOT_NO[key]: name for key, name in SLOTS.items()}
GENERAL = (
    (14, "The Turing Way", "https://book.the-turing-way.org/", "자료를 다루는 일을 되풀이할 수 있게 진행하는 방법",
     "자료를 모아 분석하거나 모델을 견주는 일"),
    (14, "Atlassian 애자일 안내", "https://www.atlassian.com/agile", "일을 작게 나눠 만들고 확인하는 차례",
     "화면이나 서비스를 여럿이 조금씩 만드는 일"),
    (14, "Scrum 안내서", "https://scrumguides.org/scrum-guide.html", "짧은 기간으로 나눠 만들고 돌아보는 규칙",
     "몇 사람이 함께 만드는 일"),
    (14, "영국 정부 서비스 매뉴얼", "https://www.gov.uk/service-manual", "쓰는 사람을 알아보고 만들어 내놓는 단계마다의 할 일",
     "처음 쓰는 사람이 많은 화면이나 서비스를 만드는 일"),
    (14, "머신러닝의 규칙", "https://developers.google.com/machine-learning/guides/rules-of-ml", "모델 없이 시작해 하나씩 더하는 차례",
     "인공지능 모델을 넣을지 정하는 일"),
    (2, "OpenAlex", "https://openalex.org", "비슷한 문제를 푼 논문",
     "방법을 고르기 전에 논문으로 견줄 때"),
    (2, "arXiv", "https://arxiv.org", "아직 학술지에 실리지 않은 새 방법",
     "인공지능·계산·물리 쪽의 최근 방법이 필요할 때"),
    (2, "PubMed", "https://pubmed.ncbi.nlm.nih.gov/", "의학·생명과학 논문",
     "건강·음식·약·생물에 관한 일"),
    (2, "ACL Anthology", "https://aclanthology.org/", "말과 글을 다루는 방법의 논문",
     "글을 읽거나 나누거나 요약하는 일"),
    (3, "The Algorithms", "https://the-algorithms.com/", "학습 없이 푸는 계산 방법과 짧은 예제 코드",
     "정렬·탐색·글자 견주기처럼 규칙으로 풀리는 일"),
    (3, "OR-Tools", "https://developers.google.com/optimization", "일정·배치·경로를 규칙으로 푸는 최적화",
     "시간표·배치·경로·나눠 맡기기를 정하는 일"),
    (3, "AskNature", "https://asknature.org/", "자연에서 배운 해결책",
     "모양·재료·구조를 새로 떠올리는 일"),
    (3, "NIST 통계 안내서", "https://www.itl.nist.gov/div898/handbook/", "재고 견주고 이상한 값을 찾는 통계 방법과 예",
     "숫자를 모아 견주거나 이상한 때를 알리는 일"),
    (3, "SciPy 안내", "https://docs.scipy.org/doc/scipy/tutorial/index.html", "신호 처리·최적화·보간 같은 계산 방법",
     "소리·센서 값처럼 이어지는 숫자를 다루는 일"),
    (4, "공공데이터포털", "https://www.data.go.kr", "나라가 여는 자료",
     "우리나라의 교통·급식·시설·행정 자료를 쓰는 일"),
    (4, "Hugging Face 데이터셋", "https://huggingface.co/datasets", "정답이 붙은 공개 자료",
     "글·그림·소리를 배우거나 평가할 자료가 필요한 일"),
    (4, "기상자료개방포털", "https://data.kma.go.kr/", "우리나라의 관측과 예보 자료",
     "날씨에 따라 달라지는 일"),
    (4, "서울 열린데이터광장", "https://data.seoul.go.kr/", "서울의 교통·시설·환경 자료",
     "서울에서 쓰는 교통이나 생활 서비스"),
    (4, "오픈스트리트맵", "https://www.openstreetmap.org/", "자유롭게 쓰는 지도와 길·건물 자료",
     "지도·위치·길 찾기가 들어가는 일"),
    (4, "Zenodo", "https://zenodo.org/", "논문에 딸린 연구 자료",
     "연구에서 쓴 자료를 다시 쓰는 일"),
    (5, "PyPI", "https://pypi.org", "파이썬 꾸러미",
     "파이썬으로 만드는 일"),
    (5, "GitHub", "https://github.com/search", "실제로 도는 코드와 같은 일을 해 본 사례",
     "이미 있는 코드를 고쳐 쓰는 일"),
    (5, "conda-forge", "https://conda-forge.org/", "계산용 라이브러리의 설치 꾸러미",
     "파이썬 밖의 부품까지 함께 깔아야 하는 계산"),
    (5, "MDN 웹 API", "https://developer.mozilla.org/en-US/docs/Web/API", "브라우저에 이미 있는 기능(알림·녹음·파일·저장)",
     "웹 화면을 라이브러리 없이 만드는 일"),
    (5, "scikit-learn", "https://scikit-learn.org/stable/", "분류·예측·묶기를 하는 기본 기계학습 라이브러리",
     "표로 된 자료를 나누거나 숫자를 예측하는 일"),
    (5, "PyTorch", "https://pytorch.org/", "신경망을 만들고 배우게 하는 프레임워크",
     "글·그림·소리로 모델을 직접 배우게 하거나 고쳐 쓰는 일"),
    (5, "TensorFlow", "https://www.tensorflow.org/", "신경망을 만들고 배우게 하는 프레임워크",
     "배운 모델을 휴대전화나 브라우저에서도 돌리는 일"),
    (6, "Hugging Face 모델", "https://huggingface.co/models", "학습 없이 쓸 수 있는 모델",
     "글·그림·소리를 알아보거나 만드는 일"),
    (6, "Ollama 모델", "https://ollama.com/library", "내 컴퓨터에서 바로 돌리는 언어 모델",
     "글을 바깥에 보내지 않고 읽거나 쓰게 하는 일"),
    (6, "MediaPipe", "https://developers.google.com/edge/mediapipe/solutions", "휴대전화와 브라우저에서 도는 작은 모델",
     "손·얼굴·물건·소리를 그 자리에서 알아보는 일"),
    (6, "ONNX 모델 모음", "https://github.com/onnx/models", "여러 환경에서 도는 이미 배운 모델",
     "그림 알아보기를 파이썬 밖에서 돌리는 일"),
    (7, "MCP 등록소", "https://registry.modelcontextprotocol.io", "AI 에 잇는 도구",
     "AI 가 바깥 자료나 서비스를 쓰게 하는 일"),
    (7, "MCP 서버 모음", "https://github.com/modelcontextprotocol/servers", "본보기가 되는 연결 도구",
     "AI 가 파일이나 저장소를 다루게 하는 일"),
    (7, "Anthropic 스킬 모음", "https://github.com/anthropics/skills", "문서 만들기 같은 일을 적은 스킬의 본보기",
     "AI 에게 되풀이하는 일을 맡기는 일"),
    (8, "Docker Hub", "https://hub.docker.com", "바로 띄울 수 있는 이미지",
     "서버나 DB 를 띄워야 하는 일"),
    (8, "Docker Compose", "https://docs.docker.com/compose/", "화면·서버·DB 를 파일 하나로 띄우는 방법",
     "부품이 둘 이상인 서비스"),
    (8, "GitHub Pages", "https://docs.github.com/en/pages", "서버 없이 화면을 올리는 방법",
     "저장할 것이 없는 웹 화면"),
    (8, "웹 앱을 휴대전화에 깔기(PWA)", "https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps", "가게를 거치지 않고 휴대전화에 깔고 알림을 보내는 방법",
     "휴대전화에서 쓰는 웹 화면과 알림"),
    (8, "쿠버네티스 문서", "https://kubernetes.io/docs/home/", "멈추지 않고 새 판으로 바꾸는 방법",
     "여럿이 늘 쓰는 서비스"),
    (16, "Docker 여러 바탕의 이미지", "https://docs.docker.com/build/building/multi-platform/", "운영체제와 칩(amd64, arm64)마다 이미지를 짓는 법",
     "여러 컴퓨터나 작은 보드에서 띄우는 일"),
    (16, "파이썬이 도는 바탕(PEP 11)", "https://peps.python.org/pep-0011/", "파이썬이 지원하는 운영체제와 칩, 그 단계",
     "파이썬으로 만든 것을 어디서 돌릴지 정하는 일"),
    (16, "Node.js 가 도는 바탕", "https://github.com/nodejs/node/blob/main/BUILDING.md", "Node.js 가 지원하는 운영체제의 판과 칩",
     "자바스크립트로 만든 것을 어디서 돌릴지 정하는 일"),
    (17, "public-apis", "https://github.com/public-apis/public-apis", "분야별로 모은 공개 API 와 로그인이 필요한지",
     "날씨·지도·번역처럼 남의 서비스를 불러 쓰는 일"),
    (17, "바깥 서비스 다루기(12요소 앱)", "https://12factor.net/backing-services", "DB, 메일, 남의 API 를 갈아 끼울 수 있게 붙이는 법",
     "바깥 서비스에 기대는 서버"),
    (17, "잠깐 끊김 다루기(Azure)", "https://learn.microsoft.com/en-us/azure/architecture/best-practices/transient-faults", "바깥 서비스가 잠깐 끊길 때 다시 부르는 법",
     "바깥 서비스가 멈춰도 돌아야 하는 일"),
    (18, "설정(12요소 앱)", "https://12factor.net/config", "설정을 코드에서 떼어 환경 변수로 두는 법",
     "켜기 전에 정할 설정과 비밀값의 이름을 정하는 일"),
    (18, "Compose 의 환경 변수", "https://docs.docker.com/compose/how-tos/environment-variables/", "환경 변수의 이름을 파일에 적고 값은 따로 두는 법",
     "컨테이너로 띄우는 것의 설정"),
    (18, "비밀값 관리 안내(OWASP)", "https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html", "비밀번호와 API 열쇠를 어디에 두고 누가 보게 하며 언제 바꿀지",
     "비밀번호나 API 열쇠가 필요한 서버나 서비스"),
    (19, "XDG 기본 폴더 규격", "https://specifications.freedesktop.org/basedir-spec/latest/", "리눅스에서 설정, 자료, 임시 파일을 두는 폴더",
     "리눅스에서 도는 프로그램"),
    (19, "platformdirs", "https://github.com/tox-dev/platformdirs", "윈도·맥·리눅스마다 설정, 로그, 임시 파일을 두는 폴더",
     "여러 운영체제에 까는 프로그램"),
    (19, "윈도 앱의 설정과 자료", "https://learn.microsoft.com/en-us/windows/apps/design/app-settings/store-and-retrieve-app-data", "윈도 앱이 설정과 자료, 임시 파일을 두는 곳",
     "윈도에 까는 프로그램"),
    (9, "scikit-learn 평가 안내", "https://scikit-learn.org/stable/modules/model_evaluation.html", "잘됐는지 재는 지표",
     "맞고 틀림이나 숫자 예측을 재는 일"),
    (9, "Hugging Face Evaluate", "https://huggingface.co/docs/evaluate/index", "글·그림·소리 모델마다의 지표",
     "모델의 답이 맞는지 재는 일"),
    (9, "Web Vitals", "https://web.dev/articles/vitals", "화면이 뜨는 때와 누른 뒤 반응을 재는 지표",
     "웹 화면을 만드는 일"),
    (9, "웹 접근성 지침(WCAG)", "https://www.w3.org/WAI/standards-guidelines/wcag/", "누구나 읽고 누를 수 있는지 보는 기준",
     "여러 사람이 쓰는 화면"),
    (9, "서비스 수준 목표(Google SRE)", "https://sre.google/sre-book/service-level-objectives/", "제때 답하고 멈추지 않는지 재는 방법",
     "알림이나 늘 켜 두는 서비스"),
    (10, "Awesome-Selfhosted", "https://github.com/awesome-selfhosted/awesome-selfhosted", "종류별로 모은 바로 쓰는 공개 서비스",
     "투표·일정·기록 같은 웹 서비스를 직접 띄우는 일"),
    (10, "GitHub 주제", "https://github.com/topics", "같은 주제의 프로젝트",
     "비슷한 공개 프로젝트를 찾아 견주는 일"),
    (10, "F-Droid", "https://f-droid.org/", "소스가 열린 안드로이드 앱",
     "휴대전화 앱과 알림을 만드는 일"),
    (10, "디지털 공공재 목록", "https://digitalpublicgoods.net/registry", "심사를 거친 공익 공개 소프트웨어와 자료",
     "교육·건강·행정에 쓰는 서비스"),
    (11, "Choose a License", "https://choosealicense.com", "가져다 써도 되는 조건",
     "남의 코드를 쓰거나 내 코드를 공개하는 일"),
    (11, "국가법령정보센터", "https://www.law.go.kr/", "지켜야 할 우리나라 법령",
     "우리나라에서 여러 사람이 쓰게 내놓는 일"),
    (11, "개인정보보호위원회", "https://www.pipc.go.kr/", "개인정보를 모으고 다룰 때의 규칙과 안내",
     "이름·위치·건강 정보를 다루는 일"),
    (11, "공공누리", "https://www.kogl.or.kr/", "공공 저작물을 쓰는 조건",
     "나라나 기관의 글·그림·자료를 쓰는 일"),
    (11, "SPDX 라이선스 목록", "https://spdx.org/licenses/", "라이선스의 정확한 이름과 원문",
     "가져온 부품의 라이선스를 확인하는 일"),
    (12, "위키백과", "https://ko.wikipedia.org/", "처음 보는 낱말의 뜻",
     "그 분야를 처음 보는 사람"),
    (12, "머신러닝 용어집", "https://developers.google.com/machine-learning/glossary", "인공지능 낱말의 뜻",
     "인공지능 모델을 쓰거나 재는 일"),
    (12, "MDN 웹 배우기", "https://developer.mozilla.org/en-US/docs/Learn_web_development", "웹 화면을 만드는 기초",
     "웹을 처음 만드는 사람"),
    (13, "C4 모델", "https://c4model.com/", "구성 요소와 서로의 이음을 네 단계로 그리는 법",
     "무엇이 무엇과 이어지는지 남에게 보여야 하는 일"),
    (13, "arc42", "https://arc42.org/overview", "아키텍처를 적는 열두 절의 틀",
     "여럿이 오래 고쳐 갈 프로그램을 설계하는 일"),
    (13, "소프트웨어 아키텍처 안내(Martin Fowler)", "https://martinfowler.com/architecture/", "나누는 법과 잇는 법, 그 까닭",
     "하나로 만들지 여럿으로 나눌지 정하는 일"),
    (13, "Azure 아키텍처 센터", "https://learn.microsoft.com/en-us/azure/architecture/", "쓰임마다의 구성 예와 설계 방식",
     "화면, API, DB, 모델이 함께 도는 서비스를 짜는 일"),
    (13, "마이크로서비스 방식 모음", "https://microservices.io/patterns/", "서비스마다의 DB, 메시지, API 문을 두는 방식",
     "여러 프로그램이 메시지나 API로 주고받는 일"),
    (13, "시스템 설계 입문", "https://github.com/donnemartin/system-design-primer", "DB, 캐시, 줄 세우기를 고르는 법과 예",
     "사람이 많이 쓰는 서비스를 처음 설계하는 일"),
    (15, "OpenAPI 명세", "https://spec.openapis.org/oas/latest.html", "API의 약속을 적는 형식",
     "다른 프로그램이 부를 API를 만드는 일"),
    (15, "JSON Schema", "https://json-schema.org/", "JSON 자료의 모양을 적고 검사하는 표준",
     "설정이나 주고받는 자료의 모양을 정하는 일"),
    (15, "Schema.org", "https://schema.org/", "행사, 장소, 물건을 적는 공통 낱말",
     "행사, 장소, 물건의 정보를 웹에 내놓는 일"),
    (15, "W3C 표준", "https://www.w3.org/TR/", "웹 화면과 자료의 표준 문서",
     "웹 화면이나 웹에 내놓는 자료를 만드는 일"),
    (15, "RFC 편집실", "https://www.rfc-editor.org/", "인터넷에서 주고받는 약속과 형식(CSV, 달력, 시각)",
     "파일이나 메시지를 다른 프로그램과 주고받는 일"),
)
SPACE = (
    (14, "NASA 시스템 공학 안내서", "https://www.nasa.gov/reference/systems-engineering-handbook/", "요구에서 검증까지 임무를 진행하는 단계",
     "위성이나 탑재체처럼 하드웨어가 들어가는 일"),
    (14, "NASA 소프트웨어 공학 안내서", "https://swehb.nasa.gov/", "우주 소프트웨어의 요구·시험·기록 방법",
     "틀리면 안 되는 비행·관제 소프트웨어"),
    (15, "FITS 표준", "https://fits.gsfc.nasa.gov/fits_standard.html", "천문 사진과 표를 담는 파일 형식의 정식 문서",
     "망원경이 찍은 파일을 읽거나 쓰는 일"),
    (15, "CCSDS 표준", "https://ccsds.org/publications/", "우주 자료를 주고받는 형식과 두 물체가 가까워짐을 알리는 문서(CDM)의 표준",
     "위성과 지상이 자료를 주고받거나 충돌 위험을 다루는 일"),
    (14, "기술 성숙도 단계(NASA)", "https://www.nasa.gov/directorates/somd/space-communications-navigation-program/technology-readiness-levels/",
     "기술이 우주에서 쓸 만큼 익었는지 보는 아홉 단계", "새 기술을 위성이나 탐사선에 실을지 정하는 일"),
    (2, "arXiv astro-ph", "https://arxiv.org/list/astro-ph/new", "천문·태양·행성 분야의 새 논문과 공개 자료·코드 고리",
     "천문 분야의 최근 방법을 찾는 일"),
    (2, "SciX (옛 NASA ADS)", "https://scixplorer.org/", "천문·행성·태양 논문과 인용 관계",
     "천문 논문을 인용으로 따라가는 일"),
    (2, "NASA 기술 보고서(NTRS)", "https://ntrs.nasa.gov/", "NASA 의 기술 보고서와 발표 자료",
     "위성·로켓·탐사선의 설계와 운용"),
    (2, "은하 탐사 딥러닝 정리 논문", "https://arxiv.org/abs/2210.01813", "은하 사진을 나누고 찾고 재는 딥러닝 방법을 한 편에 모은 것",
     "은하나 별 사진을 나누거나 찾는 일"),
    (2, "태양 물리 기계학습 정리 논문", "https://arxiv.org/abs/2306.15308", "태양 사진 분석과 폭발 예측에 쓴 방법을 한 편에 모은 것",
     "태양 사진을 다루거나 태양 폭발을 예측하는 일"),
    (3, "행성 위치의 어림 계산(JPL)", "https://ssd.jpl.nasa.gov/planets/approx_pos.html", "행성 위치를 구하는 식과 값",
     "행성이 어디 보이는지 간단히 계산하는 일"),
    (3, "SGP4 계산법(CelesTrak)", "https://celestrak.org/publications/AIAA/2006-6753/", "궤도 요소로 위성 위치를 구하는 표준 계산과 코드",
     "위성이 지나가는 때를 계산하는 일"),
    (4, "MAST", "https://archive.stsci.edu/", "허블·JWST·TESS의 영상·스펙트럼·광도곡선",
     "별·은하·외계행성의 밝기나 영상을 다루는 일"),
    (4, "IRSA", "https://irsa.ipac.caltech.edu/", "WISE·2MASS·Spitzer·ZTF 같은 적외선 자료와 카탈로그",
     "적외선으로 본 하늘을 다루는 일"),
    (4, "HEASARC", "https://heasarc.gsfc.nasa.gov/", "X선·감마선·우주배경복사 자료",
     "블랙홀·초신성처럼 센 빛을 내는 천체를 다루는 일"),
    (4, "SDSS", "https://www.sdss.org/", "대규모 하늘 탐사의 영상·스펙트럼·카탈로그",
     "은하와 별을 많이 모아 분류하는 일"),
    (4, "NASA Exoplanet Archive", "https://exoplanetarchive.ipac.caltech.edu/", "외계행성 목록과 물리량, 광도곡선",
     "외계행성을 찾거나 견주는 일"),
    (4, "JAXA DARTS", "https://darts.isas.jaxa.jp/", "일본 과학위성의 천문·태양·행성 자료",
     "일본 위성의 관측을 다루는 일"),
    (4, "CelesTrak", "https://celestrak.org/", "인공위성 궤도 요소(TLE·OMM)와 위성 목록, 근접 보고",
     "위성이 언제 어디를 지나는지 계산하는 일"),
    (4, "JPL Solar System Dynamics API", "https://ssd-api.jpl.nasa.gov/", "행성·소행성·우주선의 위치와 지구 근접 접근",
     "행성·소행성의 위치를 계산하는 일"),
    (4, "Minor Planet Center Data Services", "https://data.minorplanetcenter.net/", "소행성·혜성의 관측치와 궤도",
     "소행성·혜성을 뒤쫓는 일"),
    (4, "SWPC 자료 서비스", "https://www.spaceweather.gov/content/data-access", "실시간 우주 날씨 값(태양풍·X선·지자기 지수)",
     "태양 활동과 오로라를 알리는 일"),
    (4, "HAPI 서버 목록", "https://hapi-server.org/servers/", "여러 기관의 태양권·자기권 시계열을 한 방식으로 받는 곳",
     "태양풍·자기장의 시간 변화를 여러 기관에서 모으는 일"),
    (4, "NASA PDS", "https://pds.nasa.gov/", "행성 탐사 임무의 영상·분광·지형 자료",
     "달·화성 같은 행성의 영상과 지형을 다루는 일"),
    (4, "SDO 태양 자료", "https://sdo.gsfc.nasa.gov/data/", "태양을 쉬지 않고 찍는 위성의 사진과 자기장",
     "태양 사진을 보거나 태양 폭발을 예측하는 일"),
    (4, "OMNIWeb", "https://omniweb.gsfc.nasa.gov/", "태양풍과 자기장 값을 지구 앞 시각에 맞춰 이은 자료",
     "태양풍이 지구에 주는 영향을 다루는 일"),
    (4, "Galaxy Zoo 자료", "https://data.galaxyzoo.org/", "사람들이 은하 모양을 나눈 정답",
     "은하 모양을 나누는 모델을 배우게 하거나 재는 일"),
    (4, "Legacy Surveys", "https://www.legacysurvey.org/", "넓은 하늘을 찍은 은하와 별의 사진과 목록",
     "은하 사진을 많이 모으는 일"),
    (4, "HiRISE", "https://www.uahirise.org/", "화성 표면을 아주 자세히 찍은 사진과 높낮이",
     "화성 표면의 모양이나 변화를 찾는 일"),
    (4, "Multimodal Universe", "https://github.com/MultimodalUniverse/MultimodalUniverse", "기계학습용으로 다듬은 천문 영상·스펙트럼·시계열",
     "천문 자료로 모델을 배우게 하는 일"),
    (5, "Astropy 제휴 패키지 목록", "https://www.astropy.org/affiliated/", "심사를 거친 파이썬 천문 라이브러리",
     "파이썬으로 천문 자료를 다루는 일"),
    (5, "Astropy", "https://www.astropy.org/", "좌표·단위·시각·FITS 파일을 다루는 천문 파이썬의 바탕",
     "파이썬으로 천문 파일을 읽고 계산하는 일"),
    (5, "HEALPix", "https://healpix.sourceforge.io/", "하늘 전체를 같은 넓이의 칸으로 나눠 계산하는 라이브러리",
     "하늘 전체 지도를 만들거나 견주는 일"),
    (5, "LSST Science Pipelines", "https://pipelines.lsst.io/", "망원경 사진을 보정하고 천체 목록으로 만드는 처리 틀",
     "망원경이 찍은 많은 사진을 차례로 처리하는 일"),
    (5, "SunPy", "https://sunpy.org/", "태양 자료를 찾고 받고 그리는 파이썬 라이브러리",
     "태양 사진과 관측을 다루는 일"),
    (5, "NAIF SPICE", "https://naif.jpl.nasa.gov/naif/", "탐사선의 위치·자세·관측 기하를 계산하는 도구와 보조 자료",
     "탐사선이 언제 무엇을 보았는지 계산하는 일"),
    (5, "awesome-space", "https://github.com/orbitalindex/awesome-space", "궤도 역학·위성 통신·천문 라이브러리와 자료 모음",
     "우주 분야의 라이브러리를 넓게 훑는 일"),
    (5, "Skyfield", "https://rhodesmill.org/skyfield/", "위성·행성이 뜨고 지는 때를 구하는 파이썬 라이브러리",
     "어느 곳에서 위성이나 행성이 언제 보이는지 구하는 일"),
    (5, "Orekit", "https://www.orekit.org/", "궤도 예측과 기동을 다루는 자바 라이브러리",
     "정밀한 궤도 계산과 임무 설계"),
    (6, "Prithvi (IBM·NASA)", "https://huggingface.co/ibm-nasa-geospatial", "지구 관측 영상과 날씨로 미리 배운 모델",
     "위성 영상에서 물난리·불·땅 쓰임을 알아보는 일"),
    (8, "cFS", "https://github.com/nasa/cFS", "위성에 싣는 소프트웨어의 뼈대와 띄우는 법",
     "위성이나 탑재 컴퓨터에서 도는 소프트웨어"),
    (8, "Open MCT", "https://nasa.github.io/openmct/", "관제 화면을 브라우저로 띄우는 틀",
     "위성이나 센서 값을 실시간으로 보여 주는 화면"),
    (9, "SPEED+", "https://zenodo.org/record/5588480", "위성 자세 추정의 벤치마크 자료와 평가 방식",
     "카메라로 위성의 자세를 알아내는 일"),
    (9, "예보 검증 안내(TSS·HSS)", "https://jwgfvr.github.io/forecastverification/", "드물게 일어나는 일의 예보가 얼마나 맞는지 재는 점수와 뜻",
     "태양 폭발이나 지자기 폭풍의 예보를 재는 일"),
    (10, "NASA CCMC", "https://ccmc.gsfc.nasa.gov/", "우주 날씨 모델을 돌려 볼 수 있는 곳과 모델 목록",
     "우주 날씨 예측 모델을 견주는 일"),
    (10, "NOAA SWPC", "https://www.swpc.noaa.gov/", "우주 날씨 예보·경보와 쓰는 모델",
     "우주 날씨 예보와 경보를 보여 주는 일"),
    (10, "Zooniverse 천문", "https://www.zooniverse.org/projects?discipline=astronomy", "여러 사람이 함께 사진을 나누는 천문 프로젝트",
     "사람의 눈으로 천체 사진에 정답을 붙이는 일"),
    (11, "유엔 우주법", "https://www.unoosa.org/oosa/en/ourwork/spacelaw/index.html", "우주 조약과 나라마다의 우주법",
     "위성을 올리거나 운용하는 일"),
    (11, "CelesTrak 사용 정책", "https://celestrak.org/usage-policy.php", "궤도 자료를 받을 때 지킬 횟수와 방법",
     "위성 궤도 자료를 저절로 받는 일"),
    (11, "우주 쓰레기 줄이기 지침(유엔)", "https://www.unoosa.org/unoosa/en/ourwork/topics/space-debris/index.html", "우주 쓰레기를 줄이려고 지킬 지침과 나라마다의 기준",
     "위성을 올리고 치우는 일과 충돌을 피하는 일"),
    (12, "OpenAstronomy 게시판", "https://community.openastronomy.org/", "천문 소프트웨어를 쓰는 사람들의 질문과 답",
     "천문 라이브러리를 쓰다 막혔을 때"),
    (12, "우주 비행의 기초(NASA)", "https://science.nasa.gov/learn/basics-of-space-flight/", "궤도·좌표·통신의 기본 개념",
     "우주 분야를 처음 보는 사람"),
    (12, "우주 날씨 현상 설명(SWPC)", "https://www.spaceweather.gov/phenomena", "흑점·태양 폭발·코로나 질량 방출·지자기 폭풍의 뜻",
     "태양과 우주 날씨를 처음 보는 사람"),
    (12, "Navipedia (ESA)", "https://gssc.esa.int/navipedia/index.php/Main_Page", "위성 항법의 원리와 용어",
     "GPS 같은 위성 항법을 쓰는 일"),
)
# 여기 적힌 곳은 다른 것을 모아 둔 목록이라 그 안의 것만 후보가 된다. 나머지는 그곳 자체가 고를 자료나 도구다
LISTS = {"https://ccsds.org/publications/", "https://www.zooniverse.org/projects?discipline=astronomy",
         "https://arxiv.org/list/astro-ph/new", "https://hapi-server.org/servers/", "https://www.astropy.org/affiliated/",
         "https://github.com/orbitalindex/awesome-space", "https://community.openastronomy.org/", "https://scixplorer.org/",
         "https://ntrs.nasa.gov/", "https://huggingface.co/ibm-nasa-geospatial",
         "https://www.unoosa.org/oosa/en/ourwork/spacelaw/index.html"}
PICKABLE = frozenset(url for _, _, url, *_ in SPACE) - LISTS
# 우주 이야기인지 가르는 말. 세 가지를 차례로 본다(시험은 tests/test_places.py).
# 1) 우주로 보이지만 아닌 말은 먼저 지운다. 지운 뒤에도 우주 말이 남으면 우주다("태양광으로 도는 인공위성")
_NOT_SPACE = re.compile(
    r"태양(?:광|열|초|인|력|\s?전지|\s?에너지)|위성\s?(?:도시|정당|방송|사무실|tv|티비)|로켓\s?(?:배송|프레시|와우|그로스|펀치)|천문학적|"
    r"(?:정상|성장|본)\s?궤도|궤도에\s?(?:오|올)|무한\s?궤도|철도\s?궤도|우주\s?(?:소녀|최강|최고)|혜성처럼|"
    r"화성\s?(?:시(?!추|료)|동탄|행궁|학)|수원\s?화성|(?:우주|은하수?|로켓|혜성|오로라|행성)\s?(?:카페|식당|펜션|아파트|미용실|학원|유치원)|별\s?모양|"
    r"(?:이번|지난|다음|저번|매|한|두|몇)\s?달|galaxy\s?(?:s\d+|z|a\d+|tab|watch|buds|phone|note|fold|flip)|satellite\s(?:office|city|town|tv)")
# 2) 하나만 나와도 우주인 말. 앞 글자에 따라 다른 낱말이 되는 것(여'행성'수기, 남'우주'연상, 인'천문'화)은 낱말 첫머리일 때만
_SKY = re.compile(
    r"(?<![가-힣])(?:우주|위성|천문|행성|천체|은하(?!수|철도)|성운(?!동)|성단|혜성|유성우|운석|궤도|로켓|외계\s?(?:행성|생명))|"
    r"(?:인공|큐브|소형|초소형|관측|통신|기상|정지|군집|정찰|항법)\s?위성|(?:외계|소|왜|암석|거대)행성|(?:지구|위성|달|저|타원)\s?궤도|"
    r"망원경|밤하늘|별자리|변광성|중성자별|초신성|블랙홀|펄서|퀘이사|암흑\s?(?:물질|에너지)|빅뱅|중력파|중력\s?렌즈|적색\s?편이|광도\s?곡선|"
    r"탐사선|착륙선|분화구|크레이터|태양계|태양풍|흑점|플레어|지자기|자기\s?폭풍|오로라|"
    r"(?:개기|부분|금환)\s?[일월]식|(?<![가-힣])[일월]식(?:이|을)?\s?(?:시간|날|관측|사진|보)|"
    r"space\s?(?:weather|debris|craft|station|telescope|situational)|satellite|cubesat|astronom|astrophys|cosmolog|\borbit(?!al sand)|asteroid|"
    r"exoplanet|telescope|solar (?:flare|wind|storm|physics|eclipse)|sunspot|coronal mass|galax|supernova|light\s?curve|\blunar\b|"
    r"(?:mars|moon|martian) (?:surface|rover|crater|image|photo)|impact crater")
# 3) 여러 뜻으로 쓰는 말은 바로 뒤나 앞에 하늘을 보는 말이 붙을 때만. 태양 폭발, 화성 사진, 별의 밝기
_NEXT_TO = re.compile(
    r"태양\s?(?:의\s?)?(?:폭발|폭풍|활동|관측|표면|사진|영상|자기장|코로나|홍염|입자|대기|주기)|"
    r"(?<![가-힣])(?:화성|수성|금성|목성|토성|달|천왕성|해왕성|명왕성)(?:의|에|에서)?\s?(?:표면|탐사|착륙|충돌|지형|사진|영상|뒷면|기지|토양|대기|고리)|"
    r"(?<![가-힣])별(?:의|이|들의|들이)?\s?(?:밝기|사진|관측|생기|생겨|태어|위치|온도|스펙트럼|목록|움직임)|(?<![가-힣])별빛이|"
    r"(?:밝기|깜빡이|관측|반짝이|하늘)[가-힣]{0,3}\s(?:[가-힣]+\s)?별(?=[을은이의과와]|\s|$)|은하수\s?(?:사진|관측|촬영|보)")


def about_space(text):
    """만들고 싶은 것을 적은 글이 우주 이야기인가."""
    said = _NOT_SPACE.sub(" · ", (text or "").lower())
    return bool(_SKY.search(said) or _NEXT_TO.search(said))


# 같은 것을 가리키는 말의 묶음. 목적과 볼 곳에 같은 묶음의 말이 있으면 낱말이 달라도 겹친 것으로 본다(시험은 tests/test_places.py).
# 묶음마다 볼 곳의 글과 처음 쓰는 사람의 말을 함께 적는다
_SAME = tuple(re.compile(p) for p in (
    r"태양|흑점|플레어|코로나|solar|sunspot|\bsun\b",
    r"태양\s?(?:의\s?)?(?:폭발|활동)|흑점|플레어|solar (?:flare|activity)|sunspot",
    r"우주\s?날씨|태양풍|지자기|자기\s?폭풍|오로라|space\s?weather|solar (?:wind|storm)|aurora|geomagnetic",
    r"(?<![가-힣])(?:달|화성|수성|금성)(?=[의에은을과·,\s]|$)|분화구|충돌구|크레이터|지형|착륙|\blunar\b|\bmoon\b|\bmars\b|martian|crater|terrain",
    r"(?<![가-힣])화성|\bmars\b|martian",
    r"외계\s?행성|행성이\s?지나|exoplanet|transit",
    r"광도\s?곡선|변광|별빛|(?<![가-힣])별(?:의|들의|이)?\s?밝기|밝기가|light\s?curve|variable star",
    r"은하(?!수)|galax",
    r"(?<![가-힣])별(?=[·은을이의과와들]|\s|$)|별빛|항성|성운|성단|변광성|천체|밤하늘|하늘 사진|\bstars?\b|nebula",
    r"초신성|블랙홀|supernova|black hole",
    r"(?:인공|큐브)?위성|satellite|cubesat",
    r"궤도|부딪|우주\s?쓰레기|위성[가-힣]*\s(?:[가-힣]+\s)?지나|지나가는|\borbit|debris|conjunction",
    r"소행성|혜성|asteroid|comet", r"(?<!외계)(?<!외계 )행성(?!이\s?지나)|\bplanets?\b",
    r"망원경|관측한|천문대|천문\s?(?:자료|파일|사진)|telescope|observatory",
    r"파일|표로|좌표|\bfits\b",
    r"우주배경복사|우주론|우주가|암흑|빅뱅|하늘 전체|cosmolog|dark matter|big bang",
    r"언제|지나가는\s?(?:때|시간)|뜨고\s?지|when\b",
    r"기계학습|모델을 배우|딥러닝|machine learning|deep learning"))


_PHOTO = re.compile(r"사진|영상|image|photo")  # 어디에나 나오는 말이라 점수가 같을 때만 본다
_WORD = re.compile(r"[a-z][a-z0-9+-]{2,}|[가-힣]{2,}")
_TAIL = re.compile(r"(?<=[가-힣]{2})(?:에서|으로|까지|부터|하기|하는|에|을|를|이|가|은|는|의|와|과|로|도)$")
_COMMON = ("자료", "데이터", "사진", "영상", "보여", "보기", "보이", "만들", "만드", "하는", "찾", "계산", "여러", "다루", "나누", "프로그램", "화면", "대시보드",
           "알려", "알리", "알림", "미리", "컴퓨터", "과정", "모습", "the", "for", "and", "with", "from", "data", "image", "show", "find")


def _about(text):
    """글이 말하는 것들. 묶음의 번호. 태양계와 앞에서 지우는 말(태양광)은 태양 이야기가 아니다."""
    said = _NOT_SPACE.sub(" · ", text.lower()).replace("태양계", " ").replace("solar system", " ")
    return {n for n, same in enumerate(_SAME) if same.search(said)}


def _said(text):
    """점수가 같을 때 견줄 낱말. 어느 일에나 나오는 말은 뺀다."""
    return {_TAIL.sub("", w) for w in _WORD.findall(text.lower()) if not w.startswith(_COMMON)}


def by_fit(words, places, about=_about):
    """볼 곳을 자리마다 목적에 맞는 차례로. 모델을 부르지 않는다.

    겹치는 이야기(_SAME)마다 '맞는 목적'에 있으면 2, 이름이나 볼 것에만 있으면 1. 같은 자리의 여러 곳에 나올수록 덜 친다.
    점수가 같으면 사진을 다루는지, 낱말이 그대로 겹치는지, 다른 이야기가 적은지로 가른다. 겹치는 이야기가 없는 곳은 뒤에 적어 둔 차례 그대로 온다."""
    words = (words or "").lower()
    want, said, photo = about(words), _said(words), bool(_PHOTO.search(words))
    rows, held = [], {}
    for p in places:
        fits, looks = about(p[4]), about(f"{p[1]} {p[3]}")
        rows.append((p, fits, looks))
        for n in fits | looks:
            held[p[0], n] = held.get((p[0], n), 0) + 1

    def rank(row):
        p, fits, looks = row
        same, text = want & (fits | looks), f"{p[3]} {p[4]}".lower()
        if not same:
            return p[0], 0, 0, 0, 0
        score = sum((2 if n in fits else 1) / held[p[0], n] ** 0.5 for n in same)
        return p[0], -round(score, 6), -(photo and bool(_PHOTO.search(text))), -sum(w in text for w in said), len((fits | looks) - want)
    return tuple(p for p, *_ in sorted(rows, key=rank))


def find(words=""):
    """[(자리 이름, 이름, 주소, 볼 내용과 맞는 목적, 분야)]. 분야의 볼 곳은 자리마다 목적에 맞는 것부터. words 는 이 PC 안에서만 견준다."""
    from . import places_fields  # places_fields 가 이 파일의 by_fit 을 쓴다
    picked = [(p, "우주") for p in by_fit(words, SPACE)] if about_space(words) else []
    picked += places_fields.matching(words)
    return [(SLOT[n], name, url, f"{look}. 맞는 목적: {fits}", field) for (n, name, url, look, fits), field in [*picked, *((p, "범용") for p in GENERAL)]]
