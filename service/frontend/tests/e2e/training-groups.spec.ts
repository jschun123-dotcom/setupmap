import { expect, test } from '@playwright/test'
import { fakeServer, operator } from './fake'

const head = { table_no: 2, hash: 'ed287277', version_no: 1, row_count: 52341, added_count: 13163, made_at: '2026-12-29T01:00:00Z' }
const goals = ['별을 본다\n밝기의 변화를 잰다\n주기를 믿을 만하게 얻는다', '아주 긴 상황을 적은 목적 글이라 휴대폰에서는 여러 줄로 꺾여야 하고 옆으로 넘치면 안 된다\n하고 싶은 것\n결과']
const row = (row_no: number) => ({ row_no, purpose: goals[0], item_name: `도구-${row_no}`, kind: 'package', label: row_no % 5 ? 0 : 1, role: 'taught', fold: 3, state: 'base', domain: 'space', month: '2023-12', repo: 'a/b', values: [0.8123, null], score: 0.9132, doubts: [] })

for (const width of [1280, 390]) {
  test(`학습 데이터: 목적 글별로 묶고, 펴면 그 글의 후보만 받아 보인다 (${width})`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 })
    const asked: string[] = []
    const training = { base: { version: '7daac9f5', exam_print: '80dda6fd', before: '2024-01', exam_repos: 412 }, limits: { request_bytes: 900000, rows: 20000 }, draft: null, versions: [], erasures: [], retrain: { ready: true, message: '', runs: [], versions: [] } }
    await fakeServer(page, operator, {
      'GET /ops/training': () => [200, training],
      'GET /ops/training/runs': () => [200, training.retrain],
      'GET /ops/training/table': ({ query }) => {
        asked.push(query.toString())
        const table = { tables: [head], table: { ...head, exam_count: 561, study_count: 2907, ones: 13000, zeros: 39341, record_only: 1084, left_out: 0, tools: true }, summary: null, page: 1, size: 50, features: [{ key: 'name', name: '이름 유사도', meaning: '얼마나 가까운가' }, { key: 'desc', name: '설명 유사도', meaning: '설명과 가까운가' }] }
        if (query.get('group') === 'true') return [200, { ...table, total: 62, rows: [], groups: { total: 2, repeats: 0, list: goals.map((purpose, n) => ({ goal: String(n).repeat(16), count: n ? 2 : 60, ones: n ? 0 : 12, purpose, domain: 'space', month: '2023-12', repo: 'a/b' })) } }]
        return [200, { ...table, total: 60, groups: null, rows: Array.from({ length: 50 }, (_, n) => row(n + 1)) }]
      },
    })
    const wide = () => page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
    await page.goto('/ops/training')
    await page.getByRole('button', { name: '목적 글별로 묶어 보기' }).click()
    await expect(page.getByText(/진짜 중복은 0줄입니다/)).toBeVisible()
    const list = page.getByRole('list', { name: '목적 글마다의 후보' })
    await expect(list.getByRole('button')).toHaveCount(2)
    expect(await wide()).toBeLessThanOrEqual(0)
    await list.getByRole('button', { name: /별을 본다/ }).click()
    await expect(list.getByRole('table').getByRole('row')).toHaveCount(51)
    expect(asked.at(-1)).toContain(`goal=${'0'.repeat(16)}`)
    expect(await wide()).toBeLessThanOrEqual(0)
    await page.screenshot({ path: info.outputPath('groups.png') })
  })
}
