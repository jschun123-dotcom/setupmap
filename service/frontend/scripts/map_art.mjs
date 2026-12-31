// 지도와 조직 서가의 방 그림을 미리 그려 src/components/map/art/ 에 PNG 로 둔다(결정 087). 느린 기기에서 처음 그리는 몇 초를 없애려는 것.
// 사용: node scripts/map_art.mjs   (자리나 그림을 바꿨을 때만. 같은 입력이면 같은 그림이 나온다)
// 그림은 모두 여기서 직접 그린 도트다. 가져온 그림은 없다.
import { mkdirSync, writeFileSync } from 'node:fs'
import { crc32, deflateSync } from 'node:zlib'
import { chromium } from '@playwright/test'
import { FOG_COLS, fogCell, fogSize, ICON, ICONS, LAYOUTS, PAD, rnd, ROOM, ROOM_SHEET, ROOM_THINGS, ROOM_THINGS_SHEET, SHEET, STAGE_BY_SLOT, THINGS, TILE } from '../src/components/map/layout.ts'

const out = new URL('../src/components/map/art/', import.meta.url)
mkdirSync(out, { recursive: true })

/** 브라우저 안에서 돈다. 바깥 변수를 쓰지 못해 필요한 것은 모두 받는다 */
function draw({ layouts, cells, sizes, cols, PAD, TILE, ICON, SHEET, THINGS, rooms, rndSource }) {
  const rnd = new Function(`return (${rndSource})`)()
  const noise = (x, y, k, s) => {
    const a = Math.floor(x / k), b = Math.floor(y / k), u = x / k - a, v = y / k - b
    const m = (p, q, t) => p + (q - p) * t * t * (3 - 2 * t)
    return m(m(rnd(a, b, s), rnd(a + 1, b, s), u), m(rnd(a, b + 1, s), rnd(a + 1, b + 1, s), u), v)
  }
  const canvas = (w, h) => Object.assign(document.createElement('canvas'), { width: w, height: h })
  const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16))
  const box = (c, x, y, w, h, k) => { c.fillStyle = k; c.fillRect(Math.round(x), Math.round(y), w, h) }
  const rows = (c, x, y, all, k) => all.forEach(([o, w], j) => box(c, x + o, y + j, w, 1, k)) // 줄마다 [시작, 길이]
  const disc = (c, x, y, r, k) => { for (let j = -r; j <= r; j++) { const w = Math.round(Math.sqrt(r * r - j * j)); box(c, x - w, y + j, w * 2 + 1, 1, k) } }
  const line = (c, x, y, X, Y, w, k) => { const n = Math.max(Math.abs(X - x), Math.abs(Y - y)); for (let i = 0; i <= n; i++) box(c, x + (X - x) * i / n, y + (Y - y) * i / n, w, w, k) }

  // ---- 바다와 섬. 단계마다 섬의 색이 다르고, 같은 단계의 섬은 이어진다
  const LAND = [['#7fb069', '#6a9c57', '#557f46'], ['#c9b26b', '#b69e58', '#8f7b42'], ['#6fae8f', '#5b9a7c', '#457a61'], ['#c98f5f', '#b57d4f', '#8c5d38'], ['#9aa7c7', '#8693b6', '#66739a'], ['#8fb3b0', '#7ba19e', '#5b7f7c']]
  const tree = (c, x, y, h) => {
    box(c, x - 3, y, 7, 1, '#00000030'); box(c, x, y - 2, 1, 3, '#5b3a20')
    for (let j = 0; j < h; j++) { const w = 1 + Math.floor((j % 5) * .8 + j * .28); box(c, x - w, y - h - 1 + j, w * 2 + 1, 1, j % 5 > 3 ? '#23512f' : '#336d3f'); box(c, x - w, y - h - 1 + j, Math.max(1, w), 1, j % 5 > 3 ? '#2c6139' : '#4c8a52') }
  }
  const curve = (R) => {
    const all = []
    for (let i = 0; i < R.length - 1; i++) {
      const a = R[i - 1] ?? R[i], b = R[i], c = R[i + 1], d = R[i + 2] ?? c
      for (let t = 0; t < 1; t += .01) all.push([0, 1].map((k) => .5 * (2 * b[k] + (c[k] - a[k]) * t + (2 * a[k] - 5 * b[k] + 4 * c[k] - d[k]) * t * t + (3 * b[k] - a[k] - 3 * c[k] + d[k]) * t * t * t)))
    }
    return all
  }
  const sea = (layout) => {
    const STAGE_OF = layout.counts.flatMap((count, stage) => Array(count).fill(stage))
    const made = canvas(layout.w + PAD * 2, layout.h + PAD * 2), c = made.getContext('2d'), im = c.createImageData(made.width, made.height)
    /** 바닷가까지의 거리(안쪽이 음수)와 어느 단계의 땅인가 */
    const shore = (x, y) => {
      let best = 1e9, stage = 0
      for (let k = 0; k < 6; k++) {
        let v = 1e9
        layout.isles.forEach(([px, py, rx, ry], i) => {
          if (STAGE_OF[i] !== k) return
          const d = (Math.hypot((x - px) / rx, (y - py) / ry) - 1) * (rx + ry) / 2
          if (v > 1e8) v = d
          else { const h = Math.max(12 - Math.abs(v - d), 0) / 12; v = Math.min(v, d) - h * h * 3 }
        })
        if (v < best) { best = v; stage = k }
      }
      return [best + (noise(x + 500, y + 500, 17, 7) - .5) * 15 + (noise(x + 500, y + 500, 8, 1) - .5) * 8 + (noise(x + 500, y + 500, 4, 2) - .5) * 3, stage]
    }
    for (let Y = 0; Y < made.height; Y++) for (let X = 0; X < made.width; X++) {
      const x = X - PAD, y = Y - PAD, [d, stage] = shore(x, y)
      let k
      if (d < -3.5) k = hex(LAND[stage][noise(x + 500, y + 500, 7, 5) > .64 || rnd(x, y, 3) > .9 ? 1 : 0])
      else if (d < 0) k = [232, 214, 160]
      else if (shore(x, y - 3)[0] < 0) k = hex(LAND[stage][2])
      else if (d < 4) k = [62, 126, 146]
      else if (d < 8) k = [36, 88, 112]
      else k = y % 6 === 0 && rnd(x >> 3, y, 6) > .9 ? [34, 82, 106] : [17, 49, 70]
      im.data.set([...k, 255], (Y * made.width + X) * 4)
    }
    c.putImageData(im, 0, 0)
    c.translate(PAD, PAD)
    let length = 0, last = layout.route[0]
    for (const at of curve(layout.route)) {
      length += Math.hypot(at[0] - last[0], at[1] - last[1]); last = at
      if (length >= 8) { length = 0; if (shore(...at)[0] > 3) box(c, at[0] - 2, at[1], 4, 2, '#ffedb0') }
    }
    layout.isles.forEach(([x, y, rx, ry], i) => [[-.72, -.18], [.74, -.3], [-.5, -.6], [.55, -.62], [-.2, -.8]].forEach(([a, b], j) => {
      const X = x + a * rx, Y = y + b * ry
      if (rnd(i, j, 8) > .42 && shore(X, Y)[0] < -5) tree(c, Math.round(X), Math.round(Y + 4), 8 + Math.floor(rnd(i, j, 9) * 7))
    }))
    return made
  }

  // ---- 안개: 흐르는 무늬 하나와, 섬마다 가장자리 모양(투명도만)
  const tile = () => {
    const made = canvas(TILE, TILE), c = made.getContext('2d'), im = c.createImageData(TILE, TILE)
    const wrap = (x, y, k, s) => {
      const m = TILE / k, a = Math.floor(x / k), b = Math.floor(y / k), u = x / k - a, v = y / k - b
      const q = (i, j) => rnd((a + i) % m, (b + j) % m, s), z = (p, r, t) => p + (r - p) * t * t * (3 - 2 * t)
      return z(z(q(0, 0), q(1, 0), u), z(q(0, 1), q(1, 1), u), v)
    }
    for (let y = 0; y < TILE; y++) for (let x = 0; x < TILE; x++) {
      const n = wrap(x, y, 32, 1) * .5 + wrap(x, y, 16, 2) * .32 + wrap(x, y, 8, 3) * .18
      im.data.set([...(n > .62 ? [247, 250, 251] : n > .55 ? [236, 241, 244] : n > .48 ? [224, 231, 236] : n > .41 ? [211, 220, 226] : n > .34 ? [198, 209, 217] : [186, 198, 207]), 255], (y * TILE + x) * 4)
    }
    c.putImageData(im, 0, 0)
    return made
  }
  const fog = (name) => {
    const all = sizes[name], made = canvas(cols * Math.max(...all.map(([w]) => w)), Math.ceil(all.length / cols) * Math.max(...all.map(([, h]) => h)))
    const c = made.getContext('2d')
    all.forEach(([w, h], i) => {
      const im = c.createImageData(w, h)
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
        const d = Math.hypot((x - w / 2) / (w / 2), (y - h / 2) / (h / 2)) + (noise(x + i * 90, y + 7, 9, 4) - .5) * .42, odd = (x + y) % 2
        const alpha = d < .62 ? 240 : d < .74 ? 212 : d < .84 ? (odd ? 200 : 115) : d < .92 ? (odd ? 115 : 40) : d < .98 ? (odd && y % 2 ? 90 : 0) : 0
        im.data.set([255, 255, 255, alpha], (y * w + x) * 4)
      }
      c.putImageData(im, ...cells[name][i])
    })
    return made
  }

  // ---- 자리마다 아이콘 하나(24칸). 차례는 layout.ts 의 ICONS
  const DRAW = [
    (c) => { disc(c, 11, 12, 9, '#c8371f'); disc(c, 11, 12, 7, '#f6f1e6'); disc(c, 11, 12, 5, '#c8371f'); disc(c, 11, 12, 3, '#f6f1e6'); disc(c, 11, 12, 1, '#c8371f'); line(c, 11, 12, 19, 4, 1, '#2a333c'); box(c, 18, 2, 2, 3, '#f0b93a'); box(c, 19, 4, 3, 2, '#f0b93a') },
    (c) => { box(c, 1, 6, 22, 14, '#2f5f9e'); box(c, 2, 5, 9, 13, '#f8f3e6'); box(c, 13, 5, 9, 13, '#f8f3e6'); box(c, 3, 4, 7, 1, '#f8f3e6'); box(c, 14, 4, 7, 1, '#f8f3e6'); box(c, 11, 6, 2, 13, '#c9bfa6'); [7, 10, 13].forEach((y) => { box(c, 4, y, 5, 1, '#7f8d99'); box(c, 15, y, 5, 1, '#7f8d99') }); box(c, 18, 4, 2, 6, '#c8371f') },
    (c) => { [16, 10, 4].forEach((y) => { box(c, 3, y, 18, 5, '#3d6ea5'); box(c, 3, y, 3, 5, '#6b9bd0'); box(c, 18, y, 3, 5, '#2b5282'); box(c, 5, y + 5, 14, 1, '#2b5282'); box(c, 3, y - 1, 18, 1, '#a9cbec'); box(c, 5, y - 2, 14, 1, '#a9cbec'); box(c, 15, y + 2, 2, 1, '#d8ffd0') }) },
    (c) => { box(c, 10, 1, 3, 21, '#6b4325'); box(c, 10, 1, 1, 21, '#94663c'); box(c, 5, 3, 13, 7, '#f0b93a'); box(c, 18, 4, 2, 5, '#f0b93a'); box(c, 20, 5, 1, 3, '#f0b93a'); box(c, 5, 9, 13, 1, '#b9851c'); box(c, 7, 6, 8, 1, '#6b4325'); box(c, 6, 12, 13, 7, '#f3ead3'); box(c, 4, 13, 2, 5, '#f3ead3'); box(c, 3, 14, 1, 3, '#f3ead3'); box(c, 6, 18, 13, 1, '#b7a988'); box(c, 9, 15, 8, 1, '#6b4325') },
    (c) => { box(c, 8, 1, 8, 2, '#8fa0ab'); box(c, 9, 3, 6, 6, '#dfeef5'); for (let j = 0; j < 13; j++) { const w = Math.min(20, 6 + Math.round(j * 1.25)); box(c, 12 - w / 2, 8 + j, w, 1, j > 5 ? '#2b9a88' : '#dfeef5'); if (j > 5) box(c, 12 - w / 2 + 1, 8 + j, 2, 1, '#73d3c1') } box(c, 13, 16, 2, 2, '#c8f5ea'); box(c, 9, 18, 1, 1, '#c8f5ea'); box(c, 16, 18, 1, 1, '#c8f5ea') },
    (c) => { box(c, 14, 8, 4, 14, '#7d8996'); box(c, 9, 13, 14, 4, '#7d8996'); [[11, 10], [20, 10], [11, 19], [20, 19]].forEach(([x, y]) => box(c, x - 1, y, 3, 2, '#7d8996')); disc(c, 16, 15, 5, '#99a5b0'); disc(c, 16, 15, 2, '#3c4651'); rows(c, 1, 1, [[1, 5], [0, 8], [0, 10], [0, 11], [1, 11], [1, 11], [2, 10], [4, 8], [7, 4]], '#3f9a4f'); rows(c, 1, 1, [[1, 4], [0, 5], [0, 5], [0, 4]], '#72c06f'); line(c, 3, 3, 12, 11, 1, '#d5f0c4') },
    (c) => { const b = (x, y, k, h, d) => { box(c, x, y, 10, 8, k); box(c, x, y, 10, 2, h); box(c, x, y + 7, 10, 1, d); box(c, x + 1, y - 2, 3, 2, h); box(c, x + 6, y - 2, 3, 2, h) }; b(1, 14, '#c9682a', '#eb9450', '#8f4516'); b(12, 14, '#3d6ea5', '#7aa7d8', '#274d78'); b(6, 5, '#d9a52b', '#f7d06b', '#97700f') },
    (c) => { [6, 11, 16].forEach((i) => { box(c, i, 1, 2, 22, '#d9a52b'); box(c, 1, i, 22, 2, '#d9a52b') }); box(c, 4, 4, 16, 16, '#2a333c'); box(c, 4, 4, 16, 1, '#59646f'); box(c, 7, 7, 10, 10, '#6d4a9c'); box(c, 7, 7, 10, 2, '#9a78c9'); box(c, 11, 9, 2, 7, '#fff'); box(c, 9, 11, 6, 2, '#fff') },
    (c) => { box(c, 7, 1, 3, 7, '#aab6c0'); box(c, 14, 1, 3, 7, '#aab6c0'); box(c, 7, 1, 1, 7, '#e6ecf0'); box(c, 14, 1, 1, 7, '#e6ecf0'); box(c, 4, 8, 16, 7, '#e07f2a'); box(c, 4, 8, 16, 2, '#f6ad63'); box(c, 6, 15, 12, 3, '#b85f17'); box(c, 9, 18, 6, 2, '#8f4516'); box(c, 11, 20, 2, 3, '#38434e') },
    (c) => { line(c, 11, 13, 5, 21, 2, '#6b4325'); line(c, 12, 13, 17, 21, 2, '#6b4325'); box(c, 11, 13, 2, 9, '#8d6239'); for (let i = 0; i < 17; i++) box(c, 2 + i, 13 - Math.round(i * .55), 2, i < 6 ? 4 : i < 12 ? 5 : 6, i < 6 ? '#8a5a2b' : i < 12 ? '#d9a52b' : '#f0c55a'); box(c, 18, 2, 3, 8, '#6b4325'); box(c, 20, 3, 1, 6, '#a9dcf5'); box(c, 1, 12, 2, 5, '#38434e') },
    (c) => { box(c, 4, 1, 16, 21, '#5b6874'); box(c, 4, 1, 2, 21, '#8695a2'); [2, 7, 12, 17].forEach((y, i) => { box(c, 6, y, 13, 4, '#222b34'); box(c, 8, y + 1, 5, 1, '#6d7a86'); box(c, 8, y + 2, 5, 1, '#6d7a86'); box(c, 16, y + 1, 2, 2, i === 2 ? '#f0b93a' : '#6fdc7a') }) },
    (c) => { for (let j = 0; j < 20; j++) { const h = j < 2 ? 6 + j * 2 : j < 10 ? 9 : Math.max(1, Math.round(9 - (j - 9) * .85)); box(c, 12 - h, 2 + j, h, 1, '#2f8a6f'); box(c, 12, 2 + j, h, 1, '#1f6551') } box(c, 4, 5, 1, 7, '#7cc7ae'); line(c, 7, 11, 10, 14, 2, '#fff'); line(c, 10, 14, 16, 7, 2, '#fff') },
    // 구조도: 상자 넷과 잇는 선
    (c) => { box(c, 1, 2, 22, 20, '#2f5f9e'); box(c, 1, 2, 22, 1, '#6b9bd0'); box(c, 1, 21, 22, 1, '#21456f'); box(c, 11, 8, 2, 4, '#d5e6f7'); box(c, 5, 11, 14, 2, '#d5e6f7'); box(c, 5, 12, 2, 3, '#d5e6f7'); box(c, 17, 12, 2, 3, '#d5e6f7'); box(c, 11, 12, 2, 3, '#d5e6f7'); box(c, 8, 4, 8, 5, '#f0b93a'); box(c, 8, 4, 8, 1, '#f7d98a'); [3, 9, 15].forEach((x) => { box(c, x, 15, 6, 4, '#f6f1e6'); box(c, x, 18, 6, 1, '#b9c4cf') }) },
    // 할 일 판: 세 줄에 붙인 쪽지
    (c) => { box(c, 1, 2, 22, 18, '#8d6239'); box(c, 2, 3, 20, 16, '#f3ead3'); box(c, 8, 3, 1, 16, '#b7a988'); box(c, 15, 3, 1, 16, '#b7a988'); box(c, 3, 5, 4, 4, '#c8371f'); box(c, 3, 10, 4, 4, '#d9a52b'); box(c, 10, 5, 4, 4, '#3d6ea5'); box(c, 17, 5, 4, 4, '#3f9a4f'); box(c, 17, 10, 4, 4, '#3f9a4f'); box(c, 4, 20, 2, 3, '#6b4325'); box(c, 18, 20, 2, 3, '#6b4325') },
    // 규격 문서: 접힌 모서리의 종이와 자
    (c) => { box(c, 3, 1, 12, 21, '#f8f3e6'); box(c, 15, 5, 4, 17, '#f8f3e6'); for (let j = 0; j < 4; j++) box(c, 15, 1 + j, j + 1, 1, '#c9bfa6'); [6, 9, 12].forEach((y) => box(c, 5, y, 9, 1, '#7f8d99')); box(c, 5, 3, 6, 2, '#6d4a9c'); box(c, 1, 15, 22, 6, '#d9a52b'); box(c, 1, 15, 22, 1, '#f7d06b'); box(c, 1, 20, 22, 1, '#97700f'); for (let i = 0; i < 7; i++) box(c, 3 + i * 3, 16, 1, i % 2 ? 2 : 3, '#5b3a20') },
    // 화면과 받침: 무엇 위에서 도나
    (c) => { box(c, 1, 3, 22, 14, '#5b6874'); box(c, 1, 3, 22, 1, '#8695a2'); box(c, 3, 5, 18, 10, '#222b34'); box(c, 5, 7, 2, 1, '#6fdc7a'); box(c, 7, 8, 2, 1, '#6fdc7a'); box(c, 5, 9, 2, 1, '#6fdc7a'); box(c, 10, 10, 6, 1, '#dfe5e8'); box(c, 10, 17, 4, 3, '#7f8d99'); box(c, 6, 20, 12, 2, '#5b6874') },
    // 구름과 오가는 화살표
    (c) => { disc(c, 8, 9, 5, '#dfeef5'); disc(c, 14, 7, 5, '#dfeef5'); disc(c, 18, 10, 4, '#dfeef5'); box(c, 5, 10, 16, 5, '#dfeef5'); box(c, 5, 14, 16, 1, '#a9cbe0'); box(c, 8, 16, 2, 6, '#3d6ea5'); box(c, 7, 17, 4, 1, '#3d6ea5'); box(c, 15, 16, 2, 6, '#c9682a'); box(c, 14, 20, 4, 1, '#c9682a') },
    // 이름표가 달린 열쇠
    (c) => { disc(c, 7, 7, 5, '#d9a52b'); disc(c, 7, 7, 2, '#6b4325'); line(c, 10, 10, 19, 19, 2, '#d9a52b'); box(c, 17, 14, 3, 2, '#d9a52b'); box(c, 13, 3, 10, 7, '#f8f3e6'); box(c, 15, 5, 6, 1, '#7f8d99'); box(c, 15, 7, 4, 1, '#7f8d99'); box(c, 11, 6, 2, 1, '#8d6239') },
    // 서류를 넣은 폴더
    (c) => { box(c, 1, 5, 9, 4, '#b9851c'); box(c, 1, 7, 22, 14, '#b9851c'); box(c, 4, 4, 15, 8, '#f8f3e6'); box(c, 6, 6, 9, 1, '#7f8d99'); box(c, 6, 8, 7, 1, '#7f8d99'); box(c, 1, 10, 22, 11, '#f0b93a'); box(c, 1, 10, 22, 1, '#f6d27a'); box(c, 9, 15, 6, 2, '#b9851c') },
    // 큰 판에 끼우는 조각
    (c) => { box(c, 1, 3, 14, 18, '#3d6ea5'); box(c, 1, 3, 14, 2, '#6b9bd0'); box(c, 11, 9, 4, 6, '#222b34'); box(c, 13, 10, 5, 4, '#f0b93a'); box(c, 17, 6, 6, 12, '#f0b93a'); box(c, 17, 6, 6, 2, '#f8d987'); box(c, 4, 8, 5, 1, '#d5e6f7'); box(c, 4, 11, 4, 1, '#d5e6f7'); box(c, 4, 14, 5, 1, '#d5e6f7') },
    // 차례를 적은 종이와 나사돌리개
    (c) => { box(c, 2, 2, 13, 20, '#f8f3e6'); [5, 10, 15].forEach((y, i) => { box(c, 4, y, 2, 2, ['#c8371f', '#d9a52b', '#2f8a6f'][i]); box(c, 7, y, 6, 1, '#7f8d99') }); box(c, 18, 2, 4, 9, '#c8371f'); box(c, 18, 2, 1, 9, '#e8705c'); box(c, 19, 11, 2, 9, '#aab6c0'); box(c, 18, 19, 4, 2, '#7f8d99') },
    // 마주 보는 말풍선 둘
    (c) => { box(c, 1, 2, 15, 9, '#dfeef5'); box(c, 4, 11, 3, 3, '#dfeef5'); box(c, 4, 5, 9, 1, '#3d6ea5'); box(c, 4, 7, 6, 1, '#3d6ea5'); box(c, 8, 12, 15, 8, '#2b9a88'); box(c, 17, 20, 3, 3, '#2b9a88'); box(c, 11, 15, 9, 1, '#d8ece2'); box(c, 11, 17, 6, 1, '#d8ece2') },
    // 명령을 치는 검은 창
    (c) => { box(c, 1, 3, 22, 18, '#222b34'); box(c, 1, 3, 22, 3, '#8695a2'); box(c, 3, 4, 1, 1, '#c8371f'); box(c, 5, 4, 1, 1, '#d9a52b'); line(c, 4, 9, 7, 12, 1, '#6fdc7a'); line(c, 7, 12, 4, 15, 1, '#6fdc7a'); box(c, 10, 15, 6, 1, '#6fdc7a'); box(c, 10, 11, 9, 1, '#dfeef5') },
  ]
  const THING = {
    ...Object.fromEntries([['#8d3b2b', '#6b2a1e'], ['#2f5f8a', '#224768'], ['#3d6f4d', '#2c5238'], ['#8a6a24', '#684f19']].map(([top, side], i) => [`book${i}`, (c, x, y) => {
      const d = (i % 2) * 2 - 1
      box(c, x - 9 + d, y - 5, 18, 5, side); box(c, x - 9 + d, y - 5, 18, 2, top); box(c, x - 7 + d, y - 3, 16, 2, '#f2ecdc'); box(c, x - 7 + d, y - 2, 16, 1, '#cfc6b0'); box(c, x - 5 + d, y - 5, 3, 1, '#e8d38a')
    }])),
    flag: (c, x, y) => { box(c, x - 1, y, 5, 1, '#00000035'); box(c, x, y - 20, 2, 21, '#2a333c'); box(c, x, y - 20, 1, 21, '#6d7a86'); rows(c, x, y - 20, [[2, 6], [2, 9], [2, 11], [2, 12], [2, 12], [2, 11], [2, 12], [2, 12], [4, 9], [8, 4]], '#c8371f'); rows(c, x, y - 20, [[2, 6], [2, 9], [2, 11]], '#e65a3e'); rows(c, x, y - 14, [[2, 12], [2, 12], [4, 9], [8, 4]], '#97260f') },
    fence: (c, x, y) => { box(c, x - 8, y - 7, 2, 8, '#38434e'); box(c, x + 6, y - 7, 2, 8, '#38434e'); for (let i = 0; i < 20; i++) box(c, x - 10 + i, y - 7, 1, 4, (i >> 2) % 2 ? '#f4efe4' : '#c8371f'); box(c, x - 10, y - 3, 20, 1, '#00000040') },
    boat: (c, x, y) => { rows(c, x - 13, y - 5, [[0, 26], [1, 24], [2, 22], [4, 18], [6, 14]], '#6b4325'); box(c, x - 13, y - 5, 26, 1, '#a9713f'); box(c, x - 1, y - 24, 1, 19, '#38434e'); for (let j = 0; j < 16; j++) box(c, x + 1, y - 23 + j, 1 + Math.floor(j * .62), 1, j % 5 === 4 ? '#d8d2c4' : '#f6f2e8'); for (let j = 0; j < 11; j++) box(c, x - 3 - Math.floor(j * .55), y - 18 + j, 1 + Math.floor(j * .55), 1, '#e2dccd'); box(c, x - 15, y, 30, 1, '#8fc0d0') },
  }
  const sprites = () => {
    const made = canvas(...SHEET), c = made.getContext('2d')
    DRAW.forEach((one, i) => {
      const flat = canvas(ICON, ICON), g = flat.getContext('2d')
      one(g)
      const { data } = g.getImageData(0, 0, ICON, ICON)
      const on = (x, y) => x >= 0 && y >= 0 && x < ICON && y < ICON && data[(y * ICON + x) * 4 + 3] > 0
      const light = (x, y) => { const at = (y * ICON + x) * 4; return data[at] * .3 + data[at + 1] * .6 + data[at + 2] * .1 }
      const edge = (x, y) => Math.abs(light(x, y) - light(x + 1, y)) > 58 || Math.abs(light(x, y) - light(x, y + 1)) > 58
      for (let y = 0; y < ICON; y++) for (let x = 0; x < ICON; x++) {
        const near = [on(x - 1, y), on(x + 1, y), on(x, y - 1), on(x, y + 1)]
        if (!on(x, y) && near.some(Boolean)) box(c, i * ICON + x, y, 1, 1, '#18212b') // 테두리
        if (on(x, y) && (!near.every(Boolean) || edge(x, y))) box(c, i * ICON + x, ICON + y, 1, 1, '#5d7282') // 안개 속 윤곽
      }
      c.drawImage(flat, i * ICON, 0)
    })
    for (const [name, [x, y, , , ax, ay]] of Object.entries(THINGS)) THING[name](c, x + ax, y + ay)
    return made
  }

  // ---- 조직 서가의 방(#411). 벽, 바닥, 창, 자리마다 다른 물건. 물건은 x 가 가운데, y 가 바닥에 닿는 줄
  const FLOOR = { goal: ['#cdb086', '#c3a67b'], data: ['#c0ab6b', '#b6a162'], method: ['#86b299', '#7ca88f'], build: ['#c69468', '#bc8a5e'], verify: ['#a2adcb', '#98a3c1'], release: ['#93b5b1', '#89aba7'], none: ['#b4bac0', '#a9b0b7'] }
  const FURNITURE = {
    '평가지표·기준선': (c, x, y) => { line(c, x - 2, y - 24, x - 13, y, 2, '#6b4325'); line(c, x, y - 24, x + 11, y, 2, '#6b4325'); [[15, '#c8371f'], [12, '#f6f1e6'], [9, '#c8371f'], [6, '#f6f1e6'], [3, '#c8371f']].forEach(([r, k]) => disc(c, x - 1, y - 20, r, k)); line(c, x, y - 21, x + 9, y - 29, 1, '#2a333c'); box(c, x + 8, y - 31, 3, 3, '#f0b93a') },
    '꼭 알아야 할 개념': (c, x, y) => { box(c, x - 17, y - 38, 34, 22, '#6b4325'); box(c, x - 15, y - 36, 30, 18, '#2f5d4c'); box(c, x - 12, y - 33, 12, 1, '#d8ece2'); box(c, x - 12, y - 30, 18, 1, '#d8ece2'); disc(c, x + 9, y - 30, 3, '#d8ece2'); disc(c, x + 9, y - 30, 2, '#2f5d4c'); box(c, x - 9, y - 12, 18, 12, '#7d5230'); box(c, x - 9, y - 12, 18, 2, '#a5703f'); box(c, x - 10, y - 16, 9, 4, '#f8f3e6'); box(c, x + 1, y - 16, 9, 4, '#f8f3e6'); box(c, x - 1, y - 15, 2, 4, '#c9bfa6') },
    '데이터': (c, x, y) => [[-9, 0, 30], [8, -2, 22]].forEach(([d, e, h]) => { const X = x + d, Y = y + e; box(c, X - 8, Y - h, 16, h, '#3d6ea5'); box(c, X - 8, Y - h, 3, h, '#6b9bd0'); box(c, X + 5, Y - h, 3, h, '#2b5282'); box(c, X - 7, Y, 14, 1, '#2b5282'); box(c, X - 8, Y - h - 1, 16, 1, '#a9cbec'); box(c, X - 6, Y - h - 2, 12, 1, '#a9cbec'); for (let j = 8; j < h; j += 8) { box(c, X - 8, Y - h + j, 16, 1, '#234468'); box(c, X + 1, Y - h + j - 3, 2, 1, '#d8ffd0') } }),
    // 여섯 칸 진행표
    '진행 방법론·표준': (c, x, y) => { box(c, x - 18, y - 34, 36, 24, '#6b4325'); box(c, x - 16, y - 32, 32, 20, '#f6f1e6'); [-10, 1].forEach((d) => box(c, x + d - 1, y - 32, 1, 20, '#c9bfa6')); [[-15, -30, '#f0b93a'], [-15, -24, '#f0b93a'], [-15, -18, '#7fb069'], [-7, -30, '#6b9bd0'], [-7, -24, '#e88a6a'], [4, -30, '#7fb069'], [4, -24, '#7fb069']].forEach(([a, b, k]) => box(c, x + a, y + b, a === -15 ? 4 : 7, 4, k)); box(c, x - 14, y - 10, 2, 10, '#6b4325'); box(c, x + 12, y - 10, 2, 10, '#6b4325') },
    '알고리즘·모델·연구 방법': (c, x, y) => { box(c, x - 19, y - 13, 38, 4, '#dfe5e8'); box(c, x - 19, y - 9, 38, 1, '#8f9ca6'); box(c, x - 17, y - 8, 34, 8, '#7f8d99'); box(c, x - 1, y - 8, 1, 8, '#5b6874'); const f = (X, k, h) => { box(c, X - 1, y - 13 - h, 3, h - 6, '#dfeef5'); for (let j = 0; j < 7; j++) box(c, X - 1 - j * .7, y - 20 + j, 3 + j * 1.4, 1, j > 2 ? k : '#dfeef5') }; f(x - 11, '#2b9a88', 14); f(x + 1, '#e07f2a', 17); box(c, x + 9, y - 24, 2, 11, '#59646f'); box(c, x + 12, y - 26, 4, 13, '#dfeef5'); box(c, x + 12, y - 20, 4, 7, '#8d5bc4') },
    '다른 분야의 같은 원리·비AI 해결책': (c, x, y) => { box(c, x - 15, y - 10, 14, 10, '#b8653a'); box(c, x - 16, y - 12, 16, 3, '#d98955'); box(c, x - 9, y - 26, 2, 15, '#5b3a20'); [[-13, -22, 5], [-4, -25, 6], [-9, -32, 7], [-13, -30, 5]].forEach(([a, b, r], i) => disc(c, x + a, y + b, r, i % 2 ? '#4f9a55' : '#3a7d45')); box(c, x - 11, y - 35, 4, 2, '#86c57f'); const g = (X, Y, r) => { box(c, X - 1, Y - r - 2, 3, r * 2 + 5, '#6d7a86'); box(c, X - r - 2, Y - 1, r * 2 + 5, 3, '#6d7a86'); disc(c, X, Y, r, '#99a5b0'); disc(c, X, Y, 2, '#3c4651') }; g(x + 9, y - 18, 6); g(x + 14, y - 6, 4) },
    '라이브러리': (c, x, y) => { const b = (X, Y, k, h, d) => { box(c, X, Y, 13, 10, k); box(c, X, Y, 13, 2, h); box(c, X, Y + 9, 13, 1, d); box(c, X + 2, Y - 2, 3, 2, h); box(c, X + 8, Y - 2, 3, 2, h) }; b(x - 19, y - 10, '#c9682a', '#eb9450', '#8f4516'); b(x - 5, y - 10, '#3d6ea5', '#7aa7d8', '#274d78'); b(x + 9, y - 10, '#4f8f45', '#86c57f', '#2f5f2a'); b(x - 13, y - 22, '#d9a52b', '#f7d06b', '#97700f'); b(x + 2, y - 22, '#a33a28', '#d96b52', '#6e2114'); b(x - 6, y - 34, '#6d4a9c', '#9a78c9', '#482f6b') },
    '사전학습 모델': (c, x, y) => { box(c, x - 18, y - 12, 36, 4, '#a5703f'); box(c, x - 16, y - 8, 3, 8, '#6b4325'); box(c, x + 13, y - 8, 3, 8, '#6b4325'); box(c, x - 15, y - 37, 30, 22, '#222c36'); box(c, x - 13, y - 35, 26, 18, '#35264d'); box(c, x - 3, y - 15, 6, 3, '#222c36'); box(c, x - 6, y - 31, 12, 10, '#8d6bc0'); box(c, x - 4, y - 29, 8, 6, '#efe6ff'); [-29, -26, -23].forEach((d) => { box(c, x - 10, y + d, 4, 1, '#f0b93a'); box(c, x + 6, y + d, 4, 1, '#f0b93a') }) },
    '스킬·MCP': (c, x, y) => { box(c, x - 18, y - 37, 36, 22, '#caa877'); for (let j = 0; j < 4; j++) for (let i = 0; i < 8; i++) box(c, x - 15 + i * 4, y - 34 + j * 5, 1, 1, '#8d6f45'); box(c, x - 14, y - 34, 3, 10, '#59646f'); box(c, x - 16, y - 35, 7, 3, '#8695a2'); box(c, x - 4, y - 33, 2, 12, '#c8371f'); box(c, x - 5, y - 27, 4, 6, '#8f2a1a'); box(c, x + 5, y - 34, 8, 6, '#e07f2a'); box(c, x + 6, y - 28, 2, 3, '#aab6c0'); box(c, x + 10, y - 28, 2, 3, '#aab6c0'); box(c, x - 19, y - 13, 38, 4, '#8a5a34'); box(c, x - 16, y - 9, 3, 9, '#5b3a20'); box(c, x + 13, y - 9, 3, 9, '#5b3a20'); box(c, x - 8, y - 17, 14, 4, '#38434e'); [-6, -2, 2].forEach((d) => box(c, x + d, y - 16, 2, 2, '#f0b93a')); line(c, x + 6, y - 15, x + 17, y - 9, 1, '#18212b') },
    '비슷한 서비스·선례': (c, x, y) => { line(c, x - 1, y - 19, x - 12, y, 2, '#6b4325'); line(c, x + 1, y - 19, x + 11, y, 2, '#6b4325'); box(c, x - 1, y - 19, 3, 19, '#8d6239'); for (let i = 0; i < 32; i++) box(c, x - 17 + i, y - 19 - Math.round(i * .5), 2, i < 10 ? 5 : i < 21 ? 7 : 9, i < 10 ? '#8a5a2b' : i < 21 ? '#d9a52b' : '#f0c55a'); box(c, x + 14, y - 37, 3, 12, '#6b4325'); box(c, x + 16, y - 36, 1, 10, '#a9dcf5'); box(c, x - 19, y - 20, 3, 7, '#38434e') },
    '인프라': (c, x, y) => [-17, 1].forEach((d, k) => { box(c, x + d, y - 37, 16, 37, '#5b6874'); box(c, x + d, y - 37, 2, 37, '#8695a2'); for (let i = 0; i < 6; i++) { box(c, x + d + 2, y - 35 + i * 6, 13, 5, '#222b34'); box(c, x + d + 4, y - 33 + i * 6, 5, 1, '#6d7a86'); box(c, x + d + 12, y - 33 + i * 6, 2, 1, (i + k) % 4 === 2 ? '#f0b93a' : '#6fdc7a') } }),
    '라이선스·비용·보안': (c, x, y) => { box(c, x - 18, y - 32, 27, 30, '#5b6874'); box(c, x - 18, y - 32, 27, 2, '#8695a2'); box(c, x - 15, y - 29, 21, 24, '#75838f'); disc(c, x - 5, y - 17, 6, '#38434e'); disc(c, x - 5, y - 17, 3, '#c9d0d6'); box(c, x - 15, y - 2, 4, 2, '#222b34'); box(c, x + 3, y - 2, 4, 2, '#222b34'); [0, 3, 6, 9].forEach((j) => { box(c, x + 11, y - 3 - j, 8, 3, '#d9a52b'); box(c, x + 11, y - 3 - j, 8, 1, '#f7d06b') }) },
    // 제도판에 붙인 구조도
    '아키텍처': (c, x, y) => { line(c, x - 14, y - 12, x - 17, y, 2, '#6b4325'); line(c, x + 13, y - 12, x + 16, y, 2, '#6b4325'); box(c, x - 14, y - 7, 28, 1, '#5b3a20'); box(c, x - 19, y - 37, 38, 26, '#8d6239'); box(c, x - 17, y - 35, 34, 22, '#2f5f9e'); box(c, x - 6, y - 33, 12, 6, '#f0b93a'); box(c, x - 1, y - 27, 1, 5, '#d5e6f7'); box(c, x - 12, y - 24, 24, 1, '#d5e6f7'); [-15, -4, 7].forEach((d) => { box(c, x + d + 3, y - 24, 1, 4, '#d5e6f7'); box(c, x + d, y - 20, 8, 5, '#f6f1e6') }); box(c, x - 19, y - 11, 38, 2, '#a9713f') },
    // 벽에 세운 큰 할 일 판과 쪽지
    '일하는 방식': (c, x, y) => { box(c, x - 14, y - 10, 2, 10, '#59646f'); box(c, x + 12, y - 10, 2, 10, '#59646f'); box(c, x - 18, y - 37, 36, 28, '#59646f'); box(c, x - 16, y - 35, 32, 24, '#f6f9fa'); box(c, x - 16, y - 31, 32, 1, '#aab6c0'); [-6, 5].forEach((d) => box(c, x + d, y - 35, 1, 24, '#aab6c0')); [[-14, -29, '#e88a6a'], [-14, -23, '#f0b93a'], [-14, -17, '#e88a6a'], [-3, -29, '#6b9bd0'], [-3, -23, '#6b9bd0'], [8, -29, '#7fb069']].forEach(([a, b, k]) => box(c, x + a, y + b, 6, 4, k)); box(c, x - 6, y - 9, 12, 1, '#c8371f') },
    // 규격 문서를 꽂은 서류장과 자
    '표준과 파일 형식': (c, x, y) => { box(c, x - 18, y - 36, 28, 36, '#8d6239'); [-34, -22, -10].forEach((d, n) => { box(c, x - 16, y + d, 24, 9, '#5b3a20'); ['#6d4a9c', '#f8f3e6', '#3d6ea5', '#f8f3e6', '#3f9a4f', '#d9a52b'].forEach((k, i) => { const h = 6 + (i + n) % 3; box(c, x - 15 + i * 4, y + d + 9 - h, 3, h, k) }) }); line(c, x + 13, y - 32, x + 17, y, 3, '#d9a52b'); for (let i = 1; i < 8; i++) box(c, x + 13 + i * .5, y - 32 + i * 4, 2, 1, '#5b3a20') },
    // 책상 위의 컴퓨터
    '도는 바탕': (c, x, y) => { box(c, x - 18, y - 12, 36, 4, '#a5703f'); box(c, x - 16, y - 8, 3, 8, '#6b4325'); box(c, x + 13, y - 8, 3, 8, '#6b4325'); box(c, x - 14, y - 34, 24, 17, '#5b6874'); box(c, x - 12, y - 32, 20, 13, '#222c36'); box(c, x - 10, y - 30, 3, 1, '#6fdc7a'); box(c, x - 10, y - 27, 7, 1, '#6fdc7a'); box(c, x - 10, y - 24, 5, 1, '#6fdc7a'); box(c, x - 4, y - 17, 4, 5, '#7f8d99'); box(c, x + 12, y - 26, 6, 14, '#38434e'); box(c, x + 14, y - 23, 2, 1, '#f0b93a') },
    // 벽의 구름 그림과 이어진 단자함
    '바깥 서비스': (c, x, y) => { box(c, x - 18, y - 38, 36, 20, '#8d6239'); box(c, x - 16, y - 36, 32, 16, '#a9cbe0'); disc(c, x - 5, y - 28, 4, '#f6f9fa'); disc(c, x + 2, y - 30, 4, '#f6f9fa'); box(c, x - 9, y - 27, 17, 4, '#f6f9fa'); box(c, x - 1, y - 18, 2, 8, '#38434e'); box(c, x - 14, y - 11, 28, 11, '#5b6874'); box(c, x - 14, y - 11, 28, 2, '#8695a2'); [-10, -3, 4].forEach((d, i) => { box(c, x + d, y - 7, 5, 4, '#222b34'); box(c, x + d + 1, y - 2, 2, 1, i === 1 ? '#f0b93a' : '#6fdc7a') }) },
    // 이름표를 단 열쇠 걸이
    '설정과 비밀값의 이름': (c, x, y) => { box(c, x - 18, y - 37, 36, 28, '#8d6239'); box(c, x - 16, y - 35, 32, 24, '#caa877'); [-12, -1, 10].forEach((d, i) => { disc(c, x + d, y - 30, 2, ['#d9a52b', '#aab6c0', '#c9682a'][i]); box(c, x + d, y - 28, 1, 7, ['#d9a52b', '#aab6c0', '#c9682a'][i]); box(c, x + d + 1, y - 23, 2, 1, ['#d9a52b', '#aab6c0', '#c9682a'][i]); box(c, x + d - 4, y - 18, 9, 5, '#f8f3e6'); box(c, x + d - 2, y - 16, 5, 1, '#7f8d99') }); box(c, x - 14, y - 9, 2, 9, '#6b4325'); box(c, x + 12, y - 9, 2, 9, '#6b4325') },
    // 서랍 셋의 서류함과 상자
    '남겨 둘 곳': (c, x, y) => { box(c, x - 18, y - 34, 21, 34, '#7f8d99'); box(c, x - 18, y - 34, 21, 2, '#aab6c0'); [-31, -20, -9].forEach((d) => { box(c, x - 16, y + d, 17, 8, '#5b6874'); box(c, x - 11, y + d + 2, 7, 2, '#f8f3e6'); box(c, x - 10, y + d + 5, 5, 1, '#aab6c0') }); box(c, x + 5, y - 13, 14, 13, '#c98f5f'); box(c, x + 5, y - 13, 14, 2, '#e0b184'); box(c, x + 11, y - 13, 2, 6, '#8d6239') },
    // 큰 기계에 끼우는 노란 상자
    '붙는 프로그램': (c, x, y) => { box(c, x - 18, y - 34, 24, 34, '#3d6ea5'); box(c, x - 18, y - 34, 24, 2, '#6b9bd0'); box(c, x - 14, y - 29, 14, 8, '#222b34'); box(c, x - 12, y - 27, 6, 1, '#6fdc7a'); box(c, x + 1, y - 17, 5, 9, '#222b34'); box(c, x + 4, y - 15, 5, 5, '#d9a52b'); box(c, x + 8, y - 19, 11, 13, '#f0b93a'); box(c, x + 8, y - 19, 11, 2, '#f8d987'); box(c, x + 10, y - 6, 7, 6, '#6b4325') },
    // 차례를 적은 판과 연장통
    '끼워 넣는 법': (c, x, y) => { box(c, x - 18, y - 38, 26, 24, '#8d6239'); box(c, x - 16, y - 36, 22, 20, '#f8f3e6'); [-33, -27, -21].forEach((d, i) => { box(c, x - 14, y + d, 3, 3, ['#c8371f', '#d9a52b', '#2f8a6f'][i]); box(c, x - 9, y + d + 1, 12, 1, '#7f8d99') }); box(c, x - 4, y - 9, 22, 9, '#c8371f'); box(c, x - 4, y - 9, 22, 2, '#e8705c'); box(c, x + 3, y - 13, 8, 2, '#38434e'); box(c, x + 3, y - 13, 1, 4, '#38434e'); box(c, x + 10, y - 13, 1, 4, '#38434e') },
    // 줄로 이은 전화기 둘
    '주고받는 방식': (c, x, y) => { box(c, x - 18, y - 12, 36, 4, '#a5703f'); box(c, x - 16, y - 8, 3, 8, '#6b4325'); box(c, x + 13, y - 8, 3, 8, '#6b4325'); [[-16, '#3d6ea5'], [6, '#2b9a88']].forEach(([d, k]) => { box(c, x + d, y - 19, 11, 7, k); box(c, x + d - 1, y - 23, 13, 3, '#38434e'); box(c, x + d + 3, y - 17, 5, 3, '#dfeef5') }); for (let i = 0; i < 11; i++) box(c, x - 5 + i, y - 16 + Math.round(Math.sin(i * .63) * 2), 1, 1, '#2a333c') },
    // 검은 화면과 자판
    '명령과 선택지': (c, x, y) => { box(c, x - 18, y - 12, 36, 4, '#a5703f'); box(c, x - 16, y - 8, 3, 8, '#6b4325'); box(c, x + 13, y - 8, 3, 8, '#6b4325'); box(c, x - 14, y - 36, 28, 21, '#8695a2'); box(c, x - 12, y - 34, 24, 17, '#222b34'); line(c, x - 10, y - 31, x - 7, y - 28, 1, '#6fdc7a'); line(c, x - 7, y - 28, x - 10, y - 25, 1, '#6fdc7a'); box(c, x - 4, y - 25, 6, 1, '#6fdc7a'); box(c, x - 4, y - 29, 12, 1, '#dfeef5'); box(c, x - 11, y - 14, 22, 2, '#dfe5e8') },
  }
  const office = () => {
    const [w, h] = rooms.size, made = canvas(...rooms.sheet), c = made.getContext('2d'), WALL = 46
    rooms.slots.forEach(([slot, stage], i) => {
      c.save()
      c.translate(i * w, 0)
      c.beginPath(); c.rect(0, 0, w, h); c.clip() // 옆 방으로 넘어가지 않게
      const floor = FLOOR[stage]
      box(c, 0, 0, w, h, '#222c36')
      for (let y = 0; y < h - 2; y += 6) for (let x = 0; x < w - 2; x += 12) box(c, 1 + x, 1 + y, Math.min(12, w - 2 - x), Math.min(6, h - 2 - y), floor[(x / 12 + y / 6) % 2])
      box(c, 1, 1, w - 2, WALL, '#e6e1d6'); box(c, 1, WALL - 2, w - 2, 3, '#b9b2a3'); box(c, 1, WALL + 1, w - 2, 3, '#00000028')
      box(c, 44, 21, 20, 16, '#b9b2a3'); box(c, 45, 22, 18, 14, '#a9cbe0'); box(c, 53, 22, 1, 14, '#b9b2a3'); box(c, 45, 28, 18, 1, '#b9b2a3'); box(c, 46, 23, 4, 1, '#e3f1fa')
      box(c, 7, 17, 28, 27, '#38434e'); box(c, 8, 18, 26, 25, '#fbf6ea') // 아이콘을 거는 액자
      FURNITURE[slot]?.(c, 22, 82)
      c.restore()
    })
    return made
  }
  const people = () => {
    const made = canvas(...rooms.thingsSheet), c = made.getContext('2d')
    // 책상 앞에 앉은 사람의 뒷모습. 얼굴 없음
    ;[['#2f5f9e', '#234878'], ['#c2701f', '#94531a'], ['#6d4a9c', '#523676']].forEach(([k, d], i) => {
      const [X] = rooms.things[`man${i}`], x = X + 10, y = 27
      box(c, x - 9, y, 18, 2, '#00000030'); box(c, x - 1, y - 4, 2, 5, '#2a333c'); box(c, x - 6, y + 1, 12, 1, '#2a333c')
      rows(c, x - 9, y - 15, [[4, 10], [2, 14], [1, 16], [0, 18], [0, 18], [0, 18], [0, 18], [1, 16], [1, 16]], k); box(c, x + 4, y - 13, 4, 7, d)
      box(c, x - 7, y - 10, 14, 8, '#38434e'); box(c, x - 7, y - 10, 14, 1, '#59646f'); box(c, x - 2, y - 17, 4, 3, '#c99a72')
      rows(c, x - 5, y - 26, [[2, 6], [1, 8], [0, 10], [0, 10], [0, 10], [0, 10], [0, 10], [1, 8], [2, 6]], '#33261d'); rows(c, x - 5, y - 26, [[2, 4], [1, 4], [0, 3]], '#52402f')
      box(c, x - 6, y - 21, 1, 3, '#c99a72'); box(c, x + 5, y - 21, 1, 3, '#c99a72')
    })
    const x = rooms.things.lock[0] + 9, y = 17
    box(c, x - 5, y - 16, 10, 2, '#c9d0d6'); box(c, x - 6, y - 15, 2, 7, '#c9d0d6'); box(c, x + 4, y - 15, 2, 7, '#98a4ae'); box(c, x - 8, y - 8, 16, 12, '#d6a53a'); box(c, x - 8, y - 8, 16, 2, '#f0c865'); box(c, x - 8, y + 2, 16, 2, '#a87c22'); box(c, x - 1, y - 5, 3, 3, '#2a333c'); box(c, x, y - 2, 1, 4, '#2a333c')
    return made
  }

  return Object.fromEntries(Object.entries({
    ...Object.fromEntries(Object.entries(layouts).flatMap(([name, layout]) => [[`sea-${name}`, sea(layout)], [`fog-${name}`, fog(name)]])), 'fog-tile': tile(), sprites: sprites(), rooms: office(), 'room-things': people(),
  }).map(([name, made]) => {
    const { width, height } = made, { data } = made.getContext('2d').getImageData(0, 0, width, height)
    let text = ''
    for (let i = 0; i < data.length; i += 32768) text += String.fromCharCode(...data.subarray(i, i + 32768))
    return [name, { width, height, pixels: btoa(text) }]
  }))
}

