import { useEffect, useRef, useState } from 'react'
import { Image as ImageIcon, RefreshCw } from 'lucide-react'
import { type Message, dateTime, query, request } from './api'
import { useResource } from './hooks'
import { Empty, ErrorState, Loading } from './ui'

interface Page { messages: Message[]; next_before: string | null }

function StoredMedia({ id, video = false }: { id: string; video?: boolean }) {
  const [url, setUrl] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    if (!attempt) return
    const controller = new AbortController()
    let objectUrl = ''
    setBusy(true); setError('')
    request<Blob>('/api/dashboard/message-media/' + encodeURIComponent(id), { signal: controller.signal })
      .then(blob => {
        if (controller.signal.aborted) return
        objectUrl = URL.createObjectURL(blob); setUrl(objectUrl)
      }).catch(e => { if (!controller.signal.aborted) setError(e.message) })
      .finally(() => { if (!controller.signal.aborted) setBusy(false) })
    return () => { controller.abort(); if (objectUrl) URL.revokeObjectURL(objectUrl) }
  }, [id, attempt])
  if (url && video) return <video className="message-image" controls playsInline preload="metadata" src={url}/>
  if (url) return <div><img className="message-image" src={url} alt="사용자가 보낸 이미지"/>
    <a href={url} download={'line-image-' + id}>이미지 다운로드</a></div>
  return <div><button disabled={busy} onClick={() => setAttempt(n => n + 1)}>
    <ImageIcon size={15}/> {busy ? '불러오는 중' : video ? '동영상 재생' : '이미지 보기'}</button>{error && <p className="error">{error}</p>}</div>
}
const types: Record<string, string> = { video: '동영상', audio: '음성', sticker: '스티커', location: '위치', file: '파일' }
function MessageItem({ message: m }: { message: Message }) {
  return <article className="message-item">
    <div className="message-meta"><span className="chip">{m.is_main ? '본방' : m.chat_id}</span><time>{dateTime(m.created_at)}</time></div>
    {m.unsent_at && <div className="deleted-label">삭제 · {dateTime(m.unsent_at)}</div>}
    {m.message_type === 'text' ? <p className="message-text">{m.message_text}</p>
      : (m.message_type === 'image' || m.message_type === 'video') ? m.media_status === 'ready' ? <StoredMedia id={m.id} video={m.message_type === 'video'}/>
        : <p className="muted">{['pending', 'processing'].includes(m.media_status || '') ? (m.message_type === 'video' ? '동영상 저장 중' : '이미지 저장 중') : (m.message_type === 'video' ? '동영상 저장 불가' : '이미지 저장 불가')}</p>
      : <p className="muted">[{types[m.message_type] || m.message_type}]</p>}
  </article>
}
function Stream({ uid, scope, state, revision }: { uid: string; scope: string; state: string; revision: number }) {
  const path = 'user/messages' + query({ user_id: uid, scope, state })
  const first = useResource<Page>(path, revision)
  const [extra, setExtra] = useState<Message[]>([])
  const [cursor, setCursor] = useState<string | null | undefined>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const pending = useRef<AbortController | null>(null)
  useEffect(() => () => pending.current?.abort(), [])
  async function more() {
    const before = cursor === undefined ? first.data?.next_before : cursor
    if (!before) return
    pending.current?.abort()
    const controller = new AbortController()
    pending.current = controller
    setBusy(true); setError('')
    try {
      const page = await request<Page>('user/messages' + query({ user_id: uid, scope, state, before }), { signal: controller.signal })
      setExtra(v => [...v, ...page.messages]); setCursor(page.next_before)
    } catch (e) { if (!controller.signal.aborted) setError((e as Error).message) }
    finally { if (!controller.signal.aborted) setBusy(false) }
  }
  if (first.loading) return <Loading/>
  if (first.error) return <ErrorState message={first.error}/>
  const messages = [...(first.data?.messages || []), ...extra]
  const next = cursor === undefined ? first.data?.next_before : cursor
  return <>
    {!messages.length && <Empty>{state === 'deleted' ? '삭제된 기록이 없습니다.' : '보존된 채팅이 없습니다.'}</Empty>}
    <div>{messages.map(m => <MessageItem key={m.id} message={m}/>)}</div>
    {error && <ErrorState message={error}/>}
    {next && <button className="wide" disabled={busy} onClick={more}>{busy ? '불러오는 중' : '이전 기록 더 보기'}</button>}
  </>
}
export function ChatHistory({ uid }: { uid: string }) {
  const [state, setState] = useState('normal')
  const [scope, setScope] = useState('all')
  const [revision, setRevision] = useState(0)
  return <>
    <div className="toolbar spread">
      <div className="segmented" role="group" aria-label="기록 종류">
        <button aria-pressed={state === 'normal'} onClick={() => setState('normal')}>일반 기록</button>
        <button aria-pressed={state === 'deleted'} onClick={() => setState('deleted')}>삭제된 기록</button>
      </div>
      <div className="toolbar"><select aria-label="대화방 범위" value={scope} onChange={e => setScope(e.target.value)}>
        <option value="all">전체 대화방</option><option value="main">본방만</option>
      </select><button aria-label="기록 새로고침" onClick={() => setRevision(n => n + 1)}><RefreshCw size={16}/></button></div>
    </div>
    <Stream key={[uid, scope, state, revision].join(':')} uid={uid} scope={scope} state={state} revision={revision}/>
  </>
}
