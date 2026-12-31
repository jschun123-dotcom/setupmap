-- 0055_rollback_target.sql — 더 앞의 판으로 되돌리기, 뜨지 못한 되돌리기의 기록 (이슈 #658, data-model X73)
-- 더하기만 한다. 옛 판은 이 칸과 표를 모르고 지나간다
-- to_version_id: 되돌리기가 돌아갈 판. 요청할 때 적는다. 옛 기록에는 없다
-- done_at: 되돌리기가 끝난 때(실패로 끝난 것도). 이력은 이 줄의 번호로 차례를 정한다. 때는 초까지라 같은 초의 되돌리기와 다음 배포를 가르지 못한다
-- fail_reason: 되돌리지 못하고 본래 판으로 남은 까닭. 비어 있으면 되돌린 것
ALTER TABLE ops_action ADD COLUMN to_version_id INTEGER NULL;
ALTER TABLE ops_action ADD COLUMN done_at TIMESTAMP NULL;
ALTER TABLE ops_action ADD COLUMN fail_reason VARCHAR(1000) NULL;
-- 방에 교체 기록이 남은 판정 모델의 이미지와, 그 이미지가 서버에 있는지. worker 가 보고 적는다(화면의 API 는 방을 볼 수 없다, 결정 056)
-- 다 읽었는지는 아래 표의 read_at 이 말한다: 비어 있으면 아직 모르는 것, 읽었는데 줄이 없으면 남은 기록이 하나도 없는 것. on_node 가 비면 이미지가 있는지는 아직 모르는 것
CREATE TABLE IF NOT EXISTS judge_image_kept (
  image_tag  VARCHAR(200) NOT NULL,
  on_node    BOOLEAN      NULL,
  seen_at    TIMESTAMP    NOT NULL,
  CONSTRAINT pk_judge_image_kept PRIMARY KEY (image_tag)
);
-- 위의 표를 언제 다시 볼지. 줄은 하나뿐. 화면이 열려 있을 때만(asked_at) 보고, 본 지 얼마 안 됐으면(looked_at) 다시 보지 않는다. read_at: 끝까지 읽은 때(보다가 실패하면 그대로)
CREATE TABLE IF NOT EXISTS judge_image_look (
  look_name  VARCHAR(10)  NOT NULL,
  asked_at   TIMESTAMP    NULL,
  looked_at  TIMESTAMP    NULL,
  read_at    TIMESTAMP    NULL,
  CONSTRAINT pk_judge_image_look PRIMARY KEY (look_name)
);
INSERT INTO judge_image_look (look_name, asked_at, looked_at, read_at)
SELECT 'judge', NULL, NULL, NULL FROM (SELECT 1 AS x) d WHERE NOT EXISTS (SELECT 1 FROM judge_image_look);
