/** 처음부터 들어 있는 예시 자료의 번호인가. 서버(auth/tour.py is_example)와 같은 범위다. */
export const isExample = (id: number | undefined) => id !== undefined && id > 900000000 && id < 910000000

const MARK = '[연습용] ' // 서버(m02_cases/service.py PRACTICE)가 언어 모델 없이 만든 조사 이름 앞에 붙인다
/** 조사 이름에서 표시를 떼고, 준비 중인 답인지를 따로 준다. */
export const readTitle = (title: string | undefined) =>
  title?.startsWith(MARK) ? { name: title.slice(MARK.length), practice: true } : { name: title ?? '', practice: false }
