-- 0032_space_examples.sql — 저장된 예시 조사 아홉을 우주 프로젝트로 바꾼다 (결정 076). FOGMAP_SEED_DEMO=1 일 때만, 한 번만 들어간다.
-- 이미 0004 가 들어간 DB 에도 바뀐 글이 들어가게 하려고 0004 를 고치지 않고 뒤에서 바꾼다. 조사의 단계와 수는 그대로다(손으로 센 값은 0004 머리말).
-- 건드리는 줄: 번호가 예시 것(9억대)이고 글이 옛 예시 그대로인 줄만. 사람이 만든 조사(번호 1 부터)와 사람이 고친 예시는 그대로 둔다.
-- 이름과 링크는 실제로 있는 공개 도구와 자료다. 조사한 날짜, 읽은 양, 고른 결과는 화면을 보이려고 지어낸 것이라 예시라고 표시된다.
-- 막힌 곳 넷(archive.example.org 등)은 실제 사이트가 막는다고 적지 않으려고 예시용 주소를 그대로 둔다.

-- 조사 이름과 부탁한 글
UPDATE research_case SET idea_text = '달 새 충돌구 탐지 서비스'
WHERE case_id = 900000001 AND idea_text = '동네 텃밭의 물 주는 날을 알려 주는 화면';
UPDATE case_input SET value = '달 궤도 사진을 견줘 새로 생긴 충돌구를 찾기'
WHERE case_id = 900000001 AND field = 'want' AND value = '작물마다 물 주는 날을 한 화면에서 보기';
UPDATE case_input SET value = '달 궤도선 사진은 공개돼 있는데 어디가 새로 바뀌었는지 눈으로는 찾기 어려움'
WHERE case_id = 900000001 AND field = 'situation' AND value = '텃밭은 처음이고 주말에만 들름';
UPDATE case_input SET value = '새 충돌구 후보가 달 지도에 표시되고 전후 사진을 나란히 봄'
WHERE case_id = 900000001 AND field = 'outcome' AND value = '휴대폰에서 오늘 할 일만 바로 보임';
UPDATE case_input SET value = '대학 천문 동아리 넷, 연구실 컴퓨터 한 대'
WHERE case_id = 900000001 AND field = 'who_where' AND value = '이웃 다섯 명, 동네 텃밭 한 곳';
UPDATE case_input SET value = '달 앞면 일부만, 석 달 안'
WHERE case_id = 900000001 AND field = 'scope_when' AND value = '봄 작물만, 한 달 안';
UPDATE case_input SET value = '그래픽 카드가 있는 컴퓨터 한 대'
WHERE case_id = 900000001 AND field = 'have' AND value = '작물 이름을 적은 표 한 장';
UPDATE research_case SET idea_text = '외계 행성 후보 선별 도구'
WHERE case_id = 900000002 AND idea_text = '오래된 가족 사진을 해마다 묶어 보기';
UPDATE case_input SET value = '별의 밝기 자료가 너무 많아 하나씩 볼 수 없음'
WHERE case_id = 900000002 AND field = 'situation' AND value = '사진이 폴더 여럿에 흩어져 있음';
UPDATE case_input SET value = '밝기가 주기로 어두워지는 별만 골라내기'
WHERE case_id = 900000002 AND field = 'want' AND value = '찍은 해마다 저절로 묶기';
UPDATE case_input SET value = '다시 볼 만한 별이 까닭과 함께 차례로 나옴'
WHERE case_id = 900000002 AND field = 'outcome' AND value = '가족이 해를 누르면 그해 사진이 열림';
UPDATE research_case SET idea_text = '위성 고장 징후 조기 경보 서비스'
WHERE case_id = 900000003 AND idea_text = '동아리 회의록에서 할 일만 뽑아 모으기';
UPDATE case_input SET value = '위성이 보내는 온도와 전압 기록이 쌓이는데 사람이 다 보지 못함'
WHERE case_id = 900000003 AND field = 'situation' AND value = '회의록이 매주 쌓이는데 다시 읽지 않음';
UPDATE case_input SET value = '평소와 다른 움직임을 고장 전에 알아채기'
WHERE case_id = 900000003 AND field = 'want' AND value = '할 일과 맡은 사람만 뽑기';
UPDATE case_input SET value = '이상한 구간과 그렇게 본 까닭이 담당자에게 감'
WHERE case_id = 900000003 AND field = 'outcome' AND value = '매주 목록 하나로 모임';
UPDATE research_case SET idea_text = '태양 폭발 예보 대시보드'
WHERE case_id = 900000004 AND idea_text = '산책길 소음을 지도에 색으로 보이기';
UPDATE case_input SET value = '태양의 X선 세기를 보고 폭발이 커질 때를 한 화면에서 보기'
WHERE case_id = 900000004 AND field = 'want' AND value = '산책길 소음을 지도에 색으로 보이기';
UPDATE research_case SET idea_text = '우주 쓰레기 충돌 위험 알림 서비스'
WHERE case_id = 900000005 AND idea_text = '작은 도서관의 반납 알림 보내기';
UPDATE case_input SET value = '우리 위성 가까이 지나가는 물체를 미리 알리기'
WHERE case_id = 900000005 AND field = 'want' AND value = '반납일 하루 전에 알림 보내기';
UPDATE research_case SET idea_text = '화성 표면 지형 분류 서비스'
WHERE case_id = 900000006 AND idea_text = '옛 게시판 글을 모두 지우고 새로 옮기기';
UPDATE case_input SET value = '화성 사진을 지형별로 나누고, 나눈 원본 사진은 저장소에서 지우기'
WHERE case_id = 900000006 AND field = 'want' AND value = '옛 글을 지우고 새 게시판으로 옮기기';
UPDATE research_case SET idea_text = '별자리 사진 인식 서비스'
WHERE case_id = 900000007 AND idea_text = '별자리 이름을 사진에서 찾아 주기';
UPDATE case_input SET value = '밤하늘 사진을 올리면 별자리 이름과 선을 그려 주기'
WHERE case_id = 900000007 AND field = 'want' AND value = '밤하늘 사진에서 별자리 이름 찾기';
UPDATE research_case SET idea_text = '소행성 접근 알림 서비스'
WHERE case_id = 900000008 AND idea_text = '빵 굽는 온도와 시간을 기록해 견주기';
UPDATE case_input SET value = '지구 가까이 오는 소행성을 날마다 확인해 알리기'
WHERE case_id = 900000008 AND field = 'want' AND value = '굽는 온도와 시간을 적고 결과를 견주기';
UPDATE research_case SET idea_text = '관측 원본 자료 이전 도구'
WHERE case_id = 900000009 AND idea_text = '공용 저장소의 겹친 파일을 찾아 지우기';
UPDATE case_input SET value = '옛 저장소의 관측 원본을 새 저장소로 옮기고 옛것은 지우기'
WHERE case_id = 900000009 AND field = 'want' AND value = '겹친 파일을 찾아 한꺼번에 지우기';
UPDATE clarify_question SET suggested_answer = '천문 동아리 사람들', user_answer = '대학 천문 동아리 넷, 연구실 컴퓨터 한 대'
WHERE question_id = 900000001 AND suggested_answer = '텃밭을 함께 쓰는 이웃' AND user_answer = '이웃 다섯 명, 동네 텃밭 한 곳';
UPDATE clarify_question SET question = '아주 작은 충돌구까지 찾을까요?', suggested_answer = '아니요, 사진에서 뚜렷이 보이는 것부터'
WHERE question_id = 900000002 AND question = '비가 온 날은 물 주기를 미룰까요?' AND suggested_answer = '예, 하루 미룸';

