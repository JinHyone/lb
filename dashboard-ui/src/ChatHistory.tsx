import { useEffect, useMemo, useRef, useState } from 'react'
import { Search, RefreshCw, Image as ImageIcon, Video, FileText, ChevronLeft, ChevronRight, Download, X, Copy, RotateCcw, SlidersHorizontal } from 'lucide-react'
import { type Message, dateTime, query, request } from './api'
import { useResource } from './hooks'
import { Empty, ErrorState, Loading } from './ui'

interface Page { messages: Message[]; next_before: string | null }
interface Room { chat_id: string; chat_name: string | null; is_main: boolean }
type Filters = { q: string; state: string; room_id: string; kind: string; start: string; end: string }
const initial: Filters = { q:'', state:'normal', room_id:'', kind:'', start:'', end:'' }
const types: Record<string,string> = { text:'텍스트', image:'이미지', video:'동영상', audio:'음성', sticker:'스티커', location:'위치', file:'파일' }
const media = (m:Message) => (m.message_type==='image'||m.message_type==='video') && m.media_status==='ready'
function localDay(value: string | Date, zone='Asia/Seoul') {
  const d = typeof value==='string' ? new Date(value) : value
  if (Number.isNaN(d.getTime())) return ''
  return new Intl.DateTimeFormat('sv-SE',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit'}).format(d)
}
function dayLabel(value:string) {
  const d=new Date(value+'T12:00:00Z')
  return Number.isNaN(d.getTime())?value:d.toLocaleDateString('ko-KR',{timeZone:'UTC',year:'numeric',month:'long',day:'numeric',weekday:'short'})
}
function clock(value:string,zone:string) {
  const d=new Date(value)
  return Number.isNaN(d.getTime())?value:d.toLocaleTimeString('ko-KR',{timeZone:zone,hour:'2-digit',minute:'2-digit'})
}
function Highlight({text, term}:{text:string;term:string}) {
  if (!term) return <>{text}</>
  const at=text.toLocaleLowerCase().indexOf(term.toLocaleLowerCase())
  if(at<0)return <>{text}</>
  return <>{text.slice(0,at)}<mark>{text.slice(at,at+term.length)}</mark>{text.slice(at+term.length)}</>
}
function MediaViewer({items, index, move, close}:{items:Message[];index:number;move:(n:number)=>void;close:()=>void}) {
  const dialog=useRef<HTMLDialogElement>(null)
  const item=items[index]
  const [url,setUrl]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false)
  const [extension,setExtension]=useState('')
  useEffect(()=>{
    const el=dialog.current
    el?.showModal()
    return ()=>{if(el?.open)el.close()}
  },[])
  useEffect(()=>{
    if(!item)return
    const controller=new AbortController()
    let objectUrl=''
    setUrl('');setError('');setBusy(true)
    request<Blob>('/api/dashboard/message-media/'+encodeURIComponent(item.id),{signal:controller.signal})
      .then(blob=>{if(!controller.signal.aborted){objectUrl=URL.createObjectURL(blob);setUrl(objectUrl);setExtension(({'image/jpeg':'jpg','image/png':'png','image/gif':'gif','image/webp':'webp','image/bmp':'bmp','image/tiff':'tiff','image/avif':'avif','image/heic':'heic','image/heif':'heif','video/mp4':'mp4'} as Record<string,string>)[blob.type]||'bin')}})
      .catch(e=>{if(!controller.signal.aborted)setError(e.message)})
      .finally(()=>{if(!controller.signal.aborted)setBusy(false)})
    return ()=>{controller.abort();if(objectUrl)URL.revokeObjectURL(objectUrl)}
  },[item?.id])
  if(!item)return null
  return <dialog ref={dialog} className="media-dialog" onClose={close} onClick={e=>{if(e.target===e.currentTarget)close()}}
    onKeyDown={e=>{if(e.key==='ArrowLeft'&&index>0){e.preventDefault();move(index-1)}
      if(e.key==='ArrowRight'&&index<items.length-1){e.preventDefault();move(index+1)}}}>
    <header><div><strong>{types[item.message_type]}</strong><small>{dateTime(item.created_at)}</small></div>
      <button onClick={close} aria-label="미디어 닫기"><X size={19}/></button></header>
    <div className="media-stage">
      {busy?<Loading/>:error?<ErrorState message={error}/>:url ? item.message_type==='video'
        ? <video controls playsInline src={url}/> : <img src={url} alt="채팅 이미지"/> : null}
    </div>
    <footer><button disabled={index===0} onClick={()=>move(index-1)} aria-label="이전 미디어"><ChevronLeft size={17}/></button>
      <span>{index+1} / {items.length}</span><button disabled={index===items.length-1} onClick={()=>move(index+1)} aria-label="다음 미디어"><ChevronRight size={17}/></button>
      {url&&<a className="media-download" href={url} download={'line-'+item.id+'.'+extension}><Download size={16}/> 다운로드</a>}</footer>
  </dialog>
}
function MessageItem({message:m,room,term,zone,open}:{message:Message;room:string;term:string;zone:string;open:()=>void}) {
  const [copied,setCopied]=useState(false)
  const [copyError,setCopyError]=useState(false)
  useEffect(()=>{if(!copied)return;const timer=setTimeout(()=>setCopied(false),1800);return ()=>clearTimeout(timer)},[copied])
  async function copy(){
    try{await navigator.clipboard.writeText(m.message_text||'');setCopied(true);setCopyError(false)}
    catch{setCopyError(true)}
  }
  return <article className={'chat-entry '+(m.unsent_at?'is-deleted':'')}>
    <div className="chat-entry-meta"><span className="chip">{m.is_main?'본방':room}</span>
      <time dateTime={m.created_at} title={dateTime(m.created_at)}>{clock(m.created_at,zone)}</time>
      {m.unsent_at&&<span className="deleted-label" title={dateTime(m.unsent_at)}>삭제됨</span>}
      {m.message_type==='text'&&m.message_text&&<button className="copy-message" onClick={()=>void copy()} aria-label="메시지 복사"><Copy size={14}/>{copied?'복사됨':'복사'}</button>}
    </div>
    {m.message_type==='text'?<p className="chat-text"><Highlight text={m.message_text||''} term={term}/></p>
      : media(m)?<button className="media-open" onClick={open}>
        {m.message_type==='video'?<Video size={18}/>:<ImageIcon size={18}/>} {types[m.message_type]} 열기
      </button> : <p className="chat-type"><FileText size={15}/> {types[m.message_type]||m.message_type}
        {['image','video'].includes(m.message_type)&&' · '+(['pending','processing'].includes(m.media_status||'')?'저장 중':'저장 불가')}</p>}
    {copyError&&<small role="status">복사할 수 없습니다. 텍스트를 직접 선택하세요.</small>}
  </article>
}
function Stream({uid,filters,revision,rooms,zone}:{uid:string;filters:Filters;revision:number;rooms:Room[];zone:string}) {
  const params={user_id:uid,scope:'all',...filters,start:filters.start||undefined,end:filters.end||undefined}
  const first=useResource<Page>('user/messages'+query(params),revision)
  const [extra,setExtra]=useState<Message[]>([])
  const [cursor,setCursor]=useState<string|null|undefined>()
  const [busy,setBusy]=useState(false),[error,setError]=useState('')
  const [viewer,setViewer]=useState<string|null>(null)
  const pending=useRef<AbortController|null>(null)
  useEffect(()=>()=>pending.current?.abort(),[])
  async function more(){
    const before=cursor===undefined?first.data?.next_before:cursor
    if(!before||busy)return
    pending.current?.abort()
    const controller=new AbortController();pending.current=controller
    setBusy(true);setError('')
    try{
      const page=await request<Page>('user/messages'+query({...params,before}),{signal:controller.signal})
      if(controller.signal.aborted)return
      setExtra(v=>[...v,...page.messages]);setCursor(page.next_before)
    }catch(e){if(!controller.signal.aborted)setError((e as Error).message)}
    finally{if(!controller.signal.aborted)setBusy(false)}
  }
  const messages=[...(first.data?.messages||[]),...extra]
  const mediaItems=messages.filter(media)
  const roomNames=new Map(rooms.map(r=>[r.chat_id,r.chat_name||r.chat_id]))
  const next=cursor===undefined?first.data?.next_before:cursor
  if(first.loading)return <Loading/>
  if(first.error)return <ErrorState message={first.error}/>
  if(!messages.length)return <Empty>조건에 맞는 채팅 기록이 없습니다.</Empty>
  const index=mediaItems.findIndex(m=>m.id===viewer)
  return <>
    <div className="chat-count" role="status">불러온 기록 {messages.length.toLocaleString('ko-KR')}개</div>
    <div className="chat-timeline">{messages.map((m,i)=>{
      const day=localDay(m.created_at,zone)
      return <div key={m.id}>{(i===0||day!==localDay(messages[i-1].created_at,zone))&&
        <div className="chat-day"><span>{day?dayLabel(day):'날짜 미확인'}</span></div>}
        <MessageItem message={m} zone={zone} room={roomNames.get(m.chat_id)||m.chat_id} term={filters.q} open={()=>setViewer(m.id)}/>
      </div>
    })}</div>
    {error&&<ErrorState message={error}/>}
    {next&&<button className="wide" disabled={busy} onClick={()=>void more()}>{busy?'불러오는 중':'이전 기록 더 보기'}</button>}
    {viewer&&index>=0&&<MediaViewer items={mediaItems} index={index} move={n=>setViewer(mediaItems[n].id)} close={()=>setViewer(null)}/>}
  </>
}
export function ChatHistory({uid}:{uid:string}) {
  const [draft,setDraft]=useState<Filters>(initial)
  const [filters,setFilters]=useState<Filters>(initial)
  const [revision,setRevision]=useState(0)
  const [filterError,setFilterError]=useState('')
  const rooms=useResource<{rooms:Room[];timezone?:string}>('user/message-rooms'+query({user_id:uid}))
  const zone=rooms.data?.timezone||'Asia/Seoul'
  const active=useMemo(()=>Object.keys(initial).some(k=>filters[k as keyof Filters]!==initial[k as keyof Filters]),[filters])
  function apply(next:Filters){
    if(next.start&&next.end&&next.start>next.end){setFilterError('시작일과 종료일을 확인하세요.');return}
    setFilterError('');setDraft(next);setFilters({...next});setRevision(n=>n+1)
  }
  function update(key:keyof Filters,value:string){setDraft(old=>({...old,[key]:value}))}
  function range(days:number){
    const today=localDay(new Date(),zone)
    const first=new Date(today+'T12:00:00Z')
    first.setUTCDate(first.getUTCDate()-(days-1))
    apply({...draft,start:first.toISOString().slice(0,10),end:today})
  }
  return <section className="chat-history">
    <form className="chat-filters" onSubmit={e=>{e.preventDefault();apply(draft)}}>
      <div className="chat-filter-title"><SlidersHorizontal size={17}/><strong>기록 검색</strong>
        <button type="button" className="icon-button" onClick={()=>setRevision(n=>n+1)} aria-label="기록 새로고침"><RefreshCw size={16}/></button></div>
      <div className="chat-search"><Search size={17}/><input aria-label="채팅 내용 검색" placeholder="채팅 내용 검색" maxLength={200} value={draft.q} onChange={e=>update('q',e.target.value)}/>
        <button className="primary" type="submit">검색</button></div>
      <div className="segmented chat-state" role="group" aria-label="기록 상태">
        {([['normal','일반 기록'],['deleted','삭제된 기록'],['all','전체 기록']] as const).map(([key,label])=>
          <button type="button" key={key} aria-pressed={filters.state===key}
            onClick={()=>apply({...draft,state:key})}>{label}</button>)}
      </div>
      <details className="chat-advanced">
        <summary><SlidersHorizontal size={15}/> 날짜 · 대화방 · 유형 필터</summary>
      <div className="chat-filter-grid">
        <label>대화방<select value={draft.room_id} onChange={e=>update('room_id',e.target.value)}>
          <option value="">전체 대화방</option>{rooms.data?.rooms.map(r=><option key={r.chat_id} value={r.chat_id}>{r.is_main?'본방':r.chat_name||r.chat_id}</option>)}</select></label>
        <label>메시지 유형<select value={draft.kind} onChange={e=>update('kind',e.target.value)}>
          <option value="">전체 유형</option>{Object.entries(types).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
      </div>
      <div className="chat-dates">
        <label>시작일<input type="date" value={draft.start} max={draft.end||undefined} onChange={e=>update('start',e.target.value)}/></label>
        <span>~</span><label>종료일<input type="date" value={draft.end} min={draft.start||undefined} onChange={e=>update('end',e.target.value)}/></label>
      </div>
      <div className="chat-filter-actions"><button type="button" onClick={()=>range(1)}>오늘</button>
        <button type="button" onClick={()=>range(7)}>최근 7일</button>
        <button type="button" onClick={()=>apply(initial)}><RotateCcw size={14}/> 초기화</button>
        <button type="submit" className="apply-filters">필터 적용</button></div>
      </details>
      {filterError&&<p className="error" role="alert">{filterError}</p>}
      {rooms.error&&<small className="error">대화방 목록을 불러오지 못했습니다.</small>}
    </form>
    {active&&<div className="active-filters">적용 중 · {[filters.q&&'검색어: '+filters.q, filters.state==='deleted'?'삭제된 기록':filters.state==='all'?'전체 기록':'',
      filters.kind&&types[filters.kind],filters.room_id&&(rooms.data?.rooms.find(r=>r.chat_id===filters.room_id)?.chat_name||filters.room_id),
      (filters.start||filters.end)&&((filters.start||'처음')+' ~ '+(filters.end||'현재'))].filter(Boolean).join(' · ')}</div>}
    <Stream key={[uid,revision].join(':')} uid={uid} filters={filters} revision={revision} rooms={rooms.data?.rooms||[]} zone={zone}/>
  </section>
}
