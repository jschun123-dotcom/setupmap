"""교통, 자연어 처리, 의료 영상, 생명과학 이야기인지 가르는 말(fogmap/places_fields.py). 우주의 시험(test_places.py)과 같은 법.

문장은 그 분야를 모르는 사람이 쓸 만한 말로, 규칙을 만들기 전에 적었다. 규칙을 고칠 때 문장을 규칙에 맞춰 바꾸지 않는다.
"""
import json
from pathlib import Path

import pytest

from fogmap import places, places_fields

OURS = {
    "교통": (
        "버스가 언제 오는지 알려 주는 화면", "출퇴근 시간에 어느 도로가 막히는지 미리 알기", "지하철이 덜 붐비는 칸 추천하기", "학교 앞 교통사고가 잦은 곳 지도로 보기",
        "주차할 자리가 있는 곳 찾아 주는 앱", "공유 자전거가 모자랄 정류소 예측하기", "횡단보도 신호가 짧은 곳 찾기", "휠체어로 다닐 수 있는 길 안내",
        "CCTV 영상에서 차량 수 세기", "택시 수요가 많은 동네 예측", "배달 기사가 도는 길을 짧게 만들기", "도시에서 더운 동네 찾기", "새 아파트가 생기면 길이 얼마나 막힐지 계산",
        "전동 킥보드가 아무 데나 세워진 곳 신고", "버스 노선을 어디에 더 놓으면 좋을지 정하기", "traffic congestion forecast for my city",
        "밤에 걷기 안전한 골목 알려 주기", "유동인구를 보고 가게 자리 고르기", "고속도로 휴게소 붐비는 시간 보기", "bike sharing demand prediction"),
    "자연어 처리": (
        "고객 후기를 좋은 말과 나쁜 말로 나누기", "긴 회의록을 짧게 요약하기", "할머니 사투리를 표준말로 바꾸기", "외국 손님 메뉴판 번역해 주는 앱", "맞춤법 틀린 곳 고쳐 주기",
        "강의 녹음을 글로 받아 적기", "회사 문서에서 질문에 맞는 답 찾아 주기", "뉴스 기사를 주제별로 모으기", "악성 댓글 가려내기", "아이에게 동화를 지어 주는 챗봇",
        "영상에 자막 자동으로 달기", "비슷한 문장 찾기", "계약서에서 중요한 조항 뽑기", "글의 난이도를 재서 초등학생용으로 쉽게 고치기", "손글씨 편지를 글자로 옮기기",
        "이메일을 급한 것과 아닌 것으로 나누기", "사라져 가는 제주말 단어 모으기", "글쓴이가 화났는지 알아보기", "summarize long documents", "chatbot that answers questions from our manual"),
    "의료 영상": (
        "가슴 엑스레이에서 폐렴 찾기", "CT 사진에서 폐 결절 표시하기", "뇌 MRI에서 종양 크기 재기", "피부 사진으로 점이 위험한지 보기", "눈 속 사진으로 당뇨 합병증 알아보기",
        "초음파 영상에서 아기 머리 둘레 재기", "위내시경 영상에서 용종 찾기", "현미경으로 찍은 암 조직 사진 나누기", "엑스레이에서 뼈가 부러진 곳 찾기", "치과 엑스레이에서 충치 찾기",
        "CT에서 간과 콩팥을 따로 칠하기", "유방 촬영 사진에서 이상한 덩어리 찾기", "병원 영상 파일에서 환자 이름 지우기", "심장 초음파로 심장이 뛰는 힘 재기", "MRI를 빨리 찍어도 선명하게 만들기",
        "뇌출혈 사진을 급한 순서로 보여 주기", "의사가 영상 판독하는 것을 돕는 화면", "segment organs in ct scans", "detect tumors in brain mri", "chest x-ray classification"),
    "생명과학": (
        "유전자 검사 결과를 쉽게 풀어 주기", "단백질 모양 예측하기", "암과 관련된 유전자 찾기", "DNA 염기서열을 비교해서 얼마나 가까운 종인지 보기", "세포가 자라는 사진에서 세포 수 세기",
        "새 약이 될 만한 물질 고르기", "바이러스가 어떻게 변하는지 나무 그림으로 보기", "장 속 미생물 종류 알아보기", "어떤 돌연변이가 병을 일으키는지 알기", "항체가 잘 붙는지 미리 계산하기",
        "식물 유전체에서 가뭄에 강한 부분 찾기", "세포 하나하나의 유전자 발현을 종류별로 나누기", "효소가 잘 일하는 온도 예측", "희귀 유전병 정보 모아 보기", "실험실 세포 배양 기록 정리",
        "세균이 항생제에 듣는지 예측하기", "생물 실험 순서를 자동으로 적기", "single cell rna sequencing clustering", "protein structure prediction", "find drug candidates for a target gene"),
}
# 낱말만 닮은 것. 넷 가운데 어느 것도 아니어야 한다
OTHER = (
    "3주차 학습 계획 짜기", "홈페이지 트래픽이 몰릴 때 서버 늘리기", "이 정도로 매운 라면 고르기", "버스킹 공연 일정 모으기", "보행기 중고 거래",
    "행사 사전 예약 받기", "글램핑장 비교하기", "프로그래밍 언어 인기 순위 그래프", "말 타기 체험 예약", "이글루 만드는 게임", "초음파 세척기 고르기", "병원 홍보 영상 만들기",
    "공항 엑스레이 검색대 줄 서기 게임", "단백질 보충제 가격 견주기", "컴퓨터 바이러스 막기", "엑셀 셀 색 바꾸기", "고단백 식단 짜기", "휴대전화 요금제 견주기", "겨울 눈 사진 대회",
    "화분에 물 주는 때 알림", "저녁 요리 고르기", "태양 폭발 예보 대시보드", "외계행성이 별 앞을 지나가는 때 찾기", "exoplanet transit light curve", "동네 도서관 책 추천")