-- 범위안
UPDATE scope_plan SET purpose_aliases = '충돌구 변화 찾기|전후 사진 견주기'
WHERE scope_id = 900000001 AND purpose_aliases = '물 주기 달력|관수 일정';
UPDATE scope_plan SET purpose_aliases = '행성이 별 앞을 지나는 순간 찾기'
WHERE scope_id = 900000002 AND purpose_aliases = '사진 묶기';
UPDATE scope_plan SET purpose_aliases = '이상 탐지|위성 상태 감시'
WHERE scope_id = 900000003 AND purpose_aliases = '할 일 뽑기|회의록 정리';
UPDATE scope_item SET site_name = '달 새 충돌구 연구 논문', link_url = 'https://www.nature.com/articles/nature19829', look_for = '새 충돌구라고 본 기준', plain_note = '전후 사진으로 새 충돌구를 센 연구'
WHERE scope_id = 900000001 AND revision_no = 1 AND item_no = 1 AND site_name = '텃밭 달력 모음' AND link_url = 'https://garden.example.org/calendar' AND look_for = '물 주는 날을 맞혔다고 볼 기준' AND plain_note = '무엇이 되면 끝인지 정하는 칸';
UPDATE scope_item SET site_name = 'LROC 달 사진 누리집', link_url = 'https://lroc.im-ldi.com/', look_for = '달 궤도선이 찍은 사진', reason = '견줄 사진이 있어야 함', plain_note = '달 궤도선의 사진을 모아 둔 곳'
WHERE scope_id = 900000001 AND revision_no = 1 AND item_no = 2 AND site_name = '작물 물 주기 표' AND link_url = 'https://data.example.org/watering' AND look_for = '작물마다 며칠에 한 번인지' AND reason = '계산의 바탕이 되는 자료' AND plain_note = '작물별 숫자가 든 표';
UPDATE scope_item SET site_name = 'scikit-image 사진 맞추기', link_url = 'https://scikit-image.org/docs/stable/api/skimage.registration.html', look_for = '두 사진의 어긋남을 맞추는 법', reason = '맞춰 놓아야 바뀐 곳만 보임', plain_note = '사진 두 장을 포개는 방법'
WHERE scope_id = 900000001 AND revision_no = 1 AND item_no = 3 AND site_name = '물 주기 셈법 글' AND link_url = 'https://notes.example.org/method' AND look_for = '비 온 날을 빼는 셈법' AND reason = '날씨에 따라 날이 바뀜' AND plain_note = '날짜를 셈하는 규칙';
UPDATE scope_item SET site_name = 'OpenLayers', link_url = 'https://openlayers.org/', look_for = '달 지도 위에 후보를 표시하는 법', plain_note = '지도를 그리는 화면 조각'
WHERE scope_id = 900000001 AND revision_no = 1 AND item_no = 4 AND site_name = '달력 부품 목록' AND link_url = 'https://parts.example.org/calendar' AND look_for = '휴대폰에서 보기 좋은 달력' AND plain_note = '가져다 쓰는 화면 조각';
UPDATE scope_item SET site_name = 'Segment Anything', link_url = 'https://github.com/facebookresearch/segment-anything', look_for = '사진에서 충돌구 모양을 오려 낼 수 있는지', plain_note = '사진 속 물체를 오려 내는 모델'
WHERE scope_id = 900000001 AND revision_no = 1 AND item_no = 5 AND site_name = '잎 사진 모델' AND link_url = 'https://models.example.org/leaf' AND look_for = '잎 사진으로 마른 정도 알아보기' AND plain_note = '사진을 보고 답하는 모델';
UPDATE scope_item SET site_name = 'GitHub Pages', link_url = 'https://docs.github.com/en/pages', look_for = '서버 없이 화면을 올리는 법'
WHERE scope_id = 900000001 AND revision_no = 1 AND item_no = 6 AND site_name = '무료로 올리는 곳' AND link_url = 'https://host.example.org/free' AND look_for = '서버 없이 올리는 법';
UPDATE scope_item SET site_name = '달 새 충돌구 연구 논문', link_url = 'https://www.nature.com/articles/nature19829', look_for = '새 충돌구라고 본 기준', plain_note = '전후 사진으로 새 충돌구를 센 연구'
WHERE scope_id = 900000001 AND revision_no = 2 AND item_no = 1 AND site_name = '텃밭 달력 모음' AND link_url = 'https://garden.example.org/calendar' AND look_for = '물 주는 날을 맞혔다고 볼 기준' AND plain_note = '무엇이 되면 끝인지 정하는 칸';
UPDATE scope_item SET site_name = 'LROC 사진 찾기', link_url = 'https://data.lroc.im-ldi.com/lroc/search', look_for = '같은 자리를 다른 날 찍은 사진', reason = '전과 후가 있어야 견줌', plain_note = '자리와 날짜로 사진을 찾는 곳'
WHERE scope_id = 900000001 AND revision_no = 2 AND item_no = 2 AND site_name = '동네 날씨 기록' AND link_url = 'https://weather.example.org/daily' AND look_for = '지난 비 기록과 작물마다의 물 주기' AND reason = '비 온 날을 알아야 미룰 수 있음' AND plain_note = '날짜별 비의 양이 든 표';
UPDATE scope_item SET site_name = 'scikit-image 사진 맞추기', link_url = 'https://scikit-image.org/docs/stable/api/skimage.registration.html', look_for = '두 사진의 어긋남을 맞추는 법', reason = '맞춰 놓아야 바뀐 곳만 보임', plain_note = '사진 두 장을 포개는 방법'
WHERE scope_id = 900000001 AND revision_no = 2 AND item_no = 3 AND site_name = '물 주기 셈법 글' AND link_url = 'https://notes.example.org/method' AND look_for = '비 온 날을 빼는 셈법' AND reason = '날씨에 따라 날이 바뀜' AND plain_note = '날짜를 셈하는 규칙';
UPDATE scope_item SET site_name = 'OpenLayers', link_url = 'https://openlayers.org/', look_for = '달 지도 위에 후보를 표시하는 법', plain_note = '지도를 그리는 화면 조각'
WHERE scope_id = 900000001 AND revision_no = 2 AND item_no = 4 AND site_name = '달력 부품 목록' AND link_url = 'https://parts.example.org/calendar' AND look_for = '휴대폰에서 보기 좋은 달력' AND plain_note = '가져다 쓰는 화면 조각';
UPDATE scope_item SET site_name = 'Segment Anything', link_url = 'https://github.com/facebookresearch/segment-anything', look_for = '사진에서 충돌구 모양을 오려 낼 수 있는지', reason = '이번에는 사진을 겹쳐 견주는 방법만 씀', plain_note = '사진 속 물체를 오려 내는 모델'
WHERE scope_id = 900000001 AND revision_no = 2 AND item_no = 5 AND site_name = '잎 사진 모델' AND link_url = 'https://models.example.org/leaf' AND look_for = '잎 사진으로 마른 정도 알아보기' AND reason = '이번에는 사진을 쓰지 않음' AND plain_note = '사진을 보고 답하는 모델';
UPDATE scope_item SET site_name = 'GitHub Pages', link_url = 'https://docs.github.com/en/pages', look_for = '서버 없이 화면을 올리는 법'
WHERE scope_id = 900000001 AND revision_no = 2 AND item_no = 6 AND site_name = '무료로 올리는 곳' AND link_url = 'https://host.example.org/free' AND look_for = '서버 없이 올리는 법';
UPDATE scope_item SET site_name = 'NELIOTA 달 충돌 섬광 관측', look_for = '새 충돌구를 다른 길로 확인할 수 있는지', plain_note = '먼저 해 본 사람의 예'
WHERE scope_id = 900000001 AND revision_no = 2 AND item_no = 7 AND site_name = '이웃 마을 텃밭 알림' AND look_for = '비슷한 알림이 실제로 쓰이는지' AND plain_note = '먼저 만든 사람의 예';
UPDATE scope_item SET site_name = 'NASA Exoplanet Archive', link_url = 'https://exoplanetarchive.ipac.caltech.edu/', look_for = '확인된 행성과 후보 목록', reason = '맞게 골랐는지 견줄 자료', plain_note = '외계 행성 목록을 모아 둔 곳'
WHERE scope_id = 900000002 AND revision_no = 1 AND item_no = 1 AND site_name = '사진 정보 읽는 법' AND link_url = 'https://photo.example.org/meta' AND look_for = '찍은 날짜가 어디 적히는지' AND reason = '해마다 묶는 바탕' AND plain_note = '사진 파일에 든 날짜';
UPDATE scope_item SET site_name = 'Lightkurve', link_url = 'https://github.com/lightkurve/lightkurve', look_for = '별의 밝기 자료를 받아 그리는 법', reason = '자료 읽는 일을 처음부터 만들지 않으려고', plain_note = '밝기 변화를 다루는 파이썬 도구'
WHERE scope_id = 900000002 AND revision_no = 1 AND item_no = 2 AND site_name = '사진첩 부품' AND link_url = 'https://parts.example.org/album' AND look_for = '해를 누르면 열리는 화면' AND reason = '화면을 처음부터 만들지 않으려고' AND plain_note = '가져다 쓰는 화면 조각';
UPDATE scope_item SET site_name = 'ESA Anomaly Dataset', link_url = 'https://zenodo.org/records/12528696', look_for = '이상한 구간이 표시된 위성 기록', reason = '맞게 알아챘는지 견줄 자료', plain_note = '정답이 붙은 위성 기록'
WHERE scope_id = 900000003 AND revision_no = 1 AND item_no = 1 AND site_name = '회의록 예시 모음' AND link_url = 'https://data.example.org/minutes' AND look_for = '할 일이 표시된 회의록' AND reason = '맞게 뽑았는지 견줄 자료' AND plain_note = '정답이 붙은 예시 글';
UPDATE scope_item SET site_name = 'Telemanom', link_url = 'https://github.com/khundman/telemanom', look_for = '예측과 실제의 차이로 이상을 찾는 법', plain_note = '우주선 기록에서 이상을 찾은 방법'
WHERE scope_id = 900000003 AND revision_no = 1 AND item_no = 2 AND site_name = '할 일 뽑기 글 모음' AND link_url = 'https://papers.example.org/tasks' AND look_for = '규칙과 모델 가운데 무엇이 나은지' AND plain_note = '글에서 할 일을 찾는 방법';
UPDATE scope_item SET site_name = 'Orion', link_url = 'https://github.com/sintel-dev/Orion', look_for = '정답 없이 이상을 찾는 도구', reason = '방법을 처음부터 만들지 않으려고', plain_note = '시간 기록에서 이상을 찾는 도구'
WHERE scope_id = 900000003 AND revision_no = 1 AND item_no = 3 AND site_name = '문장 나누기 부품' AND link_url = 'https://parts.example.org/split' AND look_for = '우리말 문장을 잘 나누는지' AND reason = '뽑기 전에 문장을 나눠야 함' AND plain_note = '글을 문장으로 자르는 부품';
UPDATE scope_item SET site_name = '다른 위성 운영팀의 경험', look_for = '경보를 얼마나 자주 울리는지'
WHERE scope_id = 900000003 AND revision_no = 1 AND item_no = 4 AND site_name = '회의 도우미 후기' AND look_for = '다른 모임이 쓰는 방법';
UPDATE scope_item SET site_name = 'NOAA GOES X선 세기', link_url = 'https://www.swpc.noaa.gov/products/goes-x-ray-flux', look_for = '태양 X선 세기', reason = '화면에 그릴 값', plain_note = '태양 폭발을 살피는 데 쓰는 값'
WHERE scope_id = 900000004 AND revision_no = 1 AND item_no = 1 AND site_name = '소음 측정 기록' AND link_url = 'https://data.example.org/noise' AND look_for = '길마다 잰 값' AND reason = '지도에 칠할 값' AND plain_note = '장소별 소리 크기';
UPDATE scope_item SET site_name = 'SunPy', link_url = 'https://github.com/sunpy/sunpy', look_for = 'GOES X선 기록을 읽고 그리는 법', plain_note = '태양 자료를 다루는 파이썬 도구'
WHERE scope_id = 900000004 AND revision_no = 1 AND item_no = 2 AND site_name = '지도 색칠 부품' AND link_url = 'https://parts.example.org/heat' AND look_for = '값에 따라 색이 바뀌는 지도' AND plain_note = '지도를 그리는 부품';
UPDATE scope_item SET site_name = 'Skyfield 위성 계산', link_url = 'https://rhodesmill.org/skyfield/earth-satellites.html', look_for = '궤도 자료로 위치를 셈하는 법', reason = '가까워지는 때를 셈해야 함', plain_note = '위성이 어디 있는지 셈하는 도구'
WHERE scope_id = 900000005 AND revision_no = 1 AND item_no = 1 AND site_name = '알림 부품 목록' AND link_url = 'https://parts.example.org/notify' AND look_for = '정한 시각에 보내는 부품' AND reason = '알림의 핵심' AND plain_note = '때맞춰 알려 주는 부품';
UPDATE scope_item SET site_name = 'SQLite 쓰기 알맞은 곳', link_url = 'https://www.sqlite.org/whentouse.html', look_for = '셈한 결과를 적어 둘 곳', reason = '지난 결과와 견줘야 함'
WHERE scope_id = 900000005 AND revision_no = 1 AND item_no = 2 AND site_name = '작은 저장소 고르기' AND link_url = 'https://host.example.org/db' AND look_for = '반납일을 적어 둘 곳' AND reason = '날짜를 기억해야 함';
UPDATE scope_item SET site_name = 'Astrometry.net', link_url = 'https://github.com/dstndstn/astrometry.net', look_for = '사진이 하늘의 어디인지 알아내는 법', plain_note = '별 사진의 자리를 찾아 주는 도구', slot_id = 2
WHERE scope_id = 900000007 AND revision_no = 1 AND item_no = 1 AND site_name = '별 사진 모델' AND link_url = 'https://models.example.org/stars' AND look_for = '별자리를 알아보는 모델' AND plain_note = '사진을 보고 답하는 모델';
UPDATE scope_item SET site_name = 'astroquery 소행성 자료', link_url = 'https://astroquery.readthedocs.io/en/latest/jplsbdb/jplsbdb.html', look_for = '소행성 자료를 받는 법', reason = '날마다 새 자료를 받아야 함', plain_note = '천문 자료를 받는 파이썬 도구'
WHERE scope_id = 900000008 AND revision_no = 1 AND item_no = 1 AND site_name = '기록장 부품' AND link_url = 'https://parts.example.org/log' AND look_for = '숫자를 적고 견주는 화면' AND reason = '화면의 핵심' AND plain_note = '적어 두는 부품';
UPDATE scope_item SET site_name = 'FITS 검사합 약속', link_url = 'https://fits.gsfc.nasa.gov/registry/checksum.html', look_for = '옮긴 파일이 그대로인지 확인하는 법'
WHERE scope_id = 900000009 AND revision_no = 1 AND item_no = 1 AND site_name = '파일 지우기 주의 글' AND link_url = 'https://notes.example.org/delete' AND look_for = '되살릴 수 있는지';
UPDATE scope_item SET site_name = 'Astrometry.net', link_url = 'https://github.com/dstndstn/astrometry.net', look_for = '사진이 하늘의 어디인지 알아내는 법', plain_note = '별 사진의 자리를 찾아 주는 도구', slot_id = 2
WHERE scope_id = 900000017 AND revision_no = 1 AND item_no = 1 AND site_name = '별 사진 모델' AND link_url = 'https://models.example.org/stars' AND look_for = '별자리를 알아보는 모델' AND plain_note = '사진을 보고 답하는 모델';
UPDATE scope_item SET site_name = 'Stellarium 별자리 자료', link_url = 'https://github.com/Stellarium/stellarium-skycultures', look_for = '별자리의 선과 이름', reason = '선을 그리고 이름을 붙일 자료가 모자람', plain_note = '별자리 선과 이름을 적어 둔 자료'
WHERE scope_id = 900000017 AND revision_no = 1 AND item_no = 2 AND site_name = '별자리 그림 모음' AND link_url = 'https://data.example.org/sky' AND look_for = '이름이 붙은 밤하늘 사진' AND reason = '맞는지 견줄 사진이 모자람' AND plain_note = '정답이 붙은 사진';
UPDATE scope_item SET site_name = 'astroquery 소행성 자료', link_url = 'https://astroquery.readthedocs.io/en/latest/jplsbdb/jplsbdb.html', look_for = '소행성 자료를 받는 법', reason = '날마다 새 자료를 받아야 함', plain_note = '천문 자료를 받는 파이썬 도구'
WHERE scope_id = 900000018 AND revision_no = 1 AND item_no = 1 AND site_name = '기록장 부품' AND link_url = 'https://parts.example.org/log' AND look_for = '숫자를 적고 견주는 화면' AND reason = '화면의 핵심' AND plain_note = '적어 두는 부품';
UPDATE scope_item SET site_name = '토리노 척도', link_url = 'https://cneos.jpl.nasa.gov/sentry/torino_scale.html', look_for = '위험을 나누는 기준', reason = '언제 알릴지 정해야 함', plain_note = '소행성 위험을 0에서 10으로 나눈 기준'
WHERE scope_id = 900000018 AND revision_no = 1 AND item_no = 2 AND site_name = '맛 견주는 기준' AND link_url = 'https://notes.example.org/taste' AND look_for = '잘 구워졌다고 볼 기준' AND reason = '무엇이 나은지 정해야 견줌' AND plain_note = '점수를 매기는 기준';
UPDATE scope_slot SET reason = '다 됐는지 잴 기준이 먼저 있어야 함'
WHERE scope_id = 900000001 AND slot_id = 9 AND reason = '다 됐는지 잴 기준';
UPDATE scope_slot SET reason = '전과 후가 있어야 견줌'
WHERE scope_id = 900000001 AND slot_id = 4 AND reason = '비 온 날을 알아야 미룰 수 있음';
UPDATE scope_slot SET reason = '맞춰 놓아야 바뀐 곳만 보임'
WHERE scope_id = 900000001 AND slot_id = 2 AND reason = '날씨에 따라 날이 바뀜';
UPDATE scope_slot SET reason = '이번에는 사진을 겹쳐 견주는 방법만 씀'
WHERE scope_id = 900000001 AND slot_id = 6 AND reason = '이번에는 사진을 쓰지 않음';
UPDATE scope_slot SET reason = '이름만 들었고 주소는 아직 모름'
WHERE scope_id = 900000001 AND slot_id = 10 AND reason = '비슷한 알림이 실제로 쓰이는지';
UPDATE scope_slot SET reason = '맞게 골랐는지 견줄 자료'
WHERE scope_id = 900000002 AND slot_id = 4 AND reason = '해마다 묶는 바탕';
UPDATE scope_slot SET reason = '자료 읽는 일을 처음부터 만들지 않으려고'
WHERE scope_id = 900000002 AND slot_id = 5 AND reason = '화면을 처음부터 만들지 않으려고';
UPDATE scope_slot SET reason = '맞게 알아챘는지 견줄 자료'
WHERE scope_id = 900000003 AND slot_id = 4 AND reason = '맞게 뽑았는지 견줄 자료';
UPDATE scope_slot SET reason = '방법을 처음부터 만들지 않으려고'
WHERE scope_id = 900000003 AND slot_id = 5 AND reason = '뽑기 전에 문장을 나눠야 함';
UPDATE scope_slot SET reason = '이름만 들었고 주소는 아직 모름'
WHERE scope_id = 900000003 AND slot_id = 10 AND reason = '다른 모임이 쓰는 방법';
UPDATE scope_slot SET reason = '화면에 그릴 값'
WHERE scope_id = 900000004 AND slot_id = 4 AND reason = '지도에 칠할 값';
UPDATE scope_slot SET reason = '가까워지는 때를 셈해야 함'
WHERE scope_id = 900000005 AND slot_id = 5 AND reason = '알림의 핵심';
UPDATE scope_slot SET reason = '지난 결과와 견줘야 함'
WHERE scope_id = 900000005 AND slot_id = 8 AND reason = '날짜를 기억해야 함';
UPDATE scope_slot SET slot_id = 2
WHERE scope_id = 900000007 AND slot_id = 6;
UPDATE scope_slot SET reason = '날마다 새 자료를 받아야 함'
WHERE scope_id = 900000008 AND slot_id = 5 AND reason = '화면의 핵심';
UPDATE scope_slot SET slot_id = 2
WHERE scope_id = 900000017 AND slot_id = 6;
UPDATE scope_slot SET reason = '선을 그리고 이름을 붙일 자료가 모자람'
WHERE scope_id = 900000017 AND slot_id = 4 AND reason = '맞는지 견줄 사진이 모자람';
UPDATE scope_slot SET reason = '날마다 새 자료를 받아야 함'
WHERE scope_id = 900000018 AND slot_id = 5 AND reason = '화면의 핵심';
UPDATE scope_slot SET reason = '언제 알릴지 정해야 함'
WHERE scope_id = 900000018 AND slot_id = 9 AND reason = '무엇이 나은지 정해야 견줌';

