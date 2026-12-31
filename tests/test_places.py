"""우주 이야기인지 가르는 말(fogmap/places.py about_space). 놓치면 우주 볼 곳이 하나도 나오지 않고, 잘못 걸리면 엉뚱한 곳이 나온다.

문장은 그 분야를 모르는 사람이 쓸 만한 말로 적었다. 규칙을 고칠 때 문장을 규칙에 맞춰 바꾸지 않는다.
"""
import pytest

from fogmap import places

SPACE = {
    "천체 분류와 탐지": (
        "은하 사진을 모양대로 나누기", "밤하늘 사진에서 새로 나타난 밝은 점 찾기", "망원경 사진에서 별과 은하를 저절로 가려내기",
        "성운 사진을 보고 어떤 종류인지 알려 주는 앱", "하늘 사진에서 초신성 후보 골라내기"),
    "시계열과 광도곡선": (
        "별의 밝기가 변하는 것을 보고 외계행성 찾기", "밝기가 깜빡이는 별을 종류별로 나누기", "케플러 망원경 자료로 행성이 지나간 때 찾기",
        "변광성의 주기를 그래프로 보여 주기", "별빛이 어두워지는 순간을 알려 주는 프로그램"),
    "행성 표면 사진": (
        "달 표면 사진에서 분화구 세기", "화성 사진에서 모래 언덕 찾기", "화성 탐사 로버가 찍은 사진을 땅 종류별로 나누기",
        "달 착륙하기 좋은 평평한 곳 고르기", "수성의 충돌구 크기를 재서 지도로 만들기"),
    "태양과 우주 날씨": (
        "태양 폭발 예보 대시보드", "태양 관측 사진을 날짜별로 모아 보기", "흑점 수를 세어 그래프로 보여 주기",
        "오로라가 보일 만한 날 알림", "태양 플레어가 통신에 줄 영향 미리 알리기"),
    "위성 상태와 고장": (
        "인공위성이 보내는 값에서 이상한 때 찾기", "큐브위성 배터리 고장 미리 알기", "위성 온도 센서가 이상하면 알려 주는 화면",
        "탐사선이 보낸 신호로 고장 난 부품 짐작하기", "우주정거장 산소와 전력 상태를 한눈에 보기"),
    "궤도와 충돌": (
        "인공위성끼리 부딪힐 위험 미리 알기", "우주 쓰레기가 지나가는 길 보여 주기", "우리 동네 위로 위성이 지나가는 시간 알림",
        "소행성이 지구에 가까이 오는 날 정리", "로켓을 쏘기 좋은 시간 계산하기"),
    "우주론 시뮬레이션": (
        "우주가 커지는 모습을 컴퓨터로 흉내 내기", "암흑물질이 뭉치는 과정을 그림으로 보기", "은하가 만들어지는 과정 시뮬레이션",
        "빅뱅 뒤 별이 생기는 과정을 빨리 계산하기", "블랙홀 둘이 합쳐지는 모습 계산해 보기"),
    "관측 자료 처리": (
        "망원경으로 찍은 사진의 잡음 없애기", "별 사진 여러 장을 겹쳐 선명하게 만들기", "전파망원경 자료에서 방해 전파 지우기",
        "천문대에서 받은 파일을 표로 바꾸기", "관측한 별의 위치를 목록과 맞춰 보기"),
}
OTHER = (
    "태양광 발전량 예측하기", "화성시 버스 도착 시간 알림", "위성도시 집값 견주기", "은하수 카페 예약 받기", "갤럭시 휴대전화 케이스 고르기",
    "로켓배송 물건 값이 내린 날 알림", "여행성수기 숙소 값 견주기", "인천문화재단 행사 일정 모으기", "천문학적 비용이 든 공사 정리",
    "사업이 궤도에 오를 때까지 할 일 관리", "이번 달 사진을 골라 앨범 만들기", "음식 배달 사진으로 양 재기", "별점 낮은 후기만 모아 보기",
    "남우주연상 받은 배우 정리", "수원 화성 나들이 길 안내", "자동차 충돌 시험 영상 정리", "태양초 고추 색으로 등급 나누기",
    "코로나 확진자 수 그래프", "우리 제품의 우위성을 정리한 표", "별 모양 쿠키 주문 받기")


@pytest.mark.parametrize("work", SPACE)
def test_plain_words_about_space_are_heard(work):
    assert len(SPACE[work]) == 5 and [s for s in SPACE[work] if not places.about_space(s)] == []


def test_words_that_only_look_like_space_are_not():
    assert len(OTHER) == 20 and [s for s in OTHER if places.about_space(s)] == []


