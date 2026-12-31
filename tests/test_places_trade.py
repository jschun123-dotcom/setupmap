"""무역의 볼 곳과, 무역 이야기인지 가르는 말(fogmap/places_fields.py). 네 도메인의 시험(test_places_fields.py)과 같은 법.

무역은 확인된 곳만 넣어 수가 적으므로 '분야마다 30곳 넘게, 자리마다 둘 넘게'를 요구하지 않는다. 빈 자리는 범용의 볼 곳이 채운다.
문장은 규칙을 만들기 전에 적었다. 규칙을 고칠 때 문장을 규칙에 맞춰 바꾸지 않는다.
"""
import re
from pathlib import Path

import pytest

from fogmap import places, places_fields

TRADE = (
    "수입할 때 관세가 얼마인지 계산하기", "우리 제품의 HS 코드 찾아 주기", "해외에서 물건을 들여올 때 내는 세금 알아보기", "수출 서류를 자동으로 채우기",
    "나라별 수출입 통계를 그래프로 보기", "세관에서 물건이 어디까지 갔는지 알림", "FTA로 관세를 깎을 수 있는지 확인하기", "원산지 증명서 준비할 것 정리",
    "중국에서 부품을 수입하는 회사의 비용 계산", "통관이 늦어지는 까닭 찾기", "미국이 관세를 올리면 우리 회사에 생길 일 계산하기", "수입 식품 신고 순서 알려 주기",
    "무역 용어를 쉽게 풀어 주는 챗봇", "어느 나라에 우리 물건을 수출하면 좋을지 고르기", "인코텀즈에 따라 누가 운임을 내는지 보여 주기", "신용장에 틀린 곳이 있는지 보기",
    "find the hs code for a product", "import duty calculator", "trade statistics dashboard by country", "check rules of origin for a free trade agreement")

# 낱말만 닮은 것. 무역으로 보면 안 된다
OTHER = (
    # 수입: 번 돈
    "한 달 수입과 지출을 적는 가계부", "부수입 늘리는 방법 모으기", "유튜브 수입 계산하기", "프리랜서 수입 관리 화면", "광고 수입이 줄어든 날 알림", "수입이 들쭉날쭉한 사람의 저축 계획",
    # 다른 낱말 속에 든 글자
    "관세음보살 그림 모으기", "무역풍이 부는 때를 지도로 보기", "업무역량 평가표 만들기", "반장의 의무역할 정하기", "도서관세미나실 예약", "유통관리사 시험 문제 풀기", "국회 소통관 일정 보기",
    "하루 세번 약 먹는 시간 알림", "특수출입문 고장 알림", "MBTI로 여행지 고르기",
    # 뜻이 여럿인 말
    "휴대전화 요금제 견주기", "compare mobile phone tariffs", "electricity tariff by time of day", "export my notes to csv", "how to import a python module", "wedding customs around the world",
    "대출 사전심사 결과 알림", "커피콩 원산지마다 맛 견주기", "창고 품목 분류해서 정리하기", "통상 며칠 걸리는지 알려 주는 배송 안내", "공정무역 커피 가게 지도", "무역센터 근처 맛집", "농구 선수 FTA 기록 보기",
    "key fob battery reminder", "stock trade history viewer", "수능 해설서 요약하기", "게임 수출 총", "수입차 정비소 고르기", "read crystal structures from cif files")


def _wrong(sentences):
    return [(s, places_fields.about(s)) for s in sentences if "무역" in places_fields.about(s)]


def test_plain_words_about_trade_are_heard():
    assert [s for s in TRADE if "무역" not in places_fields.about(s)] == []


def test_words_that_only_look_like_trade_are_not():
    assert _wrong(OTHER) == []


# 규칙을 쓴 뒤에 적어 한 번 잰 문장. 처음 잰 값은 맞힘 12, 잘못 봄 1(각 20). 이것을 보고 규칙을 넓혔으므로 지금은 회귀 시험이다
LATER = (
    "외국에 화장품을 팔 때 필요한 허가 정리", "배로 보낸 물건이 언제 항구에 도착하는지 보기", "해외 직구한 물건 세금 미리 계산", "수출 상담 메일을 영어로 써 주기", "나라마다 물건 들여올 때 막는 품목 모아 보기",
    "환율이 바뀌면 수입 원가가 얼마나 오르는지 보기", "외국 거래처가 믿을 만한지 알아보기", "관세 환급 받을 수 있는지 알려 주기", "컨테이너 운임 비교하기", "우리 회사 제품의 상품 번호 자동으로 붙이기",
    "반덤핑 조사 소식 알림", "농산물 수입량과 국내 값의 관계 보기", "세관 신고서 빈칸 채우기", "전쟁이 무역에 준 영향 그래프로 보기", "수입업자가 지켜야 할 규칙 모으기",
    "estimate landed cost for imported goods", "track us tariff changes by product", "automate customs declaration forms", "find overseas buyers for my product", "compare export markets for korean cosmetics")
