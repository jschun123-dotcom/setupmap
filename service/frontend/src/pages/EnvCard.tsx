import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useRef, useState, type FormEvent } from 'react'
import { api, call } from '../api/client'
import ActionButton from '../components/ActionButton'
import { envCardKey, useEnvCard, type EnvCard as Card } from '../components/envCard'
import { GUEST_WHY, useGuest } from '../components/guestMode'
import Loaded, { ErrorNote } from '../components/Loaded'
import { fromFolder, fromList, ready, type Folder, type Found } from '../components/toolFiles'
import { ONLY_LOOK, useTour } from '../components/tourMode'

const FIELDS: { key: keyof Card; label: string; example: string; max: number }[] = [
  { key: 'language', label: '언어', example: '예: Python 3.12', max: 100 },
  { key: 'framework', label: '프레임워크', example: '예: FastAPI, PyTorch', max: 200 },
  { key: 'dependencies', label: '쓰는 도구', example: '예: astropy, numpy, rasterio', max: 2000 },
]
const FEW = 12

type Values = Record<keyof Card, string>
const valuesOf = (card: Partial<Card> | null | undefined): Values => ({ language: card?.language ?? '', framework: card?.framework ?? '', dependencies: card?.dependencies ?? '' })
const cardOf = (values: Values): Card => ({ language: values.language.trim(), framework: values.framework.trim() || null, dependencies: values.dependencies.trim() || null })

/** 알아낸 것. from 은 읽은 자리, kept 는 보내지 않은 자리(둘 다 이 화면에만 있다) */
interface Learned { values: Values; from: string[]; kept: string[]; broken: string[]; nothing: boolean }

/** 도구 이름을 하나씩. 많으면 앞의 것만 보이고 나머지는 펴서 본다. */
function Names({ text }: { text: string }) {
  const all = text.split(',').map((each) => each.trim()).filter(Boolean)
  const list = (names: string[]) => <ul className="names">{names.map((name) => <li key={name}>{name}</li>)}</ul>
  if (all.length <= FEW + 2) return list(all)
  return <>{list(all.slice(0, FEW))}<details><summary>그 밖에 {all.length - FEW}개</summary>{list(all.slice(FEW))}</details></>
}

function Shown({ values }: { values: Values }) {
  return (
    <dl className="tools">
      {FIELDS.map(({ key, label }) => <div key={key}><dt>{label}</dt><dd>{values[key] ? <Names text={values[key]} /> : <span className="hint">알아내지 못했습니다</span>}</dd></div>)}
    </dl>
  )
}