-- 후보와 사건. 이름과 링크는 실제로 있는 공개 도구와 자료(2026-12-22 에 하나씩 열어 봄)
UPDATE candidate SET cand_name = 'NASA Exoplanet Archive', item_key = 'nasa exoplanet archive'
WHERE candidate_id = 900000021 AND cand_name = '사진 날짜 읽개' AND item_key = 'demo-photo-date';
UPDATE research_event SET site = 'exoplanetarchive.ipac.caltech.edu', title_line = 'NASA Exoplanet Archive'
WHERE event_id = 900000211 AND site = 'search.example.net' AND title_line = '사진 날짜 읽개 소개';
UPDATE research_event SET site = 'exoplanetarchive.ipac.caltech.edu', page_url = 'https://exoplanetarchive.ipac.caltech.edu/', title_line = 'NASA Exoplanet Archive'
WHERE event_id = 900000212 AND site = 'photo.example.org' AND page_url = 'https://photo.example.org/demo/21' AND title_line = '사진 날짜 읽개 소개';
UPDATE candidate SET cand_name = 'Lightkurve', item_key = 'lightkurve'
WHERE candidate_id = 900000022 AND cand_name = '해마다 사진첩' AND item_key = 'demo-year-album';
UPDATE research_event SET site = 'github.com'
WHERE event_id = 900000221 AND site = 'search.example.net';
UPDATE candidate SET cand_name = 'ESA Anomaly Dataset', item_key = 'esa anomaly dataset'
WHERE candidate_id = 900000031 AND cand_name = '회의록 예시 백 편' AND item_key = 'demo-minutes-100';
UPDATE research_event SET site = 'zenodo.org', title_line = 'ESA Anomaly Dataset'
WHERE event_id = 900000311 AND site = 'search.example.net' AND title_line = '회의록 예시 백 편 안내';
UPDATE research_event SET site = 'zenodo.org', page_url = 'https://zenodo.org/records/12528696', title_line = 'ESA Anomaly Dataset'
WHERE event_id = 900000312 AND site = 'data.example.org' AND page_url = 'https://data.example.org/demo/31' AND title_line = '회의록 예시 백 편 안내';
UPDATE research_event SET reason = '실제 위성 세 임무의 기록에 이상한 구간이 표시돼 있어 바로 견줄 수 있음'
WHERE event_id = 900000313 AND reason = '할 일이 표시돼 있어 바로 견줄 수 있음';
UPDATE candidate SET cand_name = 'Telemanom', item_key = 'telemanom'
WHERE candidate_id = 900000032 AND cand_name = '할 일 문장 고르기' AND item_key = 'demo-task-pick';
UPDATE research_event SET site = 'github.com', title_line = 'khundman/telemanom - A framework for using LSTMs to detect anomalies in multivariate time series data'
WHERE event_id = 900000321 AND site = 'search.example.net' AND title_line = '할 일 문장 고르기 소개';
UPDATE research_event SET site = 'github.com', page_url = 'https://github.com/khundman/telemanom', title_line = 'khundman/telemanom - A framework for using LSTMs to detect anomalies in multivariate time series data'
WHERE event_id = 900000322 AND site = 'papers.example.org' AND page_url = 'https://papers.example.org/demo/32' AND title_line = '할 일 문장 고르기 소개';
UPDATE research_event SET reason = '우주선 기록으로 실험한 방법이라 목적과 가장 가까움'
WHERE event_id = 900000323 AND reason = '우리말 회의록에서 가장 잘 뽑음';
UPDATE candidate SET cand_name = 'Orion', item_key = 'orion'
WHERE candidate_id = 900000033 AND cand_name = '문장 가위' AND item_key = 'demo-sentence-cut';
UPDATE research_event SET site = 'github.com', title_line = 'sintel-dev/Orion - Unsupervised time series anomaly detection library'
WHERE event_id = 900000331 AND site = 'search.example.net' AND title_line = '문장 가위 쓰는 법';
UPDATE research_event SET site = 'github.com', page_url = 'https://github.com/sintel-dev/Orion', title_line = 'sintel-dev/Orion - Unsupervised time series anomaly detection library'
WHERE event_id = 900000332 AND site = 'parts.example.org' AND page_url = 'https://parts.example.org/demo/33' AND title_line = '문장 가위 쓰는 법';
UPDATE research_event SET reason = '정답이 없는 기록에서도 이상을 찾는 도구'
WHERE event_id = 900000333 AND reason = '설치가 쉽고 우리말 문장을 잘 나눔';
UPDATE candidate SET cand_name = 'Numenta Anomaly Benchmark', item_key = 'nab'
WHERE candidate_id = 900000034 AND cand_name = '방송 대본 묶음' AND item_key = 'demo-script-pack';
UPDATE research_event SET site = 'github.com', title_line = 'numenta/NAB - The Numenta Anomaly Benchmark'
WHERE event_id = 900000341 AND site = 'search.example.net' AND title_line = '방송 대본 묶음 안내';
UPDATE research_event SET site = 'github.com', page_url = 'https://github.com/numenta/NAB', title_line = 'numenta/NAB - The Numenta Anomaly Benchmark'
WHERE event_id = 900000342 AND site = 'data.example.org' AND page_url = 'https://data.example.org/demo/34' AND title_line = '방송 대본 묶음 안내';
UPDATE research_event SET reason = '이상이 표시된 자료지만 위성 기록이 아님'
WHERE event_id = 900000343 AND reason = '회의록이 아니라 방송 대본이라 말투가 다름';
UPDATE candidate SET cand_name = 'Isolation Forest', item_key = 'isolation forest'
WHERE candidate_id = 900000035 AND cand_name = '낱말 규칙 뽑개' AND item_key = 'demo-word-rule';
UPDATE research_event SET site = 'scikit-learn.org', title_line = 'IsolationForest - scikit-learn documentation'
WHERE event_id = 900000351 AND site = 'search.example.net' AND title_line = '낱말 규칙 뽑개 소개';
UPDATE research_event SET site = 'scikit-learn.org', page_url = 'https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.IsolationForest.html', title_line = 'IsolationForest - scikit-learn documentation'
WHERE event_id = 900000352 AND site = 'papers.example.org' AND page_url = 'https://papers.example.org/demo/35' AND title_line = '낱말 규칙 뽑개 소개';
UPDATE research_event SET reason = '판정이 갈림 - 시간의 앞뒤를 따로 다뤄 줘야 함'
WHERE event_id = 900000353 AND reason = '판정이 갈림 - 규칙을 모임마다 다시 써야 함';
UPDATE candidate SET cand_name = 'tsfresh', item_key = 'tsfresh'
WHERE candidate_id = 900000036 AND cand_name = '긴 글 줄이개' AND item_key = 'demo-shortener';
UPDATE research_event SET site = 'github.com', title_line = 'blue-yonder/tsfresh - Automatic extraction of relevant features from time series'
WHERE event_id = 900000361 AND site = 'search.example.net' AND title_line = '긴 글 줄이개 소개';
UPDATE research_event SET site = 'github.com', page_url = 'https://github.com/blue-yonder/tsfresh', title_line = 'blue-yonder/tsfresh - Automatic extraction of relevant features from time series'
WHERE event_id = 900000362 AND site = 'parts.example.org' AND page_url = 'https://parts.example.org/demo/36' AND title_line = '긴 글 줄이개 소개';
UPDATE research_event SET reason = '기록에서 특징을 뽑는 도구라 이상을 알려 주지는 않음'
WHERE event_id = 900000363 AND reason = '할 일이 아니라 줄거리를 만듦';
UPDATE candidate SET cand_name = 'Prophet', item_key = 'prophet'
WHERE candidate_id = 900000037 AND cand_name = '메모 속 달력 부품' AND item_key = 'demo-memo-calendar';
UPDATE candidate SET cand_name = 'NOAA GOES X선 세기', item_key = 'noaa goes x선 세기'
WHERE candidate_id = 900000041 AND cand_name = '산책길 소리 기록' AND item_key = 'demo-walk-noise';
UPDATE research_event SET site = 'swpc.noaa.gov', title_line = 'GOES X-ray Flux | NOAA / NWS Space Weather Prediction Center'
WHERE event_id = 900000411 AND site = 'search.example.net' AND title_line = '산책길 소리 기록 안내';
UPDATE research_event SET site = 'www.swpc.noaa.gov', page_url = 'https://www.swpc.noaa.gov/products/goes-x-ray-flux', title_line = 'GOES X-ray Flux | NOAA / NWS Space Weather Prediction Center'
WHERE event_id = 900000412 AND site = 'data.example.org' AND page_url = 'https://data.example.org/demo/41' AND title_line = '산책길 소리 기록 안내';
UPDATE research_event SET reason = '태양 활동과 폭발을 살피는 데 쓰는 값이 있음'
WHERE event_id = 900000413 AND reason = '길마다 잰 값이 있음';
UPDATE candidate SET cand_name = 'SunPy', item_key = 'sunpy'
WHERE candidate_id = 900000042 AND cand_name = '색칠 지도' AND item_key = 'demo-color-map';
UPDATE research_event SET site = 'github.com', title_line = 'sunpy/sunpy - SunPy - Python for Solar Physics'
WHERE event_id = 900000421 AND site = 'search.example.net' AND title_line = '색칠 지도 쓰는 법';
UPDATE research_event SET site = 'github.com', page_url = 'https://github.com/sunpy/sunpy', title_line = 'sunpy/sunpy - SunPy - Python for Solar Physics'
WHERE event_id = 900000422 AND site = 'parts.example.org' AND page_url = 'https://parts.example.org/demo/42' AND title_line = '색칠 지도 쓰는 법';
UPDATE research_event SET reason = 'GOES X선 기록을 읽고 그리는 예가 있음'
WHERE event_id = 900000423 AND reason = '값에 따라 색을 바꾸기 쉬움';
UPDATE candidate SET cand_name = 'Skyfield', item_key = 'python skyfield'
WHERE candidate_id = 900000051 AND cand_name = '정한 시각 부르미' AND item_key = 'demo-timer';
UPDATE research_event SET site = 'github.com', title_line = 'skyfielders/python-skyfield - Elegant astronomy for Python'
WHERE event_id = 900000511 AND site = 'search.example.net' AND title_line = '정한 시각 부르미 소개';
UPDATE research_event SET site = 'github.com', page_url = 'https://github.com/skyfielders/python-skyfield', title_line = 'skyfielders/python-skyfield - Elegant astronomy for Python'
WHERE event_id = 900000512 AND site = 'parts.example.org' AND page_url = 'https://parts.example.org/demo/51' AND title_line = '정한 시각 부르미 소개';
UPDATE research_event SET reason = '궤도 자료로 위성이 어디 있는지 셈함'
WHERE event_id = 900000513 AND reason = '정한 시각에 맞춰 도는 가장 작은 부품';
UPDATE candidate SET cand_name = 'SQLite', item_key = 'sqlite'
WHERE candidate_id = 900000052 AND cand_name = '작은 표 저장소' AND item_key = 'demo-small-table';
UPDATE research_event SET site = 'sqlite.org', title_line = 'Appropriate Uses For SQLite'
WHERE event_id = 900000521 AND site = 'search.example.net' AND title_line = '작은 표 저장소 소개';
UPDATE research_event SET site = 'www.sqlite.org', page_url = 'https://www.sqlite.org/whentouse.html', title_line = 'Appropriate Uses For SQLite'
WHERE event_id = 900000522 AND site = 'host.example.org' AND page_url = 'https://host.example.org/demo/52' AND title_line = '작은 표 저장소 소개';
UPDATE candidate SET cand_name = 'satellite.js', item_key = 'satellite js'
WHERE candidate_id = 900000053 AND cand_name = '반납일 화면' AND item_key = 'demo-return-page';
UPDATE research_event SET site = 'github.com', title_line = 'shashwatak/satellite-js - Modular set of functions for SGP4 and SDP4 propagation of TLE and OMM'
WHERE event_id = 900000531 AND site = 'search.example.net' AND title_line = '반납일 화면 예시';
UPDATE research_event SET site = 'github.com', page_url = 'https://github.com/shashwatak/satellite-js', title_line = 'shashwatak/satellite-js - Modular set of functions for SGP4 and SDP4 propagation of TLE and OMM'
WHERE event_id = 900000532 AND site = 'parts.example.org' AND page_url = 'https://parts.example.org/demo/53' AND title_line = '반납일 화면 예시';
UPDATE research_event SET reason = '브라우저 안에서 위성 위치를 셈해 화면에 보임'
WHERE event_id = 900000533 AND reason = '도서관에서 쓰는 화면과 비슷함';
UPDATE candidate SET cand_name = 'Apprise', item_key = 'apprise'
WHERE candidate_id = 900000054 AND cand_name = '알림 보내기' AND item_key = 'demo-notifier';
UPDATE research_event SET site = 'github.com', title_line = 'caronc/apprise - Apprise - Push Notifications that work with just about every platform!'
WHERE event_id = 900000541 AND site = 'search.example.net' AND title_line = '알림 보내기 소개';
UPDATE research_event SET site = 'github.com', page_url = 'https://github.com/caronc/apprise', title_line = 'caronc/apprise - Apprise - Push Notifications that work with just about every platform!'
WHERE event_id = 900000542 AND site = 'parts.example.org' AND page_url = 'https://parts.example.org/demo/54' AND title_line = '알림 보내기 소개';
UPDATE research_event SET reason = '여러 알림 서비스로 한 번에 보냄'
WHERE event_id = 900000543 AND reason = '여러 곳으로 알림을 보냄';
UPDATE candidate SET cand_name = 'Astrometry.net', item_key = 'astrometry net', slot_id = 2
WHERE candidate_id = 900000071 AND cand_name = '별자리 눈' AND item_key = 'demo-star-eye';
UPDATE research_event SET site = 'github.com', title_line = 'dstndstn/astrometry.net - Astrometry.net -- automatic recognition of astronomical images'
WHERE event_id = 900000711 AND site = 'search.example.net' AND title_line = '별자리 눈 소개';
UPDATE research_event SET site = 'github.com', page_url = 'https://github.com/dstndstn/astrometry.net', title_line = 'dstndstn/astrometry.net - Astrometry.net -- automatic recognition of astronomical images'
WHERE event_id = 900000712 AND site = 'models.example.org' AND page_url = 'https://models.example.org/demo/71' AND title_line = '별자리 눈 소개';
UPDATE research_event SET reason = '사진이 하늘의 어디인지와 그 안의 알려진 천체를 돌려줌'
WHERE event_id = 900000713 AND reason = '별자리 이름을 바로 알려 줌';
UPDATE candidate SET cand_name = 'tetra3', item_key = 'tetra3', slot_id = 2
WHERE candidate_id = 900000072 AND cand_name = '밤하늘 견주기' AND item_key = 'demo-sky-match';
UPDATE research_event SET site = 'github.com', title_line = 'esa/tetra3 - A fast lost-in-space plate solver for star trackers.'
WHERE event_id = 900000721 AND site = 'search.example.net' AND title_line = '밤하늘 견주기 소개';
UPDATE research_event SET site = 'github.com', page_url = 'https://github.com/esa/tetra3', title_line = 'esa/tetra3 - A fast lost-in-space plate solver for star trackers.'
WHERE event_id = 900000722 AND site = 'models.example.org' AND page_url = 'https://models.example.org/demo/72' AND title_line = '밤하늘 견주기 소개';
UPDATE research_event SET reason = '별을 알아보고 방향은 주지만 별자리 이름과 선은 따로 붙여야 함'
WHERE event_id = 900000723 AND reason = '사진이 흐리면 답하지 못함';
UPDATE candidate SET cand_name = 'astroquery', item_key = 'astroquery'
WHERE candidate_id = 900000081 AND cand_name = '굽기 기록장' AND item_key = 'demo-bake-log';
UPDATE research_event SET site = 'github.com', title_line = 'astropy/astroquery - Functions and classes to access online data resources'
WHERE event_id = 900000811 AND site = 'search.example.net' AND title_line = '굽기 기록장 소개';
UPDATE research_event SET site = 'github.com', page_url = 'https://github.com/astropy/astroquery', title_line = 'astropy/astroquery - Functions and classes to access online data resources'
WHERE event_id = 900000812 AND site = 'parts.example.org' AND page_url = 'https://parts.example.org/demo/81' AND title_line = '굽기 기록장 소개';
UPDATE research_event SET reason = 'JPL의 소행성 자료를 파이썬에서 받음'
WHERE event_id = 900000813 AND reason = '온도와 시간을 함께 적음';
UPDATE candidate SET cand_name = 'APScheduler', item_key = 'apscheduler'
WHERE candidate_id = 900000082 AND cand_name = '두 줄 그래프' AND item_key = 'demo-two-line';
UPDATE research_event SET site = 'github.com', title_line = 'agronholm/apscheduler - Task scheduling library for Python'
WHERE event_id = 900000821 AND site = 'search.example.net' AND title_line = '두 줄 그래프 쓰는 법';
UPDATE research_event SET site = 'github.com', page_url = 'https://github.com/agronholm/apscheduler', title_line = 'agronholm/apscheduler - Task scheduling library for Python'
WHERE event_id = 900000822 AND site = 'parts.example.org' AND page_url = 'https://parts.example.org/demo/82' AND title_line = '두 줄 그래프 쓰는 법';
UPDATE research_event SET reason = '정한 때마다 확인하는 일을 돌림'
WHERE event_id = 900000823 AND reason = '두 번 구운 것을 겹쳐 보임';
UPDATE research_event SET query_text = 'exoplanet transit light curve', site = 'github.com'
WHERE event_id = 900000001 AND query_text = '사진 찍은 날짜 읽는 법' AND site = 'search.example.net';
UPDATE research_event SET query_text = 'spacecraft telemetry anomaly detection', site = 'github.com'
WHERE event_id = 900000003 AND query_text = '회의록 할 일 뽑기' AND site = 'search.example.net';
UPDATE research_event SET query_text = 'GOES X-ray flux solar flare', site = 'github.com'
WHERE event_id = 900000007 AND query_text = '산책길 소음 기록' AND site = 'search.example.net';
UPDATE research_event SET query_text = 'satellite orbit propagation python', site = 'github.com'
WHERE event_id = 900000008 AND query_text = '정한 시각에 알림 보내기' AND site = 'search.example.net';
UPDATE research_event SET query_text = 'constellation recognition night sky photo', site = 'github.com', field_label = '알고리즘·모델·연구 방법'
WHERE event_id = 900000010 AND query_text = '별자리 알아보는 모델' AND site = 'search.example.net' AND field_label = '사전학습 모델';
UPDATE research_event SET query_text = 'asteroid close approach python', site = 'github.com'
WHERE event_id = 900000011 AND query_text = '굽기 기록 견주기' AND site = 'search.example.net';
UPDATE other_tool_result SET item_key = 'esa anomaly dataset'
WHERE otr_id = 900000001 AND item_key = 'demo-minutes-100';
UPDATE other_tool_result SET item_key = 'nab'
WHERE otr_id = 900000003 AND item_key = 'demo-script-pack';
UPDATE other_tool_result SET item_key = 'telemanom'
WHERE otr_id = 900000002 AND item_key = 'demo-task-pick';
UPDATE other_tool_result SET item_key = 'esa anomaly dataset'
WHERE otr_id = 900000004 AND item_key = 'demo-minutes-100';
UPDATE other_tool_result SET item_key = 'alibi detect'
WHERE otr_id = 900000005 AND item_key = 'demo-voice-note';
UPDATE other_tool_result SET item_key = 'stumpy'
WHERE otr_id = 900000006 AND item_key = 'demo-weekly-list';
UPDATE other_tool_result SET item_key = 'poliastro'
WHERE otr_id = 900000009 AND item_key = 'demo-paper-card';
UPDATE other_tool_result SET item_key = 'sqlite'
WHERE otr_id = 900000008 AND item_key = 'demo-small-table';
UPDATE other_tool_result SET item_key = 'python skyfield'
WHERE otr_id = 900000007 AND item_key = 'demo-timer';

