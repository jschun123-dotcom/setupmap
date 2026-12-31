-- 0002_views.sqlite.sql — 게이트 판정 뷰 4개 (data-model.md §4 "먼저"). 0002_views.mariadb.sql 과 본문이 같다.
-- SQLite 에는 CREATE OR REPLACE VIEW 가 없다. apply.py 가 한 트랜잭션으로 돌리므로 빈 틈은 없다.

-- G1: 취소한 추가 초안을 뺀 범위안 가운데 판 번호가 가장 큰 것이 고정되었는가
DROP VIEW IF EXISTS v_gate_g1_live;
CREATE VIEW v_gate_g1_live AS
SELECT s.case_id, s.scope_id, s.version_no, s.status, s.approved_by_kind,
  CASE WHEN s.status = 'fixed' THEN TRUE ELSE FALSE END AS is_open
FROM scope_plan s
WHERE s.version_no = (SELECT MAX(s2.version_no) FROM scope_plan s2
                       WHERE s2.case_id = s.case_id
                         AND NOT EXISTS (SELECT 1 FROM scope_cancel x WHERE x.scope_id = s2.scope_id));

-- G2: 선택 항목마다 막을 이유. 0행이어야 확정할 수 있다.
--   other_case  = 후보의 조사 건이 선택의 조사 건과 다름
--   no_evidence = 그 후보 자신의, 같은 조사 건의 open 사건으로 이어진 경로가 없음
DROP VIEW IF EXISTS v_gate_g2_live;
CREATE VIEW v_gate_g2_live AS
SELECT si.selection_id, si.candidate_id, 'other_case' AS block_reason
FROM selection_item si
JOIN selection se ON se.selection_id = si.selection_id
JOIN candidate c ON c.candidate_id = si.candidate_id
WHERE c.case_id <> se.case_id
UNION ALL
SELECT si.selection_id, si.candidate_id, 'no_evidence' AS block_reason
FROM selection_item si
JOIN candidate c ON c.candidate_id = si.candidate_id
WHERE NOT EXISTS (
  SELECT 1 FROM source_path p
  JOIN research_event e ON e.event_id = p.open_event_id
  WHERE p.candidate_id = c.candidate_id
    AND e.event_kind = 'open' AND e.candidate_id = c.candidate_id AND e.case_id = c.case_id);

-- G5: 포함 부품마다 최신 검사 한 건(scanned_at, 같으면 scan_id 가 큰 것)이 통과가 아니거나 없으면 한 줄
DROP VIEW IF EXISTS v_gate_g5_live;
CREATE VIEW v_gate_g5_live AS
SELECT sp.setup_id, sp.candidate_id,
  CASE WHEN EXISTS (SELECT 1 FROM scan_result s0
                     WHERE s0.setup_id = sp.setup_id AND s0.candidate_id = sp.candidate_id)
       THEN 'failed' ELSE 'not_scanned' END AS scan_state
FROM setup_part sp
WHERE sp.included = TRUE
  AND NOT EXISTS (
    SELECT 1 FROM scan_result sr
     WHERE sr.setup_id = sp.setup_id AND sr.candidate_id = sp.candidate_id AND sr.passed = TRUE
       AND NOT EXISTS (SELECT 1 FROM scan_result s2
                        WHERE s2.setup_id = sr.setup_id AND s2.candidate_id = sr.candidate_id
                          AND (s2.scanned_at > sr.scanned_at
                               OR (s2.scanned_at = sr.scanned_at AND s2.scan_id > sr.scan_id))));

-- G8: 보류할 판. 판정 모델은 data-model §4-1 의 순서를 따른다 — 탈락(failed)은 보류가 아니다.
--   견줄 현행 판이 있는지는 base_version_id 만 믿지 않고 champion 표로도 본다(이미 승격했던 판은 다시 보지 않음).
--   cells_json 의 칸 이름은 judge/evaluate.py 가 내는 열 개. 칸이 빠졌거나 pass 가 아니면 보류한다.
--   not_applicable 은 champion·domain_champion 은 첫 판, train_seconds 는 모델을 받아 온 판만.
--   JSON_EXTRACT 는 MariaDB 에서 따옴표를 붙여, SQLite 에서 떼고 돌려주므로 두 꼴과 견준다.
--   조사 엔진 판은 0005 의 뷰가 들어올 때까지 언제나 보류다.
DROP VIEW IF EXISTS v_gate_g8_live;
CREATE VIEW v_gate_g8_live AS
SELECT ev.engine_version_id, ev.kind,
  CASE WHEN ev.kind = 'engine' THEN 'engine_gate_not_ready'
       WHEN r.engine_version_id IS NULL THEN 'no_result'
       ELSE 'not_measured' END AS hold_reason
FROM engine_version ev
LEFT JOIN judge_gate_result r ON r.engine_version_id = ev.engine_version_id
LEFT JOIN champion ch ON ch.kind = 'judge_model' AND ch.engine_version_id <> ev.engine_version_id
                     AND ev.status <> 'promoted'
WHERE ev.kind = 'engine'
   OR r.engine_version_id IS NULL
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
          ELSE 0 END = 1));
