"""라이선스 목록: 상업 이용, 고치기, 공개 의무, 출처 표시를 네 칸으로. 법률 조언이 아니다.

줄마다 (이름, 무엇의, 상업 이용, 고치기, 공개 의무, 출처 표시, 덧붙임, 주소, 근거).
- 이름은 SPDX 의 이름. SPDX 에 없는 것(공공누리, 모델의 약관)은 여기서 지은 이름이고 OURS 에 있다
- 근거 C: choosealicense.com 의 규칙표를 옮김(CC BY 3.0). T: 2026-12-23 에 그 원문이나 공식 요약을 열어 읽음. U: 원문을 읽지 못함(네 칸이 모두 "원문 확인")
- 상태(state)는 근거에서 정해진다. C 는 2차 자료라 "추론(2차 자료)", T 는 "확인", U 와 모르는 이름은 "미확인". 네 칸을 보일 때 함께 보인다
- 확실하지 않은 칸은 "원문 확인"이다. 목록에 없는 이름도 네 칸이 모두 "원문 확인"으로 나온다. 짐작해서 채우지 않는다
SPDX 의 이름 전체(745개)는 spdx_ids.json. 근거: docs/research/라이선스_목록_2026-12-23.md
"""
import json
import re
from functools import cache
from pathlib import Path
from typing import NamedTuple

NOTICE = "법률 조언이 아닙니다. 쓰기 전에 원문을 확인하세요."
ASK = "원문 확인"
C, T, U = "choosealicense.com", "원문", "못 읽음"
STATE = {C: "추론(2차 자료)", T: "확인", U: "미확인", "": "미확인"}


class License(NamedTuple):
    name: str
    of: str        # 소프트웨어 · 자료 · 글·그림·자료 · 글꼴 · 하드웨어 · 모델
    commercial: str
    modify: str
    share: str     # 내놓을 때 함께 열어야 하는 것
    credit: str
    note: str
    url: str
    basis: str

    @property
    def state(self):
        """네 칸의 판단을 얼마나 믿을 수 있나. 2차 자료에서 옮긴 것은 확정값이 아니다."""
        return STATE[self.basis]