@pytest.mark.parametrize("field", OURS)
def test_plain_words_about_the_field_are_heard(field):
    assert len(OURS[field]) == 20 and [s for s in OURS[field] if field not in places_fields.about(s)] == []


def test_words_that_only_look_alike_are_not():
    assert len(OTHER) == 25 and [(s, places_fields.about(s)) for s in OTHER if places_fields.about(s)] == []


def test_other_fields_do_not_crowd_in():
    """남의 분야로도 보이는 문장은 적어야 한다. 걸친 문장(암 조직 사진 등)은 둘 다 나와도 된다."""
    both = [(f, s, places_fields.about(s)) for f, all_ in OURS.items() for s in all_ if len(places_fields.about(s)) > 1]
    assert len(both) <= 6, both


# 규칙을 모르는 다른 세션이 쓴 문장(분야마다 50, 아닌 것 100)으로 보는 회귀 시험. 합격 기준은 조사 문서에 적은 값 그대로다.
# '안 본 것'은 규칙을 고칠 때 문장을 열어 보지 않은 절반이지만, 고친 뒤 점수를 다시 보았으므로 독립 시험의 값이 아니다.
# 처음 보는 말을 얼마나 알아듣는지 말하려면 새 문장을 받아 한 번만 잰다.
SAID = json.loads((Path(__file__).parent / "fixtures/field_sentences.json").read_text(encoding="utf-8"))


# 하한은 분야마다 둔다. 합쳐 세면 한 분야가 나빠져도 다른 분야가 가린다.
@pytest.mark.parametrize("half,heard,wrong", (
    ("본 것", {"교통": 25, "자연어 처리": 25, "의료 영상": 25, "생명과학": 25}, 2),
    ("안 본 것", {"교통": 21, "자연어 처리": 20, "의료 영상": 17, "생명과학": 21}, 12)))
def test_sentences_by_someone_who_never_saw_the_rules(half, heard, wrong):
    got = {f: sum(f in places_fields.about(s) for s in SAID[half][f]) for f in OURS}
    off = sum(bool(places_fields.about(s)) for s in SAID[half]["아님"])
    assert {len(SAID[half][f]) for f in OURS} == {25} and len(SAID[half]["아님"]) == 50
    assert [f for f in OURS if got[f] < heard[f]] == [] and off <= wrong, (got, off)