-- 실제 도구에 지어낸 점수를 붙이지 않는다. 확신, 관리 점수, 두 점수를 비운다(화면에는 자료 없음)
UPDATE judgement SET confidence = NULL WHERE judgement_id BETWEEN 900000001 AND 900000017 AND candidate_id BETWEEN 900000021 AND 900000082;
DELETE FROM part_score WHERE setup_id IN (900000001, 900000002) AND candidate_id BETWEEN 900000051 AND 900000054;
UPDATE scan_result SET maint_score = NULL WHERE scan_id BETWEEN 900000001 AND 900000007 AND setup_id IN (900000001, 900000002);
UPDATE scan_result SET fail_reason = '예시로 넣은 불통과. 이 도구를 실제로 검사한 결과가 아님'
WHERE scan_id = 900000007 AND fail_reason = '알려진 취약점 1건';
UPDATE scan_result SET vuln_found = FALSE WHERE scan_id = 900000007 AND fail_reason = '예시로 넣은 불통과. 이 도구를 실제로 검사한 결과가 아님';
UPDATE setup_part SET conflict_warning = '예시로 넣은 부딪침 경고. 실제로 부딪친 것이 아님'
WHERE setup_id = 900000002 AND candidate_id = 900000054 AND conflict_warning = '정한 시각 부르미와 같은 포트를 씀';