/** 색이 몇 안 되는 도트라 색 목록과 번호로 적는다. 브라우저가 만드는 PNG(점마다 4바이트)보다 훨씬 작고 점은 똑같다 */
function png({ width, height, pixels }) {
  const data = Buffer.from(pixels, 'base64'), colors = new Map(), at = new Uint8Array(width * height)
  for (let i = 0; i < at.length; i++) {
    const color = data[i * 4 + 3] ? data.readUInt32BE(i * 4) : 0
    if (!colors.has(color)) colors.set(color, colors.size)
    at[i] = colors.get(color)
  }
  if (colors.size > 256) throw new Error(`색이 ${colors.size}가지라 번호로 적을 수 없음`)
  const bits = [1, 2, 4, 8].find((n) => colors.size <= 2 ** n), row = Math.ceil(width * bits / 8) + 1, body = Buffer.alloc(row * height)
  at.forEach((color, i) => { const x = i % width * bits; body[Math.floor(i / width) * row + 1 + (x >> 3)] |= color << (8 - bits - (x & 7)) })
  const all = [...colors.keys()], head = Buffer.alloc(13)
  head.writeUInt32BE(width, 0); head.writeUInt32BE(height, 4); head.set([bits, 3, 0, 0, 0], 8)
  const part = (type, content) => {
    const inside = Buffer.concat([Buffer.from(type), content]), size = Buffer.alloc(4), sum = Buffer.alloc(4)
    size.writeUInt32BE(content.length); sum.writeUInt32BE(crc32(inside))
    return Buffer.concat([size, inside, sum])
  }
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), part('IHDR', head), part('PLTE', Buffer.from(all.flatMap((c) => [c >>> 24, c >>> 16 & 255, c >>> 8 & 255]))),
    part('tRNS', Buffer.from(all.map((c) => c & 255))), part('IDAT', deflateSync(body, { level: 9 })), part('IEND', Buffer.alloc(0))])
}

const layouts = LAYOUTS
const each = (f) => Object.fromEntries(Object.entries(layouts).map(([name, layout]) => [name, layout.isles.map((isle, i) => f(layout, isle, i))]))
const browser = await chromium.launch()
const page = await browser.newPage()
const made = await page.evaluate(draw, {
  layouts, cells: each((layout, _, i) => fogCell(layout, i)), sizes: each((_, isle) => fogSize(isle)), cols: FOG_COLS, PAD, TILE, ICON, SHEET, THINGS, rndSource: rnd.toString(),
  rooms: { size: ROOM, sheet: ROOM_SHEET, things: ROOM_THINGS, thingsSheet: ROOM_THINGS_SHEET, slots: [...ICONS.map((slot) => [slot, STAGE_BY_SLOT[slot]]), ['', 'none']] },
})
await browser.close()
for (const [name, body] of Object.entries(made)) {
  const file = png(body)
  writeFileSync(new URL(`${name}.png`, out), file)
  console.log(`${name}.png ${(file.length / 1024).toFixed(1)}KB`)
}
