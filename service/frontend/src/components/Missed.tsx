import type { components } from '../api/schema'

/** 조사가 놓쳤을 정도(이슈 #446). 후보 하나의 확신과 다른 수라는 말을 접지 않고 붙인다. */
export default function Missed({ of }: { of: components['schemas']['Proof']['missed'] }) {
  if (!of) return null
  return (
    <section aria-label="조사가 놓쳤을 정도">
      <h3>조사가 놓쳤을 정도</h3>
      <p><b>{of.line}</b></p>
      <p className="hint">{of.note}</p>
    </section>
  )
}
