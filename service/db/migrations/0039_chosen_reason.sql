-- 0039_chosen_reason.sql — 사람이 고친 고른 이유 (data-model X55, 결정 087)
-- AI의 이유는 사건 기록(research_event)에 그대로 있다. 줄을 지우면 AI 초안으로 돌아간다
-- 더하기만 한다. 옛 판은 이 표를 모르고 지나가므로 함께 떠 있어도 되고, 되돌려도 표는 그대로 둔다
CREATE TABLE IF NOT EXISTS chosen_reason (
  candidate_id  INTEGER       NOT NULL,
  user_id       INTEGER       NOT NULL,
  reason        VARCHAR(500)  NOT NULL,
  edited_at     TIMESTAMP     NOT NULL,
  CONSTRAINT pk_chosen_reason PRIMARY KEY (candidate_id, user_id),
  CONSTRAINT fk_chosen_reason_candidate FOREIGN KEY (candidate_id) REFERENCES candidate (candidate_id),
  CONSTRAINT fk_chosen_reason_user FOREIGN KEY (user_id) REFERENCES app_user (user_id)
);