LICENSES = tuple(License(*row) for row in (
    ("0BSD", "소프트웨어", "됨", "됨", "없음", "없음", "", "https://choosealicense.com/licenses/0bsd/", C),
    ("AFL-3.0", "소프트웨어", "됨", "됨", "없음", "밝힘", "", "https://choosealicense.com/licenses/afl-3.0/", C),
    ("AGPL-3.0-only", "소프트웨어", "됨", "됨", "내놓을 때 전체를 같은 조건으로, 소스도(서버에서 쓰게만 해도)", "밝힘", "", "https://choosealicense.com/licenses/agpl-3.0/", C),
    ("AGPL-3.0-or-later", "소프트웨어", "됨", "됨", "내놓을 때 전체를 같은 조건으로, 소스도(서버에서 쓰게만 해도)", "밝힘", "", "https://choosealicense.com/licenses/agpl-3.0/", C),
    ("Apache-2.0", "소프트웨어", "됨", "됨", "없음", "밝힘", "", "https://choosealicense.com/licenses/apache-2.0/", C),
    ("Artistic-2.0", "소프트웨어", "됨", "됨", "없음", "밝힘", "", "https://choosealicense.com/licenses/artistic-2.0/", C),
    ("BlueOak-1.0.0", "소프트웨어", "됨", "됨", "없음", "밝힘", "", "https://choosealicense.com/licenses/blueoak-1.0.0/", C),
    ("BSD-2-Clause", "소프트웨어", "됨", "됨", "없음", "밝힘", "", "https://choosealicense.com/licenses/bsd-2-clause/", C),
    ("BSD-2-Clause-Patent", "소프트웨어", "됨", "됨", "없음", "밝힘", "", "https://choosealicense.com/licenses/bsd-2-clause-patent/", C),
    ("BSD-3-Clause", "소프트웨어", "됨", "됨", "없음", "밝힘", "", "https://choosealicense.com/licenses/bsd-3-clause/", C),
    ("BSD-3-Clause-Clear", "소프트웨어", "됨", "됨", "없음", "밝힘", "", "https://choosealicense.com/licenses/bsd-3-clause-clear/", C),
    ("BSD-4-Clause", "소프트웨어", "됨", "됨", "없음", "밝힘", "", "https://choosealicense.com/licenses/bsd-4-clause/", C),
    ("BSL-1.0", "소프트웨어", "됨", "됨", "없음", "소스로 줄 때 밝힘", "", "https://choosealicense.com/licenses/bsl-1.0/", C),
    ("CC-BY-4.0", "글·그림·자료", "됨", "됨", "없음", "밝힘", "코드에는 권하지 않음", "https://choosealicense.com/licenses/cc-by-4.0/", C),
    ("CC-BY-SA-4.0", "글·그림·자료", "됨", "됨", "내놓을 때 전체를 같은 조건으로", "밝힘", "코드에는 권하지 않음", "https://choosealicense.com/licenses/cc-by-sa-4.0/", C),
    ("CC0-1.0", "글·그림·자료", "됨", "됨", "없음", "없음", "상표와 특허의 권리는 주지 않음", "https://choosealicense.com/licenses/cc0-1.0/", C),
    ("CECILL-2.1", "소프트웨어", "됨", "됨", "내놓을 때 전체를 같은 조건으로, 소스도(서버에서 쓰게만 해도)", "밝힘", "", "https://choosealicense.com/licenses/cecill-2.1/", C),
    ("CERN-OHL-P-2.0", "하드웨어", "됨", "됨", "없음", "밝힘", "", "https://choosealicense.com/licenses/cern-ohl-p-2.0/", C),
    ("CERN-OHL-S-2.0", "하드웨어", "됨", "됨", "내놓을 때 전체를 같은 조건으로, 소스도", "밝힘", "", "https://choosealicense.com/licenses/cern-ohl-s-2.0/", C),
    ("CERN-OHL-W-2.0", "하드웨어", "됨", "됨", "그 라이브러리를 고친 것만 같은 조건으로, 소스도", "밝힘", "", "https://choosealicense.com/licenses/cern-ohl-w-2.0/", C),
    ("ECL-2.0", "소프트웨어", "됨", "됨", "없음", "밝힘", "", "https://choosealicense.com/licenses/ecl-2.0/", C),
    ("EPL-1.0", "소프트웨어", "됨", "됨", "내놓을 때 전체를 같은 조건으로, 소스도", "밝힘", "", "https://choosealicense.com/licenses/epl-1.0/", C),
    ("EPL-2.0", "소프트웨어", "됨", "됨", "내놓을 때 전체를 같은 조건으로, 소스도", "밝힘", "", "https://choosealicense.com/licenses/epl-2.0/", C),
    ("EUPL-1.1", "소프트웨어", "됨", "됨", "내놓을 때 전체를 같은 조건으로, 소스도(서버에서 쓰게만 해도)", "밝힘", "", "https://choosealicense.com/licenses/eupl-1.1/", C),
    ("EUPL-1.2", "소프트웨어", "됨", "됨", "내놓을 때 전체를 같은 조건으로, 소스도(서버에서 쓰게만 해도)", "밝힘", "", "https://choosealicense.com/licenses/eupl-1.2/", C),
    ("GFDL-1.3-only", "글·그림·자료", "됨", "됨", "내놓을 때 전체를 같은 조건으로, 소스도", "밝힘", "", "https://choosealicense.com/licenses/gfdl-1.3/", C),
    ("GFDL-1.3-or-later", "글·그림·자료", "됨", "됨", "내놓을 때 전체를 같은 조건으로, 소스도", "밝힘", "", "https://choosealicense.com/licenses/gfdl-1.3/", C),
    ("GPL-2.0-only", "소프트웨어", "됨", "됨", "내놓을 때 전체를 같은 조건으로, 소스도", "밝힘", "", "https://choosealicense.com/licenses/gpl-2.0/", C),
    ("GPL-2.0-or-later", "소프트웨어", "됨", "됨", "내놓을 때 전체를 같은 조건으로, 소스도", "밝힘", "", "https://choosealicense.com/licenses/gpl-2.0/", C),
    ("GPL-3.0-only", "소프트웨어", "됨", "됨", "내놓을 때 전체를 같은 조건으로, 소스도", "밝힘", "", "https://choosealicense.com/licenses/gpl-3.0/", C),
    ("GPL-3.0-or-later", "소프트웨어", "됨", "됨", "내놓을 때 전체를 같은 조건으로, 소스도", "밝힘", "", "https://choosealicense.com/licenses/gpl-3.0/", C),
    ("ISC", "소프트웨어", "됨", "됨", "없음", "밝힘", "", "https://choosealicense.com/licenses/isc/", C),
    ("LGPL-2.1-only", "소프트웨어", "됨", "됨", "그 라이브러리를 고친 것만 같은 조건으로, 소스도", "밝힘", "", "https://choosealicense.com/licenses/lgpl-2.1/", C),
    ("LGPL-2.1-or-later", "소프트웨어", "됨", "됨", "그 라이브러리를 고친 것만 같은 조건으로, 소스도", "밝힘", "", "https://choosealicense.com/licenses/lgpl-2.1/", C),
    ("LGPL-3.0-only", "소프트웨어", "됨", "됨", "그 라이브러리를 고친 것만 같은 조건으로, 소스도", "밝힘", "", "https://choosealicense.com/licenses/lgpl-3.0/", C),
    ("LGPL-3.0-or-later", "소프트웨어", "됨", "됨", "그 라이브러리를 고친 것만 같은 조건으로, 소스도", "밝힘", "", "https://choosealicense.com/licenses/lgpl-3.0/", C),
    ("LPPL-1.3c", "소프트웨어", "됨", "됨", "고친 것의 소스", "밝힘", "", "https://choosealicense.com/licenses/lppl-1.3c/", C),
    ("MIT", "소프트웨어", "됨", "됨", "없음", "밝힘", "", "https://choosealicense.com/licenses/mit/", C),
    ("MIT-0", "소프트웨어", "됨", "됨", "없음", "없음", "", "https://choosealicense.com/licenses/mit-0/", C),
    ("MPL-2.0", "소프트웨어", "됨", "됨", "고친 파일만 같은 조건으로, 소스도", "밝힘", "", "https://choosealicense.com/licenses/mpl-2.0/", C),
    ("MS-PL", "소프트웨어", "됨", "됨", "없음", "밝힘", "", "https://choosealicense.com/licenses/ms-pl/", C),
    ("MS-RL", "소프트웨어", "됨", "됨", "고친 파일만 같은 조건으로, 소스도", "밝힘", "", "https://choosealicense.com/licenses/ms-rl/", C),
    ("MulanPSL-2.0", "소프트웨어", "됨", "됨", "없음", "밝힘", "", "https://choosealicense.com/licenses/mulanpsl-2.0/", C),
    ("NCSA", "소프트웨어", "됨", "됨", "없음", "밝힘", "", "https://choosealicense.com/licenses/ncsa/", C),
    ("ODbL-1.0", "자료", "됨", "됨", "내놓을 때 전체를 같은 조건으로, 소스도", "밝힘", "", "https://choosealicense.com/licenses/odbl-1.0/", C),
    ("OFL-1.1", "글꼴", "됨", "됨", "내놓을 때 전체를 같은 조건으로", "밝힘", "글꼴만 따로 파는 것은 안 됨", "https://choosealicense.com/licenses/ofl-1.1/", C),
    ("OSL-3.0", "소프트웨어", "됨", "됨", "내놓을 때 전체를 같은 조건으로, 소스도(서버에서 쓰게만 해도)", "밝힘", "", "https://choosealicense.com/licenses/osl-3.0/", C),
    ("PostgreSQL", "소프트웨어", "됨", "됨", "없음", "밝힘", "", "https://choosealicense.com/licenses/postgresql/", C),
    ("Unlicense", "소프트웨어", "됨", "됨", "없음", "없음", "", "https://choosealicense.com/licenses/unlicense/", C),
    ("UPL-1.0", "소프트웨어", "됨", "됨", "없음", "밝힘", "", "https://choosealicense.com/licenses/upl-1.0/", C),
    ("Vim", "소프트웨어", "됨", "됨", "내놓을 때 전체를 같은 조건으로, 소스도", "밝힘", "", "https://choosealicense.com/licenses/vim/", C),
    ("WTFPL", "소프트웨어", "됨", "됨", "없음", "없음", "", "https://choosealicense.com/licenses/wtfpl/", C),
    ("Zlib", "소프트웨어", "됨", "됨", "없음", "소스로 줄 때 밝힘", "", "https://choosealicense.com/licenses/zlib/", C),
    ("CC-BY-NC-4.0", "글·그림·자료", "안 됨", "됨", "없음", "밝힘", "", "https://creativecommons.org/licenses/by-nc/4.0/deed.en", T),
    ("CC-BY-NC-SA-4.0", "글·그림·자료", "안 됨", "됨", "내놓을 때 전체를 같은 조건으로", "밝힘", "", "https://creativecommons.org/licenses/by-nc-sa/4.0/deed.en", T),
    ("CC-BY-ND-4.0", "글·그림·자료", "됨", "고친 것을 나눠 줄 수 없음", "없음", "밝힘", "", "https://creativecommons.org/licenses/by-nd/4.0/deed.en", T),
    ("CC-BY-NC-ND-4.0", "글·그림·자료", "안 됨", "고친 것을 나눠 줄 수 없음", "없음", "밝힘", "", "https://creativecommons.org/licenses/by-nc-nd/4.0/deed.en", T),
    ("CDLA-Permissive-2.0", "자료", "됨", "됨", "없음", "협약의 글을 함께 줌", "배운 결과에는 조건이 없음", "https://cdla.dev/permissive-2-0/", T),
    ("CDLA-Sharing-1.0", "자료", "됨", "됨", "내놓을 때 전체를 같은 조건으로", "밝힘", "", "https://cdla.dev/sharing-1-0/", T),
    ("ODC-By-1.0", "자료", "됨", "됨", "없음", "밝힘", "", "https://opendatacommons.org/licenses/by/1-0/", T),
    ("PDDL-1.0", "자료", "됨", "됨", "없음", "없음", "", "https://opendatacommons.org/licenses/pddl/1-0/", T),
    ("OGL-UK-3.0", "자료", "됨", "됨", "없음", "밝힘", "영국 정부 자료", "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/", T),
    ("SSPL-1.0", "소프트웨어", "조건 있음", "됨", "서비스로 내놓으면 서비스 전체의 소스", "밝힘", "OSI 승인이 아님", "https://spdx.org/licenses/SSPL-1.0.html", T),
    ("BUSL-1.1", "소프트웨어", "조건 있음", "됨", "원문 확인", "밝힘", "실제 서비스에는 따로 허락한 만큼만. 정한 날(늦어도 4년) 뒤에 다른 라이선스로 바뀜", "https://spdx.org/licenses/BUSL-1.1.html", T),
    ("Elastic-2.0", "소프트웨어", "조건 있음", "됨", "없음", "밝힘", "남에게 관리형 서비스로 내놓을 수 없음", "https://spdx.org/licenses/Elastic-2.0.html", T),
    ("PolyForm-Noncommercial-1.0.0", "소프트웨어", "안 됨", "됨", "없음", "밝힘", "", "https://spdx.org/licenses/PolyForm-Noncommercial-1.0.0.html", T),
    ("JSON", "소프트웨어", "원문 확인", "됨", "없음", "밝힘", "'좋은 일에만 쓰라'는 문장이 있음", "https://spdx.org/licenses/JSON.html", T),
    ("KOGL-0", "글·그림·자료", "됨", "됨", "없음", "없음", "공공누리 제0유형", "https://www.kogl.or.kr/info/license.do", T),
    ("KOGL-1", "글·그림·자료", "됨", "됨", "없음", "밝힘", "공공누리 제1유형", "https://www.kogl.or.kr/info/license.do", T),
    ("KOGL-2", "글·그림·자료", "안 됨", "됨", "없음", "밝힘", "공공누리 제2유형", "https://www.kogl.or.kr/info/license.do", T),
    ("KOGL-3", "글·그림·자료", "됨", "안 됨", "없음", "밝힘", "공공누리 제3유형", "https://www.kogl.or.kr/info/license.do", T),
    ("KOGL-4", "글·그림·자료", "안 됨", "안 됨", "없음", "밝힘", "공공누리 제4유형", "https://www.kogl.or.kr/info/license.do", T),
    ("KOGL-AI", "글·그림·자료", "조건 있음", "됨", "없음", "그대로 옮긴 답에는 밝힘", "공공누리 AI유형. 인공지능 학습에만. 학습용 자료로 만들어 되파는 것은 안 됨", "https://www.kogl.or.kr/info/license.do", T),
    ("CreativeML-OpenRAIL-M", "모델", "원문 확인", "됨", "쓰면 안 되는 일의 목록을 이어 붙임", "라이선스 글을 함께 줌", "쓰면 안 되는 일이 정해져 있음", "https://huggingface.co/spaces/CompVis/stable-diffusion-license/raw/main/license.txt", T),
    ("CreativeML-OpenRAIL++-M", "모델", "원문 확인", "됨", "쓰면 안 되는 일의 목록을 이어 붙임", "라이선스 글을 함께 줌", "쓰면 안 되는 일이 정해져 있음", "https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0/raw/main/LICENSE.md", T),
    ("BigScience-OpenRAIL-M", "모델", "원문 확인", "원문 확인", "원문 확인", "원문 확인", "쓰면 안 되는 일이 정해져 있는 갈래(RAIL)", "https://www.licenses.ai/ai-licenses", U),
    ("Llama-3.1-Community", "모델", "조건 있음", "됨", "만든 모델의 이름 앞에 Llama", "'Built with Llama'를 보임", "월 사용자가 7억 명을 넘으면 따로 허락", "https://www.llama.com/llama3_1/license/", T),
    ("Llama-4-Community", "모델", "조건 있음", "원문 확인", "원문 확인", "'Built with Llama'를 보임", "월 사용자가 7억 명을 넘으면 따로 허락", "https://www.llama.com/llama4/license/", T),
    ("Gemma-Terms", "모델", "원문 확인", "됨", "쓰면 안 되는 일의 목록을 이어 붙임", "약관과 알림 글을 함께 줌", "쓰면 안 되는 일이 정해져 있음", "https://ai.google.dev/gemma/terms", T),
))
OURS = {r.name for r in LICENSES if r.name.startswith(("KOGL", "CreativeML", "BigScience", "Llama", "Gemma"))}
# Hugging Face 와 GitHub 이 쓰는 이름. -only 와 -or-later 는 네 칸이 같아 앞의 것으로 본다
_ALIAS = {"gpl-2.0": "GPL-2.0-only", "gpl-3.0": "GPL-3.0-only", "lgpl-2.1": "LGPL-2.1-only", "lgpl-3.0": "LGPL-3.0-only", "agpl-3.0": "AGPL-3.0-only", "gfdl-1.3": "GFDL-1.3-only",
          "creativeml-openrail-m": "CreativeML-OpenRAIL-M", "openrail++": "CreativeML-OpenRAIL++-M", "bigscience-openrail-m": "BigScience-OpenRAIL-M",
          "llama3.1": "Llama-3.1-Community", "llama4": "Llama-4-Community", "gemma": "Gemma-Terms", "cc0": "CC0-1.0", "apache 2.0": "Apache-2.0", "apache license 2.0": "Apache-2.0", "mit license": "MIT"}
_BY_NAME = {r.name.lower(): r for r in LICENSES}


@cache
def spdx():
    """{SPDX 이름: [온 이름, OSI 승인, 더는 쓰지 않는 이름]}"""
    return json.loads((Path(__file__).parent / "spdx_ids.json").read_text(encoding="utf-8"))["목록"]


def look(name):
    """이름 하나의 네 칸. 모르는 이름이면 모두 '원문 확인'. 비슷한 이름으로 짐작하지 않는다(CC-BY-4.0 과 CC-BY-NC-4.0 은 다르다)."""
    said = re.sub(r"\s+", " ", (name or "").strip().lower())
    found = _BY_NAME.get(_ALIAS.get(said, said).lower())
    if found:
        return found
    known = next((k for k in spdx() if k.lower() == said), None)
    return License(known or (name or "").strip() or "이름 없음", "모름", ASK, ASK, ASK, ASK, "", f"https://spdx.org/licenses/{known}.html" if known else "", "")
