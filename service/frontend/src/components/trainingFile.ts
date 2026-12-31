/** 올리기 요청 하나(contracts/openapi.yaml 의 POST /ops/training/uploads). line_offset: 서버가 줄 번호를 파일의 것으로 말하게 앞에 있던 줄 수를 알린다. */
export interface UploadBody { file_name: string; text: string; line_offset: number; upload_key: string; part: number; parts: number }

export class TooLongLine extends Error {}

const bytes = (text: string) => new TextEncoder().encode(text).length
/** 글이 JSON 안에서 차지하는 크기. 따옴표와 역슬래시와 줄바꿈은 적을 때 늘어난다 */
const cost = (text: string) => bytes(JSON.stringify(text)) - 2
/** 실제로 보내는 요청 본문의 크기. openapi-fetch 도 JSON.stringify 로 적는다 */
export const requestBytes = (body: UploadBody) => bytes(JSON.stringify(body))

/** 파일을 '줄'(따옴표 안의 줄바꿈은 같은 줄)로 끊는다. CSV 의 목적 글은 한 칸에 세 줄이다. */
function records(text: string, quoted: boolean): string[] {
  const out: string[] = []
  let from = 0
  let inside = false
  for (let at = 0; at < text.length; at += 1) {
    if (quoted && text[at] === '"') inside = !inside
    if (text[at] === '\n' && !inside) {
      out.push(text.slice(from, at + 1))
      from = at + 1
    }
  }
  if (from < text.length) out.push(text.slice(from))
  return out
}

const linesIn = (text: string) => text.split('\n').length - 1

/** 웹 입구가 한 번에 1MB 까지만 받아 나눠 보낸다. 크기는 요청 JSON 전체로 센다. CSV 는 조각마다 칸 이름을 다시 붙인다. */
export function uploads(file_name: string, raw: string, limit: number, upload_key: string): UploadBody[] {
  const text = raw.replace(/^\ufeff/, '')
  const whole = { file_name, text, line_offset: 0, upload_key, part: 1, parts: 1 }
  if (requestBytes(whole) <= limit) return [whole]
  const csv = !file_name.toLowerCase().endsWith('.jsonl')
  const all = records(text, csv)
  const head = csv ? (all.shift() ?? '') : ''
  // 숫자 칸은 가장 길 때로 잡는다
  const empty = requestBytes({ ...whole, text: '', line_offset: 999_999_999, part: 9999, parts: 9999 }) + cost(head)
  const out: { text: string; line_offset: number }[] = []
  let seen = linesIn(head)
  let body = ''
  let start = seen
  let size = empty
  const push = () => { if (body) out.push({ text: head + body, line_offset: start - linesIn(head) }) }
  for (const each of all) {
    const more = cost(each)
    if (empty + more > limit) throw new TooLongLine(`${seen + 1}번째 줄이 너무 깁니다. 따옴표가 맞는지 확인해 주세요.`)
    if (size + more > limit) {
      push()
      body = ''
      size = empty
      start = seen
    }
    body += each
    size += more
    seen += linesIn(each)
  }
  push()
  return out.map((each, n) => ({ ...whole, ...each, part: n + 1, parts: out.length }))
}