@pytest.mark.parametrize("field", OURS)
def test_every_field_is_like_space(field):
    listed = places_fields.FIELDS[field].places
    assert 30 < len(listed) <= 50 and len({p[2] for p in listed}) == len(listed) == len({p[1] for p in listed})
    for slot, name, url, look, fits in listed:
        assert slot in places.SLOT and url.startswith("https://") and all(t and t == t.strip() for t in (name, look, fits)), name
    count = {n: sum(p[0] == n for p in listed) for n in places.SLOT}
    # 7(스킬·MCP)은 둘을 못 채워도 됨. 13(아키텍처)은 분야를 가리지 않아 범용 목록에만, 14와 15는 나누기 전의 한 자리라 합쳐서 둘
    assert all(count[n] >= 2 for n in (2, 3, 4, 5, 6, 8, 9, 10, 11, 12)) and count[14] + count[15] >= 2, count
    assert places_fields.LISTS[field] <= {p[2] for p in listed}


def test_no_place_is_listed_twice_across_the_lists():
    every = [p[2] for p in (*places.GENERAL, *places.SPACE)] + [p[2] for f in places_fields.FIELDS.values() for p in f.places]
    assert len(every) == len(set(every))


# 앞 둘에 하나는 들어야 할 곳. (목적, 자리, 이름들)
FIRST_TWO = (
    ("버스가 언제 오는지 알려 주는 화면", 4, {"Mobility Database", "Transitland"}), ("버스가 언제 오는지 알려 주는 화면", 15, {"GTFS 실시간 규격", "GTFS 규격"}),
    ("학교 앞 교통사고가 잦은 곳 지도로 보기", 4, {"미국 교통사고 자료(FARS)", "영국 도로 사고 자료"}), ("배달 기사가 도는 길을 짧게 만들기", 3, {"VROOM"}),
    ("외국 손님 메뉴판 번역해 주는 앱", 4, {"OPUS", "FLORES+"}), ("외국 손님 메뉴판 번역해 주는 앱", 6, {"NLLB-200", "OPUS-MT(헬싱키 대학)"}), ("강의 녹음을 글로 받아 적기", 6, {"Whisper"}),
    ("맞춤법 틀린 곳 고쳐 주기", 3, {"맞춤법 고치기의 원리(Norvig)", "Hunspell"}),
    ("가슴 엑스레이에서 폐렴 찾기", 6, {"TorchXRayVision"}), ("CT에서 간과 콩팥을 따로 칠하기", 6, {"TotalSegmentator"}), ("CT 사진에서 폐 결절 표시하기", 4, {"LUNA16"}),
    ("단백질 모양 예측하기", 4, {"RCSB 단백질 구조(PDB)", "AlphaFold 구조 DB"}), ("단백질 모양 예측하기", 6, {"AlphaFold", "ESM-2"}),
    ("세포 하나하나의 유전자 발현을 종류별로 나누기", 4, {"CZ CELLxGENE"}), ("세포가 자라는 사진에서 세포 수 세기", 6, {"Cellpose"}))


@pytest.mark.parametrize("words,slot,good", FIRST_TWO)
def test_a_fitting_place_is_in_the_first_two(words, slot, good):
    field, = [f for f in places_fields.about(words)][:1]
    listed = places_fields.FIELDS[field]
    assert good <= {p[1] for p in listed.places}, "이름이 목록에 없음"
    first = [p[1] for p in places_fields.by_fit(words, listed) if p[0] == slot][:2]
    assert good & set(first), first


def test_find_adds_the_field_before_the_general_ones():
    found = places.find("가슴 엑스레이에서 폐렴 찾기")
    assert found[0][4] == "의료 영상" and found[-1][4] == "범용"
    assert {f[4] for f in places.find("태양 폭발 예보 대시보드")} == {"우주", "범용"} and {f[4] for f in places.find("저녁 요리")} == {"범용"}
