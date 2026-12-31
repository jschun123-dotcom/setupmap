-- 0044_view_version.sql — DB 에 지금 있는 뷰의 판 번호 (결정 117, 이슈 #422, data-model X64)
-- 줄은 하나뿐이고 db/apply.py 만 쓴다. 코드의 번호(VIEW_VERSION)가 이보다 낮으면 뷰 파일을 돌리지 않는다
-- 줄이 없음 = 번호를 적기 전의 코드가 만든 뷰
-- 뷰 파일보다 먼저 돌린다. 더하기만 한다. 되돌려도 표는 그대로 둔다
CREATE TABLE IF NOT EXISTS schema_view_version (
  row_no      INTEGER    NOT NULL,
  version_no  INTEGER    NOT NULL,
  applied_at  TIMESTAMP  NOT NULL,
  CONSTRAINT pk_schema_view_version PRIMARY KEY (row_no),
  CONSTRAINT chk_schema_view_version CHECK (row_no = 1)
);
