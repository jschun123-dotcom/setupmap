-- 0005_views.sqlite.sql — 나머지 뷰 6개와, 조사 엔진 판까지 보는 v_gate_g8_live (data-model.md §4). 0005_views.mariadb.sql 과 본문이 같고 만료 식 한 줄만 다르다.

-- 자료 한 건마다 적용할 보관 기간과 만료 여부 (FR-009·070·073). 유효기간 판정은 여기 한 곳뿐이다.
--   shelf·idea_text 는 조사 건 번호, env_card 는 카드 번호. 카드는 소속 조직마다 한 줄(소속이 없으면 org_id NULL 한 줄)
DROP VIEW IF EXISTS v_retention_effective;
CREATE VIEW v_retention_effective AS
SELECT x.data_kind, x.item_id, x.org_id, x.owner_id, x.started_at, x.retention_days,
  CASE WHEN x.retention_days IS NOT NULL AND x.started_at IS NOT NULL AND datetime(x.started_at, '+' || x.retention_days || ' days') <= CURRENT_TIMESTAMP THEN TRUE ELSE FALSE END AS expired
FROM (
  SELECT 'shelf' AS data_kind, rc.case_id AS item_id, rc.org_id, rc.owner_user_id AS owner_id,
    (SELECT MAX(b.created_at) FROM research_bundle b WHERE b.case_id = rc.case_id) AS started_at,
    COALESCE(p.retention_days, (SELECT r.retention_days FROM retention_service r WHERE r.data_kind = 'shelf')) AS retention_days
  FROM research_case rc
  LEFT JOIN org_policy p ON p.org_id = rc.org_id AND p.target_kind = 'shelf'
  UNION ALL
  SELECT 'env_card' AS data_kind, ec.env_card_id AS item_id, m.org_id, ec.user_id AS owner_id, ec.updated_at AS started_at,
    COALESCE(p.retention_days, (SELECT r.retention_days FROM retention_service r WHERE r.data_kind = 'env_card')) AS retention_days
  FROM env_card ec
  LEFT JOIN org_member m ON m.user_id = ec.user_id
  LEFT JOIN org_policy p ON p.org_id = m.org_id AND p.target_kind = 'env_card'
  UNION ALL
  SELECT 'idea_text' AS data_kind, rc.case_id AS item_id, rc.org_id, rc.owner_user_id AS owner_id, rc.created_at AS started_at,
    (SELECT r.retention_days FROM retention_service r WHERE r.data_kind = 'idea_text') AS retention_days
  FROM research_case rc
) x;

-- G7 의 바탕: 조사 건마다 볼 권한(기준 뷰와 같은 식)이 있고 만료도 아닌가. 허용 기록이 있어도 만료면 가려진다
DROP VIEW IF EXISTS v_shelf_visibility_live;
CREATE VIEW v_shelf_visibility_live AS
SELECT v.org_id, v.user_id AS viewer_id, o.user_id AS owner_id, rc.case_id,
  CASE WHEN rt.expired = TRUE THEN FALSE
       WHEN v.user_id = o.user_id THEN TRUE
       WHEN p.viewer_scope = 'org' THEN TRUE
       WHEN EXISTS (SELECT 1 FROM shelf_access_request r
                     WHERE r.org_id = v.org_id AND r.requester_id = v.user_id
                       AND r.owner_id = o.user_id AND r.status = 'granted') THEN TRUE
       ELSE FALSE END AS visible
FROM org_member v
JOIN org_member o ON o.org_id = v.org_id
JOIN research_case rc ON rc.org_id = o.org_id AND rc.owner_user_id = o.user_id
JOIN v_retention_effective rt ON rt.data_kind = 'shelf' AND rt.item_id = rc.case_id
LEFT JOIN org_policy p ON p.org_id = v.org_id AND p.target_kind = 'shelf';

-- G7 판정 지점: 가려진 조사 건
DROP VIEW IF EXISTS v_gate_g7_live;
CREATE VIEW v_gate_g7_live AS
SELECT org_id, viewer_id, owner_id, case_id FROM v_shelf_visibility_live WHERE visible = FALSE;

-- 겹친 지도: 구성원 × 모든 자리. 가려진 것이 있는 자리를 빈 곳으로 보이지 않고, 가려진 수는 내보내지 않는다
--   조사 건이 자리에 걸린다 = 그 자리에 후보가 있거나, 취소하지 않은 범위안이 그 자리를 포함한다
DROP VIEW IF EXISTS v_org_overlay_live;
CREATE VIEW v_org_overlay_live AS
SELECT v.org_id, v.user_id AS viewer_id, o.user_id AS owner_id, t.slot_id,
  CASE WHEN COALESCE(x.chosen, 0) > 0 THEN 'chosen'
       WHEN COALESCE(x.hidden, 0) > 0 THEN 'hidden'
       ELSE 'empty' END AS cell_state,
  CASE WHEN COALESCE(x.chosen, 0) > 0 THEN x.chosen ELSE NULL END AS chosen_count
