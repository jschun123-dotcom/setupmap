import { useState } from 'react'

/** 붙여 넣을 줄 하나와 복사 단추. */
export default function CopyLine({ name, text, button = '복사' }: { name: string; text: string; button?: string }) {
  const [copied, setCopied] = useState<boolean>()
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }
  return (
    <div className="cmd">
      <div className="acts">
        <b>{name}</b>
        <button type="button" className="btn small" aria-label={button === '복사' ? `${name} 줄 복사` : undefined} onClick={copy}>{button}</button>
        {copied !== undefined && <span className="hint" role="status">{copied ? '복사했습니다.' : '복사하지 못했습니다. 글자를 골라 직접 복사해 주세요.'}</span>}
      </div>
      <pre className="told" tabIndex={0} aria-label={`${name} 줄`}>{text}</pre>
    </div>
  )
}