LATER_OTHER = (
    "수입 많은 직업 순위 보기", "월세 수입 정리하는 표", "주말 알바로 수입 올리기", "연관세포 그림 그리기", "보통관심 등급 정하기", "사진 파일 수출하기", "공연 수입 정산하기", "국제 학생 교류 행사 일정",
    "해외 여행 짐 싸기 목록", "해외로 사진 보내는 앱", "세관원 옷 그리기", "기부 수입과 지출 공개 화면", "시험 해설서 만들기", "local customs of japan for travelers", "import photos from my phone",
    "trade cards with friends", "export video in high quality", "customs in korean weddings", "water tariff comparison", "집안일 품목 분류표")


def test_sentences_written_after_the_rules():
    heard = [s for s in LATER if "무역" in places_fields.about(s)]
    assert len(LATER) == len(LATER_OTHER) == 20 and len(heard) >= 17 and len(_wrong(LATER_OTHER)) <= 1, (len(heard), _wrong(LATER_OTHER))


def test_sentences_of_other_fields_do_not_bring_trade():
    """네 도메인과 우주의 시험에 쓰는 문장. 새 분야가 있던 분야에 섞이지 않는다."""
    from test_places import OTHER as NOT_SPACE, SPACE
    from test_places_fields import OTHER as NONE, OURS, SAID
    said = [s for group in (*OURS.values(), *SPACE.values(), *(v for half in SAID.values() for v in half.values()), NONE, NOT_SPACE) for s in group]
    assert len(said) > 400 and _wrong(said) == []


# 조사 문서의 분야 말 열넷(결정 091). 말마다 처음 쓰는 사람이 적을 만한 한 줄
WORDS = {
    "HS": "HS 코드가 무엇인지", "류·호·소호": "HS 번호의 류와 호", "국가 세번": "HSK 번호 찾기", "해설서": "HS 해설서 읽기", "분류 의견": "품목분류 의견 모음", "통칙": "HS 통칙 차례대로",
    "사전심사·BTI": "품목분류 사전심사 받기", "판정 사례": "품목분류 사례 읽기", "HS 판": "HS 2028에서 바뀌는 것", "원산지": "특혜 원산지 기준", "CIF·FOB": "CIF 가격과 FOB 가격의 차이", "Incoterms": "Incoterms 정하기",
    "양허·실행 세율": "양허 세율과 실행 세율 견주기", "MTI": "MTI 품목 순위"}


def test_every_word_of_the_field_is_heard():
    assert len(WORDS) == 14 and [w for w, s in WORDS.items() if places_fields.about(s) != ["무역"]] == []


FIELD = places_fields.FIELDS["무역"]


def test_the_list_has_the_shape_of_the_others():
    assert len(FIELD.places) == 13 == len({p[2] for p in FIELD.places}) == len({p[1] for p in FIELD.places})
    for slot, name, url, look, fits in FIELD.places:
        assert slot in places.SLOT and url.startswith("https://") and all(t and t == t.strip() for t in (name, look, fits)), name
    assert FIELD.lists < {p[2] for p in FIELD.places} and {p[2] for p in FIELD.places} - FIELD.lists < places_fields.PICKABLE


def test_ruling_searches_are_never_listed():
    """세관의 판정 사례 검색(CROSS, EBTI)은 평가 과제의 정답 자료와 겹칠 수 있어 넣지 않는다(결정 091)."""
    every = [*places.GENERAL, *places.SPACE, *(p for f in places_fields.FIELDS.values() for p in f.places)]
    assert [p for p in every if re.search(r"rulings\.cbp\.gov|/ebti|customsmobile|\bcross\b|\bebti\b", " ".join(map(str, p)), re.I)] == []


def test_the_list_follows_the_document():
    """넣은 곳은 모두 문서의 '넣은 곳' 표에 있고, '뺀 곳' 표의 주소는 하나도 없다."""
    doc = (Path(__file__).parents[1] / "docs/research/분야부품_무역_2026-12-25.md").read_text(encoding="utf-8")
    _, kept, gone = re.split(r"\n## (?:넣은|뺀) 곳[^\n]*\n", doc)
    gone = gone.split("\n## ")[0]
    assert "미확인" not in kept, "약관을 확인하지 못한 곳은 넣지 않는다"
    urls = re.compile(r"https://[^\s|)]+")
    assert set(urls.findall(kept)) == {p[2] for p in FIELD.places}
    assert len(set(urls.findall(gone))) == 15 and not set(urls.findall(gone)) & {p[2] for p in FIELD.places}