FROM org_member v
JOIN org_member o ON o.org_id = v.org_id
CROSS JOIN taxonomy_slot t
LEFT JOIN (
  SELECT sv.org_id, sv.viewer_id, sv.owner_id, k.slot_id,
    SUM(CASE WHEN sv.visible = TRUE THEN k.picked ELSE 0 END) AS chosen,
    SUM(CASE WHEN sv.visible = FALSE THEN 1 ELSE 0 END) AS hidden
  FROM v_shelf_visibility_live sv
  JOIN (
    SELECT cs.case_id, cs.slot_id, CASE WHEN cs.decision = 'select' THEN 1 ELSE 0 END AS picked
    FROM v_candidate_state cs
    UNION ALL
    SELECT sp.case_id, ss.slot_id, 0 AS picked
    FROM scope_slot ss JOIN scope_plan sp ON sp.scope_id = ss.scope_id
    WHERE ss.included = TRUE AND NOT EXISTS (SELECT 1 FROM scope_cancel sx WHERE sx.scope_id = sp.scope_id)
  ) k ON k.case_id = sv.case_id
  GROUP BY sv.org_id, sv.viewer_id, sv.owner_id, k.slot_id
) x ON x.org_id = v.org_id AND x.viewer_id = v.user_id AND x.owner_id = o.user_id AND x.slot_id = t.slot_id;

-- 환경 카드도 카드별 권한과 만료를 함께 본다 (FR-073)
DROP VIEW IF EXISTS v_env_card_visible;
CREATE VIEW v_env_card_visible AS
SELECT v.org_id, v.user_id AS viewer_id, rt.owner_id, rt.item_id AS env_card_id,
  CASE WHEN rt.expired = TRUE THEN FALSE
       WHEN v.user_id = rt.owner_id THEN TRUE
       WHEN p.viewer_scope = 'org' THEN TRUE
       ELSE FALSE END AS visible
FROM org_member v
JOIN v_retention_effective rt ON rt.data_kind = 'env_card' AND rt.org_id = v.org_id
LEFT JOIN org_policy p ON p.org_id = v.org_id AND p.target_kind = 'env_card';

-- 조사 건마다 사람에게 묻고 확인받은 수 (FR-022·080). 에이전트 통로의 생략은 따로 세어 자율 집계에서 뺀다
--   questions + sample_checks + confirms + skips + agent_skips = human_intervention 의 줄 수
DROP VIEW IF EXISTS v_case_tally;
CREATE VIEW v_case_tally AS
SELECT rc.case_id, rc.engine_version_id, rc.channel,
  (SELECT COUNT(*) FROM human_intervention h WHERE h.case_id = rc.case_id AND h.kind = 'low_conf_question') AS questions,
  (SELECT COUNT(*) FROM human_intervention h WHERE h.case_id = rc.case_id AND h.kind = 'sample_check') AS sample_checks,
  (SELECT COUNT(*) FROM human_intervention h WHERE h.case_id = rc.case_id AND h.kind = 'scope_confirm') AS confirms,
  (SELECT COUNT(*) FROM human_intervention h WHERE h.case_id = rc.case_id AND h.kind = 'scope_skip' AND rc.channel <> 'agent') AS skips,
  (SELECT COUNT(*) FROM human_intervention h WHERE h.case_id = rc.case_id AND h.kind = 'scope_skip' AND rc.channel = 'agent') AS agent_skips,
  (SELECT COUNT(*) FROM clarify_question q WHERE q.case_id = rc.case_id) AS clarifies
FROM research_case rc;

-- G8: 보류할 판. 판정 모델 쪽은 0002_views 와 글자까지 같고, 조사 엔진 쪽(data-model §4-2)을 더했다.
--   탈락은 앱이 먼저 정하므로(engine_gate.py) status 가 failed 인 엔진 판은 보류가 아니다.
DROP VIEW IF EXISTS v_gate_g8_live;
CREATE VIEW v_gate_g8_live AS
SELECT ev.engine_version_id, ev.kind,
  CASE WHEN ev.kind = 'engine' AND sc.engine_version_id IS NULL THEN 'no_result'
       WHEN ev.kind = 'judge_model' AND r.engine_version_id IS NULL THEN 'no_result'
       ELSE 'not_measured' END AS hold_reason
