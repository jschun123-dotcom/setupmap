-- 0059_project_type_names.sql — 프로젝트 종류 둘의 보이는 이름 (이슈 #690)
-- 열쇠(cli, plugin)와 차례는 그대로다. 이름은 fogmap/kinds.py 와 같아야 한다(tests/test_kinds.py)
UPDATE project_type SET type_name = 'CLI 도구' WHERE type_key = 'cli';
UPDATE project_type SET type_name = '플러그인·MCP' WHERE type_key = 'plugin';