-- 셋업의 나머지
UPDATE env_card SET framework = 'FastAPI', dependencies = 'fastapi, skyfield, numpy'
WHERE env_card_id = 900000001 AND framework = '작은 웹 틀' AND dependencies = '표 저장소 하나';
UPDATE setup_fragment SET reason = '궤도 자료로 위성이 어디 있는지 셈함'
WHERE fragment_id = 900000001 AND reason = '정한 시각에 맞춰 도는 가장 작은 부품';
UPDATE update_proposal SET reason = '여러 알림 서비스로 보내는 도구가 새로 찾아짐'
WHERE proposal_id = 900000001 AND reason = '여러 곳으로 알림을 보내는 부품이 새로 찾아짐';

-- 개념 카드와 방법론 (3번 조사)
UPDATE concept_card SET title = '텔레메트리'
WHERE concept_id = 900000001 AND title = '할 일 문장';
UPDATE concept_card SET title = '정답이 붙은 이상 구간'
WHERE concept_id = 900000002 AND title = '정답이 붙은 예시';
UPDATE concept_paragraph SET body = '텔레메트리는 우주선이 보내는 상태 기록이다. 지난 값으로 다음 값을 예측해 두고, 실제 값이 예측과 많이 다르면 이상으로 본다.'
WHERE concept_id = 900000001 AND seq = 1 AND body = '할 일 문장은 누가 무엇을 언제까지 하는지가 든 문장이다. 셋 가운데 하나가 빠져도 할 일일 수 있다.';
UPDATE concept_paragraph SET body = '온도나 전압이 고장 전에 평소와 다르게 움직일 때가 있어, 그 움직임을 먼저 알아채려고 쓴다.'
WHERE concept_id = 900000001 AND seq = 2 AND body = '회의록에서는 "하기로 함"처럼 끝나는 문장이 할 일일 때가 많다.';
UPDATE concept_paragraph SET body = '값 하나만 보면 놓치고, 여러 값을 함께 봐야 보이는 이상도 있을 수 있다.'
WHERE concept_id = 900000001 AND seq = 3 AND body = '말끝만 보고 고르면 지난 일을 적은 문장도 섞일 수 있다.';
UPDATE concept_paragraph SET body = '정답이 붙은 이상 구간은 사람이 미리 이상하다고 표시해 둔 때다. 찾은 결과가 맞는지 이것과 견준다.'
WHERE concept_id = 900000002 AND seq = 1 AND body = '정답이 붙은 예시는 사람이 미리 할 일에 표시해 둔 회의록이다. 고른 결과가 맞는지 이것과 견준다.';
UPDATE concept_paragraph SET body = '다른 위성의 기록으로 잘 맞아도 우리 위성에서는 덜 맞을 수 있다.'
WHERE concept_id = 900000002 AND seq = 2 AND body = '예시가 우리 회의록과 말투가 다르면 점수가 좋아도 실제로는 덜 맞을 수 있다.';
UPDATE quiz SET question = '다음 가운데 텔레메트리는 무엇일까요?', choices = '위성 발사 날짜|위성이 1분마다 보내는 배터리 전압|위성을 만든 회사 이름', answer_key = '위성이 1분마다 보내는 배터리 전압'
WHERE quiz_id = 900000001 AND question = '다음 가운데 할 일 문장은 무엇일까요?' AND choices = '지난주에 의자를 옮겼다|가온이 금요일까지 의자를 옮기기로 함|의자는 창고에 있다' AND answer_key = '가온이 금요일까지 의자를 옮기기로 함';
UPDATE quiz SET question = '정답이 붙은 이상 구간은 어디에 쓸까요?', choices = '찾은 결과가 맞는지 견주기|기록을 짧게 줄이기|위성의 이름 정하기', answer_key = '찾은 결과가 맞는지 견주기'
WHERE quiz_id = 900000002 AND question = '정답이 붙은 예시는 어디에 쓸까요?' AND choices = '고른 결과가 맞는지 견주기|회의록을 짧게 줄이기|회의 날짜 정하기' AND answer_key = '고른 결과가 맞는지 견주기';
UPDATE quiz_attempt SET chosen = '위성 발사 날짜'
WHERE attempt_id = 900000001 AND chosen = '지난주에 의자를 옮겼다';
UPDATE method_template SET verify_weight = '무겁게 - 바꿀 때마다 표시된 구간으로 다시 잼'
WHERE template_id = 900000001 AND verify_weight = '무겁게 - 바꿀 때마다 예시로 다시 잼';
UPDATE method_template_cell SET measure = '팀 사람 둘이 읽고 같은 뜻으로 말함'
WHERE template_id = 900000001 AND cell_no = 1 AND measure = '모임 사람 둘이 읽고 같은 뜻으로 말함';
UPDATE method_template_cell SET instruction = '이상이 표시된 기록 열 구간을 골라 두기', record_field = '고른 구간 목록', check_rule = '구간마다 표시가 하나 이상'
WHERE template_id = 900000001 AND cell_no = 2 AND instruction = '견줄 회의록 열 편에 할 일을 표시하기' AND record_field = '표시한 회의록 목록' AND check_rule = '편마다 표시가 하나 이상';
UPDATE method_template_cell SET instruction = '가장 쉬운 방법으로 먼저 찾아 보기', check_rule = '기록 하나가 끝까지 돌아감', measure = '찾는 데 걸린 시간'
WHERE template_id = 900000001 AND cell_no = 3 AND instruction = '가장 쉬운 방법으로 먼저 뽑아 보기' AND check_rule = '회의록 한 편이 끝까지 돌아감' AND measure = '뽑는 데 걸린 시간';
UPDATE method_template_cell SET instruction = '표시와 견줘 놓친 것과 잘못 울린 것 세기', record_field = '놓친 수, 잘못 울린 수'
WHERE template_id = 900000001 AND cell_no = 4 AND instruction = '표시와 견줘 놓친 것과 잘못 뽑은 것 세기' AND record_field = '놓친 수, 잘못 뽑은 수';