FROM engine_version ev
LEFT JOIN judge_gate_result r ON r.engine_version_id = ev.engine_version_id
LEFT JOIN champion ch ON ch.kind = 'judge_model' AND ch.engine_version_id <> ev.engine_version_id
                     AND ev.status <> 'promoted'
LEFT JOIN scorecard sc ON sc.engine_version_id = ev.engine_version_id
LEFT JOIN scorecard_extra se ON se.engine_version_id = ev.engine_version_id
LEFT JOIN scorecard_understanding su ON su.engine_version_id = ev.engine_version_id
WHERE (ev.kind = 'engine' AND ev.status <> 'failed' AND (
        sc.engine_version_id IS NULL OR se.engine_version_id IS NULL
        OR sc.general_acc IS NULL OR sc.domain_acc IS NULL OR sc.process_scores IS NULL OR sc.usage_cost IS NULL
        OR sc.domains_total = 0 OR sc.domains_measured < sc.domains_total OR sc.baseline_compared = FALSE
        OR se.asks_per_case IS NULL OR se.missed_ask_rate IS NULL OR se.redirects_per_case IS NULL
        OR se.baseline_general_acc IS NULL OR se.baseline_domain_acc IS NULL OR se.baseline_cost IS NULL
        OR se.base_general_acc IS NULL OR se.base_domain_acc IS NULL OR se.base_cost IS NULL
        OR se.base_asks_per_case IS NULL OR se.base_redirects_per_case IS NULL OR se.domain_json IS NULL
        OR su.engine_version_id IS NULL OR su.tasks_json = '[]'
        OR (SELECT COUNT(*) FROM service_setting s WHERE s.setting_key IN ('gate.engine.min_gain','gate.engine.missed_ask_max')
             AND s.setting_value IS NOT NULL) < 2))
   OR (ev.kind = 'judge_model' AND (
        r.engine_version_id IS NULL
        OR (r.verdict <> 'failed' AND (
        r.verdict = 'held'
        OR r.miss10 IS NULL OR r.miss10_lo IS NULL OR r.miss10_hi IS NULL
        OR r.random_miss10 IS NULL OR r.random_lo IS NULL OR r.random_hi IS NULL
        OR ((ev.base_version_id IS NOT NULL OR ch.kind IS NOT NULL)
            AND (r.champion_miss10 IS NULL OR r.champion_lo IS NULL OR r.champion_hi IS NULL))
        OR r.domain_json IS NULL OR r.p95_ms IS NULL OR r.memory_mb IS NULL OR r.image_mb IS NULL
        OR r.leak_overlap IS NULL
        OR CASE
          WHEN r.cells_json IS NULL OR JSON_VALID(r.cells_json) = 0 THEN 1
          WHEN COALESCE(JSON_EXTRACT(r.cells_json, '$.random'), '') NOT IN ('pass','"pass"')
               OR COALESCE(JSON_EXTRACT(r.cells_json, '$.recall'), '') NOT IN ('pass','"pass"')
               OR COALESCE(JSON_EXTRACT(r.cells_json, '$.domain_values'), '') NOT IN ('pass','"pass"')
               OR COALESCE(JSON_EXTRACT(r.cells_json, '$.p95'), '') NOT IN ('pass','"pass"')
               OR COALESCE(JSON_EXTRACT(r.cells_json, '$.memory'), '') NOT IN ('pass','"pass"')
               OR COALESCE(JSON_EXTRACT(r.cells_json, '$.image'), '') NOT IN ('pass','"pass"')
               OR COALESCE(JSON_EXTRACT(r.cells_json, '$.leak'), '') NOT IN ('pass','"pass"') THEN 1
          WHEN COALESCE(JSON_EXTRACT(r.cells_json, '$.champion'), '') NOT IN ('pass','"pass"')
               AND NOT (ev.base_version_id IS NULL AND ch.kind IS NULL AND COALESCE(JSON_EXTRACT(r.cells_json, '$.champion'), '') IN ('not_applicable','"not_applicable"')) THEN 1
          WHEN COALESCE(JSON_EXTRACT(r.cells_json, '$.domain_champion'), '') NOT IN ('pass','"pass"')
               AND NOT (ev.base_version_id IS NULL AND ch.kind IS NULL AND COALESCE(JSON_EXTRACT(r.cells_json, '$.domain_champion'), '') IN ('not_applicable','"not_applicable"')) THEN 1
          WHEN COALESCE(JSON_EXTRACT(r.cells_json, '$.train_seconds'), '') NOT IN ('pass','"pass"')
               AND NOT (r.model_from_version_id IS NOT NULL AND COALESCE(JSON_EXTRACT(r.cells_json, '$.train_seconds'), '') IN ('not_applicable','"not_applicable"')) THEN 1
          ELSE 0 END = 1))));