# (목적, 자리, 앞 둘에 하나는 들어야 할 곳). 목록을 적은 뒤에 정했다
FIRST_TWO = (
    ("나라별 수출입 통계를 그래프로 보기", 4, {"세계 무역 통계(WITS)"}), ("미국이 관세를 올리면 우리 회사에 생길 일 계산하기", 4, {"미국 관세율표(HTS)", "WTO 관세와 무역 자료"}),
    ("FTA로 관세를 깎을 수 있는지 확인하기", 11, {"관세청 FTA 포털"}), ("우리 제품의 HS 코드 찾아 주기", 15, {"HS 2022(지금 쓰는 판)"}), ("인코텀즈에 따라 누가 운임을 내는지 보여 주기", 15, {"인코텀즈(ICC)"}))


@pytest.mark.parametrize("words,slot,good", FIRST_TWO)
def test_a_fitting_place_is_in_the_first_two(words, slot, good):
    first = [p[1] for p in places_fields.by_fit(words, FIELD) if p[0] == slot][:2]
    assert good & set(first), first


def test_the_tool_shows_trade_before_the_general_ones():
    """쓰던 AI 안의 도구가 읽는 길."""
    found = places.find("수입할 때 관세가 얼마인지 계산하기")
    assert [f[4] for f in found] == ["무역"] * 13 + ["범용"] * len(places.GENERAL)


# 영어 tariff 는 관세이면서 요금이다. 규칙을 고치기 전에 적었다
FEES = (
    "compare broadband tariffs", "find the cheapest internet tariff for my home", "which mobile tariff suits me", "sim only tariff comparison", "tariff comparison for prepaid sim cards", "roaming tariffs in europe",
    "electricity tariffs", "switch to a cheaper energy tariff automatically", "which tariff is best for my electricity use", "off-peak electricity tariff alerts", "gas and electric tariff calculator", "feed-in tariff income for solar panels",
    "water and sewage tariffs explained", "fibre broadband and landline tariffs on one page", "tariff for charging my ev at night", "taxi tariff calculator", "hotel room tariffs by season", "telecom tariffs dashboard",
    "휴대전화 tariff 견주기", "인터넷 요금 tariff 비교표", "전기 요금 tariff 시간대별로 보기", "알뜰폰 요금제 추천하기", "해외 로밍 요금제 견주기", "인터넷 요금제 바꿀 때 알림", "전기 요금제 고르기", "가스와 수도 요금 한눈에 보기",
    # 규칙을 고친 뒤에 적은 것
    "best value broadband tariff finder", "my electricity supplier changed my tariff", "monthly phone tariff tracker", "tariff switching reminder for energy customers", "night tariff for heating water", "5g data tariffs in korea",
    "parking tariff map", "tariff 별 통신사 요금 표", "gas tariff history chart", "compare the tariffs of three internet providers", "휴대전화 tariff를 견주기")
DUTIES = (
    "import tariff calculator", "look up a tariff schedule", "us tariffs on mobile phones", "tariffs on imported electricity meters", "import tariffs for telecom equipment", "mobile phone import tariffs by country",
    "tariff rates for internet routers imported from china", "track tariff changes in a mobile app", "tariff alerts on my phone", "how tariffs on gas and energy change prices", "retaliatory tariffs on water pumps", "tariff data by country",
    "tariff code search for phone cases", "electricity cable customs tariff", "휴대전화 관세율 찾기", "전기 제품 수입할 때 관세 계산하기", "인터넷으로 산 물건의 관세 계산", "통신 장비 수출 절차 정리",
    # 규칙을 고친 뒤에 적은 것. 마지막 줄은 처음에 놓쳐(토씨가 붙은 tariff) 고침
    "average tariff by product", "steel tariff impact on car prices", "tariffs announced this week", "tariff classification helper", "does a tariff apply to my phone case import", "new tariffs on energy imports from canada",
    "tariff refund checklist for importers", "tariff schedule search by hts number", "reciprocal tariffs explained simply", "미국 tariff가 오르면 휴대전화 값이 얼마나 오를지")


def test_tariff_as_a_fee_is_not_trade():
    assert _wrong(FEES) == []


def test_tariff_as_a_duty_is_still_trade():
    assert [s for s in DUTIES if "무역" not in places_fields.about(s)] == []
