import { useQuery } from '@tanstack/react-query'
import { api, call } from '../../api/client'
import CaseFrame, { caseKey, useCaseId } from '../../components/cases'
import MethodCompare from '../../components/MethodCompare'

/** 조사 때 언어 모델이 이 구상에 맞춰 적은 틀(FR-023). 추천은 위의 단계들이 하고, 이것은 참고로 접어 둔다. */
function Suggested({ id }: { id: number }) {
  const method = useQuery({
    queryKey: [...caseKey(id), 'method'], retry: false,
    queryFn: () => call(api.GET('/cases/{case_id}/method-template', { params: { path: { case_id: id } } })),
  })
  const data = method.data
  if (!data) return null
  return (
    <details>
      <summary>조사 때 모델이 이 구상에 맞춰 적은 틀</summary>
      <p>{data.method_name} · 명세와 설계 {data.spec_weight} · 검증 {data.verify_weight}</p>
      <div className="scroll">
        <table className="plain" aria-label="모델이 적은 틀">
          <thead><tr><th scope="col">칸</th><th scope="col">지시문</th><th scope="col">기록 칸</th><th scope="col">검사</th><th scope="col">측정</th></tr></thead>
          <tbody>
            {data.cells.map((cell, index) => (
              <tr key={index}><th scope="row">{cell.cell_name}</th><td>{cell.instruction}</td><td>{cell.record_field}</td><td>{cell.check_rule}</td><td>{cell.measure}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  )
}

/** 단계마다 방법론 하나씩과 따라 할 틀(FR-023, 결정 067·083). */
export default function Method() {
  const id = useCaseId()
  return <CaseFrame title="일하는 방법">{() => <><MethodCompare id={id} /><Suggested id={id} /></>}</CaseFrame>
}
