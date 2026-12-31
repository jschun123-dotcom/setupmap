const format = new Intl.DateTimeFormat('ko-KR', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Seoul' })

const days = new Intl.DateTimeFormat('ko-KR', { year: 'numeric', month: 'long', day: 'numeric', timeZone: 'Asia/Seoul' })

/** 날짜만. */
export function day(value: string): string {
  const time = new Date(value)
  return Number.isNaN(time.getTime()) ? value : days.format(time)
}

/** 서버 시각(UTC)을 한국 시각으로. 읽을 수 없는 값은 받은 그대로 둔다. */
export function dateTime(value: string): string {
  const time = new Date(value)
  return Number.isNaN(time.getTime()) ? value : format.format(time)
}