# 일마다 목적 셋(위 SPACE 의 앞 셋)과, 데이터 자리(4)와 도구 자리(5)의 맨 앞 둘에 하나는 들어야 할 곳. 규칙을 만들기 전에 적었다.
# None 은 목록에 맞는 곳이 아직 없는 자리다(위성이 보내는 값, 우주론 시뮬레이션 자료, 행성 사진 도구)
_ASTRO = {"Astropy", "Astropy 제휴 패키지 목록"}
_IMAGES = _ASTRO | {"LSST Science Pipelines"}
FIRST_TWO = {
    "천체 분류와 탐지": (({"Galaxy Zoo 자료", "Legacy Surveys", "SDSS", "Multimodal Universe"}, _IMAGES), ({"IRSA", "Legacy Surveys", "SDSS"}, _IMAGES),
                  ({"SDSS", "Legacy Surveys", "MAST"}, _IMAGES)),
    "시계열과 광도곡선": (({"NASA Exoplanet Archive", "MAST"}, _ASTRO), ({"MAST", "IRSA"}, _ASTRO), ({"MAST", "NASA Exoplanet Archive"}, _ASTRO)),
    "행성 표면 사진": (({"NASA PDS"}, None), ({"HiRISE", "NASA PDS"}, None), ({"NASA PDS"}, None)),
    "태양과 우주 날씨": (({"SWPC 자료 서비스", "SDO 태양 자료"}, {"SunPy"}), ({"SDO 태양 자료", "JAXA DARTS"}, {"SunPy"}),
                  ({"SWPC 자료 서비스", "SDO 태양 자료"}, {"SunPy"})),
    "위성 상태와 고장": ((None, None),) * 3,
    "궤도와 충돌": (({"CelesTrak"}, {"Orekit", "Skyfield"}), ({"CelesTrak"}, {"Orekit", "Skyfield"}), ({"CelesTrak"}, {"Skyfield"})),
    "우주론 시뮬레이션": ((None, {"HEALPix", "Astropy"}), (None, {"HEALPix", "Astropy"}), (None, {"Astropy"})),
    "관측 자료 처리": (({"MAST", "SDSS", "Legacy Surveys"}, _IMAGES), ({"MAST", "SDSS", "Legacy Surveys"}, _IMAGES), (None, _ASTRO)),
}


def first_two(words, slot):
    return [p[1] for p in places.by_fit(words, places.SPACE) if p[0] == slot][:2]


@pytest.mark.parametrize("work", FIRST_TWO)
def test_a_fitting_place_is_in_the_first_two(work):
    names = {p[1] for p in places.SPACE}
    for words, wanted in zip(SPACE[work], FIRST_TWO[work]):
        for slot, good in zip((4, 5), wanted):
            assert good is None or good <= names and good & set(first_two(words, slot)), (words, slot, first_two(words, slot))


def test_solar_flare_forecast_starts_from_the_sun():
    for words in ("태양 폭발 예보 대시보드", "플레어 예보 화면", "solar flare forecast dashboard"):
        assert set(first_two(words, 4)) == {"SDO 태양 자료", "SWPC 자료 서비스"} and first_two(words, 5)[0] == "SunPy"
        assert first_two(words, 9)[0].startswith("예보 검증 안내")


def test_words_with_one_meaning_give_one_order():
    for one, other in (("태양 폭발", "플레어"), ("분화구 찾기", "충돌구 찾기")):
        assert set(first_two(one, 4)) == set(first_two(other, 4)) and first_two(one, 5) == first_two(other, 5)
    assert "NASA PDS" in first_two("충돌구 찾기", 4)
    assert first_two("태양계 크기", 5) == first_two("", 5)  # 태양계는 태양 이야기가 아니다


def test_ordering_loses_nothing_and_changes_nothing_without_a_match():
    assert sorted(places.by_fit("태양 폭발", places.SPACE)) == sorted(places.SPACE)
    listed = tuple(sorted(places.SPACE, key=lambda p: p[0]))
    assert places.by_fit("", places.SPACE) == places.by_fit("저녁 요리", places.SPACE) == listed
    assert [f[1] for f in places.find("태양 폭발 예보 대시보드") if f[0] == places.SLOT[4]][:2] == first_two("태양 폭발 예보 대시보드", 4)


def test_every_slot_has_three_places_to_start_from():
    """자리를 더하면 출발점도 셋은 둔다(places.py 의 약속). 없으면 새 자리만 빈손으로 시작한다."""
    count = {n: sum(p[0] == n for p in places.GENERAL) for n in places.SLOT}
    assert {n: c for n, c in count.items() if c < 3} == {} and len({p[2] for p in places.GENERAL}) == len(places.GENERAL)