-- 셋업 1판의 파일. 맨 마지막에 넣는다: 이 줄이 있으면 이 파일은 끝까지 들어간 것이다(db/apply.py)
INSERT INTO file_blob (ref, media_type, body, created_at)
SELECT 'e7cf2d61b65388999fd06a2a1147cd8e4f13f4349f2e2393377c007faaef436a', 'application/json', '{"name": "example-sbom", "packages": ["skyfield", "sqlite", "satellite.js"]}', '2026-12-15 04:20:00' FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM file_blob WHERE ref = 'e7cf2d61b65388999fd06a2a1147cd8e4f13f4349f2e2393377c007faaef436a');
UPDATE scan_result SET sbom_ref = 'e7cf2d61b65388999fd06a2a1147cd8e4f13f4349f2e2393377c007faaef436a' WHERE scan_id BETWEEN 900000001 AND 900000006 AND sbom_ref = '746d3c40ab2aa13416e15ad9daca289a9cd22c8139bbcf6516b4c4e7155f5cba';
INSERT INTO file_blob (ref, media_type, body, created_at)
SELECT 'f05514573eabf7c9e9af1e196cb35e6cb703918916d7249cfd1cfadc4aaf3013', 'text/plain', '예시 셋업 설계도
조사 건 번호: 900000005
부품: Skyfield - SQLite - satellite.js
', '2026-12-15 04:20:00' FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM file_blob WHERE ref = 'f05514573eabf7c9e9af1e196cb35e6cb703918916d7249cfd1cfadc4aaf3013');
UPDATE setup_version SET blueprint_ref = 'f05514573eabf7c9e9af1e196cb35e6cb703918916d7249cfd1cfadc4aaf3013' WHERE setup_id = 900000001 AND blueprint_ref = '4407faea24236d2f63d36c9945bc883b0dea2c8f3f1f7f4909e22b7e85a9cf8e';
INSERT INTO file_blob (ref, media_type, body, created_at)
SELECT '0472430351f85f916ef5250d8e0a009e79d9b7155653e1692ff5d1ad190e0f07', 'application/yaml', '# 예시 셋업. 어떤 모양인지 보이려고 넣은 것이라 그대로 띄우지 않음
services:
  app:
    image: python:3.12-slim
    command: python -m app
    volumes:
      - data:/data
volumes:
  data:
', '2026-12-15 04:20:00' FROM (SELECT 1 AS x) d
WHERE NOT EXISTS (SELECT 1 FROM file_blob WHERE ref = '0472430351f85f916ef5250d8e0a009e79d9b7155653e1692ff5d1ad190e0f07');
UPDATE setup_version SET compose_ref = '0472430351f85f916ef5250d8e0a009e79d9b7155653e1692ff5d1ad190e0f07' WHERE setup_id = 900000001 AND compose_ref = '84398633ac9292661140ea4c1c3012d4accc9d284bc6b60a1cfa38d928f95045';