/** 폴더나 GitHub 주소에서 알아보기. 도구 목록 파일은 브라우저 안에서 골라내고(toolFiles.ts), 그것만 보낸다. */
function Finder({ card, again, onLearned, onWrite }: { card: Card | null; again: boolean; onLearned: (learned: Learned) => void; onWrite: () => void }) {
  const input = useRef<HTMLInputElement>(null)
  const [url, setUrl] = useState('')
  const [none, setNone] = useState<string[]>()
  const learn = useMutation({
    mutationFn: async (from: { url: string } | { found: Found[] }) => {
      setNone(undefined)
      const files = 'found' in from ? await ready(from.found) : null
      if (files && !files.send.length) return { files, got: null }
      return { files, got: await call(api.POST('/env-card/suggest', { body: files ? { files: files.send } : { url: (from as { url: string }).url } })) }
    },
    onSuccess: ({ files, got }) => {
      if (!got) return setNone(files?.kept ?? [])
      const before = valuesOf(card)
      onLearned({
        // 읽지 못한 칸은 적어 둔 것을 지우지 않는다
        values: { language: got.language ?? before.language, framework: got.framework ?? before.framework, dependencies: got.dependencies ?? before.dependencies },
        from: files?.paths.filter((path) => !got.broken.includes(path.split('/').at(-1)!)) ?? got.read, kept: files?.kept ?? [], broken: got.broken,
        nothing: !got.language && !got.framework && !got.dependencies,
      })
    },
  })
  const pick = async () => {
    const open = (window as { showDirectoryPicker?: () => Promise<Folder> }).showDirectoryPicker
    if (!open) return input.current?.click()
    let folder
    try {
      folder = await open()
    } catch {
      return // 고르지 않고 닫음
    }
    learn.mutate({ found: await fromFolder(folder).catch(() => []) })
  }
  return (
    <section className="panel finder" aria-label="내 도구 알아보기">
      <h2>{again ? '다시 알아보기' : '프로젝트 폴더를 골라 주세요'}</h2>
      <p>만들던 폴더를 고르면 어떤 언어와 도구를 쓰는지 알아봅니다.</p>
      <div className="acts">
        <ActionButton className="btn go" onClick={() => { if (!learn.isPending) void pick() }}>폴더 고르기</ActionButton>
        {!again && <button type="button" className="btn quiet" onClick={onWrite}>직접 적기</button>}
      </div>
      <input ref={input} type="file" hidden aria-label="프로젝트 폴더" {...{ webkitdirectory: '' }} onChange={(event) => { const found = fromList(event.target.files ?? []); event.target.value = ''; learn.mutate({ found }) }} />
      <p className="hint">도구 이름이 적힌 파일(<code>pyproject.toml</code>, <code>requirements.txt</code>, <code>package.json</code> 등)만 이 브라우저가 골라 읽습니다. 다른 파일은 보내지 않고, 비밀번호나 열쇠가 든 파일은 이름도 보내지 않습니다. 브라우저가 폴더의 파일을 올릴지 물어도 보내는 것은 같습니다.</p>
      <details>
        <summary>GitHub 주소로 알아보기</summary>
        <form className="acts" onSubmit={(event) => { event.preventDefault(); if (url.trim() && !learn.isPending) learn.mutate({ url: url.trim() }) }}>
          <input type="text" inputMode="url" maxLength={2000} aria-label="GitHub 공개 저장소 주소" placeholder="https://github.com/이름/저장소" value={url} onChange={(event) => setUrl(event.target.value)} />
          <button type="submit" className="btn">알아보기</button>
        </form>
      </details>
      <div role="status">
        {learn.isPending && <p>읽는 중입니다.</p>}
        {none && <p>이 폴더에서 도구 이름이 적힌 파일을 찾지 못했습니다. 프로젝트의 맨 위 폴더를 고르거나 직접 적어 주세요.</p>}
        {!!none?.length && <p>보내지 않은 파일: {none.join(', ')}</p>}
      </div>
      <ErrorNote error={learn.error} />
    </section>
  )
}

/** 직접 고치는 칸. 저장 단추는 잠그지 않고, 모자란 것은 눌렀을 때 말로 알린다. */
function Fields({ start, onSave, onCancel, saving, error }: { start: Values; onSave: (card: Card) => void; onCancel: () => void; saving: boolean; error: unknown }) {
  const [values, setValues] = useState(start)
  const [nudge, setNudge] = useState(false)
  const first = useRef<HTMLInputElement>(null)
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (saving) return
    const card = cardOf(values)
    setNudge(!card.language)
    if (card.language) onSave(card)
    else first.current?.focus()
  }
  return (
    <form className="panel" aria-label="내 도구 고치기" onSubmit={submit}>
      {FIELDS.map(({ key, label, example, max }) => (
        <div key={key}>
          <label className="f" htmlFor={key}>{label}</label>
          <input id={key} ref={key === 'language' ? first : undefined} type="text" maxLength={max} aria-describedby={`${key}-hint`} value={values[key]} onChange={(event) => setValues({ ...values, [key]: event.target.value })} />
          {key === 'language' && nudge && !values.language.trim() && <p className="error" role="alert">어떤 언어를 쓰는지 적어 주세요</p>}
          <p className="hint" id={`${key}-hint`}>{example}</p>
        </div>
      ))}
      <ErrorNote error={error} />
      <div className="acts">
        <button type="submit" className="btn go">저장</button>
        <button type="button" className="btn quiet" onClick={onCancel}>그만두기</button>
        <span role="status">{saving && '저장하는 중입니다.'}</span>
      </div>
    </form>
  )
}

