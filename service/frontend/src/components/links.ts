/** 조사에서 모은 주소는 바깥 글이다. http(s) 만 링크로 만든다(javascript: 같은 주소는 글로만 보인다). */
export function webUrl(value: string | null | undefined): string | undefined {
  if (!value) return undefined
  try {
    const url = new URL(value)
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : undefined
  } catch {
    return undefined
  }
}