function Tools({ card }: { card: Card | null }) {
  const client = useQueryClient()
  const tour = useTour()
  const guest = useGuest()
  const [learned, setLearned] = useState<Learned>()
  const [editing, setEditing] = useState<Values>()
  const save = useMutation({
    mutationFn: (body: Card) => call<unknown>(api.PUT('/env-card', { body })),
    onSuccess: (_, body) => {
      client.setQueryData(envCardKey, body)
      setLearned(undefined)
      setEditing(undefined)
    },
  })
  const edit = (values: Values) => { save.reset(); setEditing(values) }

  if (tour || guest) {
    return (
      <>
        <p role="note">{tour ? ONLY_LOOK : GUEST_WHY.card}.</p>
        {card && <section className="panel" aria-label="지금 내 도구"><Shown values={valuesOf(card)} /></section>}
      </>
    )
  }
  if (editing) return <Fields start={editing} onSave={(body) => save.mutate(body)} onCancel={() => setEditing(undefined)} saving={save.isPending} error={save.error} />
  if (learned) {
    const { values, from, kept, broken, nothing } = learned
    return (
      <section className="panel" aria-label="알아낸 내 도구">
        <h2>{nothing ? '알아내지 못했습니다' : '이렇게 알아봤어요'}</h2>
        {nothing ? <p>파일은 있지만 언어와 도구 이름이 적혀 있지 않습니다. 직접 적어 주세요.</p> : <Shown values={values} />}
        {from.length > 0 && <p className="hint">읽은 파일: {from.join(', ')}</p>}
        {kept.length > 0 && <p className="hint">보내지 않은 파일: {kept.join(', ')}</p>}
        {broken.length > 0 && <p className="hint">모양이 틀려 읽지 못한 파일: {broken.join(', ')}</p>}
        <ErrorNote error={save.error} />
        <div className="acts">
          {!nothing && values.language && <button type="button" className="btn go" onClick={() => { if (!save.isPending) save.mutate(cardOf(values)) }}>맞아요</button>}
          <button type="button" className="btn" onClick={() => edit(values)}>{nothing || !values.language ? '직접 적기' : '고치기'}</button>
          <button type="button" className="btn quiet" onClick={() => setLearned(undefined)}>다른 폴더 고르기</button>
          <span role="status">{save.isPending && '저장하는 중입니다.'}</span>
        </div>
      </section>
    )
  }
  return (
    <>
      {card && (
        <section className="panel" aria-label="지금 내 도구">
          <div role="status">{save.isSuccess && <p><b>저장했습니다.</b> 다음에 만드는 셋업부터 여기에 맞춥니다.</p>}</div>
          <Shown values={valuesOf(card)} />
          <button type="button" className="btn" onClick={() => edit(valuesOf(card))}>고치기</button>
        </section>
      )}
      <Finder card={card} again={card !== null} onLearned={(next) => { save.reset(); setLearned(next) }} onWrite={() => edit(valuesOf(card))} />
    </>
  )
}

/** 내 도구(옛 이름 내 환경 카드, FR-060, 결정 076). 알아낸 것을 먼저 보이고, 셋업을 구성할 때 지킬 조건으로 쓴다. */
export default function EnvCard() {
  const card = useEnvCard()
  return (
    <section>
      <h1>내 도구</h1>
      <p className="lead">쓰던 언어와 도구를 알면 거기에 맞는 것으로 셋업을 만듭니다.<br /><b>안 적어도 조사됩니다.</b></p>
      <Loaded query={card}>{(data) => <Tools card={data} />}</Loaded>
    </section>
  )
}
