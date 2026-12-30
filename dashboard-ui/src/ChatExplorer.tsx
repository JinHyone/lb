import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { MessagesSquare, Search, CalendarDays, ChevronLeft, ChevronRight, X, Image as ImageIcon, Video, AudioLines, FileText, Copy, RefreshCw, UserRound, ListFilter } from 'lucide-react'
import { type Message, type User, dateTime, query, request } from './api'
import { useResource } from './hooks'
import { Empty, ErrorState, Loading } from './ui'
import { MediaViewer, localDay, dayLabel, clock, Highlight } from './ChatMedia'

type Room = {chat_id:string;chat_name:string|null;is_main:boolean;last_at:string}
type Entry = Message & {user_id:string|null;sender_name:string|null;room_name:string|null}
type Page = {messages:Entry[];next_before:string|null}
type Filters = {q:string;kind:string;state:string;day:string}
const defaults:Filters={q:'',kind:'',state:'all',day:''}
const labels:Record<string,string>={text:'텍스트',image:'이미지',video:'동영상',audio:'음성',sticker:'스티커',location:'위치',file:'파일'}
const isMedia=(m:Entry)=>['image','video','audio'].includes(m.message_type)&&m.media_status==='ready'
function shiftDay(day:string,n:number){
  const d=new Date(day+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+n);return d.toISOString().slice(0,10)
}
function RoomSidebar({rooms,selected,select,loading,error,disabled}:{rooms:Room[];selected:string;select:(id:string,room?:Room)=>void;loading:boolean;error:string;disabled:boolean}){
  const [search,setSearch]=useState(''),[term,setTerm]=useState('')
  useEffect(()=>{const timer=setTimeout(()=>setTerm(search.trim()),250);return ()=>clearTimeout(timer)},[search])
  const matches=useResource<{rooms:Room[]}>(term?'chat/rooms'+query({q:term}):null)
  const shown=term?(matches.data?.rooms||[]):rooms
  function choose(id:string){select(id,shown.find(r=>r.chat_id===id)||rooms.find(r=>r.chat_id===id))}
  return <aside className="explorer-rooms">
    <div className="room-heading"><MessagesSquare size={18}/><strong>대화방</strong></div>
    <label className="room-search"><Search size={16}/><input placeholder="대화방 찾기" value={search} onChange={e=>setSearch(e.target.value)}/></label>
    <select className="room-mobile-select" aria-label="대화방 선택" value={selected} disabled={disabled} onChange={e=>choose(e.target.value)}>
      <option value="">전체 대화방</option>{selected&&!shown.some(r=>r.chat_id===selected)&&<option value={selected}>{rooms.find(r=>r.chat_id===selected)?.chat_name||selected}</option>}
      {shown.map(r=><option key={r.chat_id} value={r.chat_id}>{r.is_main?'본방':r.chat_name||r.chat_id}</option>)}
    </select>
    <div className="room-list">
      <button className={selected===''?'room-active':''} disabled={disabled} onClick={()=>choose('')}>
        <span className="room-avatar"><MessagesSquare size={17}/></span><span><strong>전체 대화방</strong><small>모든 방의 기록</small></span>
      </button>
      {loading||(term&&matches.loading)?<Loading/>:error||matches.error?<ErrorState message={error||matches.error}/>:shown.map(r=>
        <button key={r.chat_id} className={selected===r.chat_id?'room-active':''} disabled={disabled} onClick={()=>choose(r.chat_id)}>
          <span className="room-avatar">{r.is_main?'본':'#'}</span>
          <span><strong>{r.is_main?'본방':r.chat_name||r.chat_id}</strong><small>{dateTime(r.last_at)}</small></span>
        </button>)}
      {!loading&&!error&&!shown.length&&<small className="room-empty">대화방이 없습니다.</small>}
    </div>
  </aside>
}
function SenderPicker({selected,choose,clear}:{selected:{id:string;name:string}|null;choose:(u:User)=>void;clear:()=>void}){
  const [q,setQ]=useState(''),[term,setTerm]=useState(''),[open,setOpen]=useState(false)
  useEffect(()=>{const timer=setTimeout(()=>setTerm(q.trim()),250);return ()=>clearTimeout(timer)},[q])
  const r=useResource<{users:User[]}>(open&&term.length>=2?'users'+query({q:term}):null)
  if(selected)return <button className="sender-chip" onClick={clear} aria-label={selected.name+' 작성자 필터 해제'}><UserRound size={15}/>{selected.name}<X size={15}/></button>
  return <div className="sender-picker" onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget as Node|null))setOpen(false)}}
    onKeyDown={e=>{if(e.key==='Escape')setOpen(false)}}>
    <label className="room-search"><UserRound size={16}/><input placeholder="작성자 찾기" value={q}
      onFocus={()=>setOpen(true)} onChange={e=>{setQ(e.target.value);setOpen(true)}}
      onKeyDown={e=>{if(e.key==='Escape')setOpen(false)}}/></label>
    {open&&q.trim().length>=2&&<div className="sender-results">
      <button className="sender-close" onClick={()=>setOpen(false)} aria-label="작성자 검색 닫기"><X size={14}/></button>
      {term!==q.trim()||r.loading?<Loading/>:r.error?<ErrorState message={r.error}/>:r.data?.users.length?r.data.users.map(u=>
        <button key={u.user_id} onClick={()=>{choose(u);setQ('');setOpen(false)}}>{u.alias||u.display_name||u.user_id}<small>{u.user_id.slice(-6)}</small></button>):<small>검색 결과 없음</small>}
    </div>}
  </div>
}
function ImagePreview({id,open}:{id:string;open:()=>void}){
  const element=useRef<HTMLButtonElement>(null)
  const [visible,setVisible]=useState(false),[url,setUrl]=useState('')
  useEffect(()=>{
    const el=element.current
    if(!el)return
    if(!('IntersectionObserver' in window)){setVisible(true);return}
    const observer=new IntersectionObserver(entries=>{
      if(entries.some(e=>e.isIntersecting)){setVisible(true);observer.disconnect()}
    },{rootMargin:'150px'})
    observer.observe(el);return ()=>observer.disconnect()
  },[])
  useEffect(()=>{
    if(!visible)return
    const controller=new AbortController()
    let objectUrl=''
    request<Blob>('/api/dashboard/message-thumbnail/'+encodeURIComponent(id),{signal:controller.signal})
      .then(blob=>{if(!controller.signal.aborted){objectUrl=URL.createObjectURL(blob);setUrl(objectUrl)}})
      .catch(()=>{/* Original remains available when a preview cannot be decoded. */})
    return ()=>{controller.abort();if(objectUrl)URL.revokeObjectURL(objectUrl)}
  },[id,visible])
  return <button ref={element} className={'image-preview '+(url?'has-preview':'')} onClick={open} aria-label="이미지 크게 보기">
    {url?<img src={url} alt="채팅 이미지 미리보기"/>:<><ImageIcon size={18}/> 이미지 열기</>}
  </button>
}
function EntryCard({entry,zone,room,showRoom,term,open,filterSender}:{entry:Entry;zone:string;room:string;showRoom:boolean;term:string;open:()=>void;filterSender:()=>void}){
  const [copied,setCopied]=useState(false),[copyError,setCopyError]=useState(false)
  useEffect(()=>{if(!copied)return;const t=setTimeout(()=>setCopied(false),1800);return ()=>clearTimeout(t)},[copied])
  async function copy(){try{await navigator.clipboard.writeText(entry.message_text||'');setCopied(true);setCopyError(false)}catch{setCopyError(true)}}
  const Icon=entry.message_type==='image'?ImageIcon:entry.message_type==='video'?Video:entry.message_type==='audio'?AudioLines:FileText
  return <article className={'explorer-entry '+(entry.unsent_at?'entry-deleted':'')}>
    <div className="entry-avatar">{(entry.sender_name||'?').slice(0,1)}</div>
    <div className="entry-body">
      <div className="entry-meta">
        {entry.user_id?<button className="sender-link" onClick={filterSender}>{entry.sender_name||entry.user_id}</button>:<strong>작성자 미확인</strong>}
        <time dateTime={entry.created_at}>{clock(entry.created_at,zone)}</time>
        {showRoom&&<span className="chip">{room}</span>}
        {entry.unsent_at&&<span className="deleted-label">삭제됨</span>}
        {entry.message_type==='text'&&entry.message_text&&<button className="entry-copy" onClick={()=>void copy()} aria-label="메시지 복사"><Copy size={14}/>{copied?'복사됨':'복사'}</button>}
      </div>
      {entry.message_type==='text'?<p className="entry-text"><Highlight text={entry.message_text||''} term={term}/></p>
        :isMedia(entry)&&entry.message_type==='image'?<ImagePreview id={entry.id} open={open}/>
        :isMedia(entry)?<button className="media-open" onClick={open}><Icon size={18}/>{entry.message_type==='audio'?'음성 재생':(labels[entry.message_type]||'미디어')+' 열기'}</button>
        :<p className="chat-type"><Icon size={15}/>{labels[entry.message_type]||entry.message_type}
          {['image','video','audio'].includes(entry.message_type)&&' · '+(['pending','processing'].includes(entry.media_status||'')?'저장 중':'저장 불가')}</p>}
      {copyError&&<small role="status">복사할 수 없습니다.</small>}
    </div>
  </article>
}
function Timeline({room,user,filters,zone,rooms,revision,filterSender}:{room:string;user:string;filters:Filters;zone:string;rooms:Room[];revision:number;filterSender:(e:Entry)=>void}){
  const params={room_id:room,user_id:user,q:filters.q,kind:filters.kind,state:filters.state,day:filters.day||undefined}
  const first=useResource<Page>('chat/messages'+query(params),revision)
  const [older,setOlder]=useState<Entry[]>([]),[cursor,setCursor]=useState<string|null|undefined>()
  const [busy,setBusy]=useState(false),[error,setError]=useState(''),[viewer,setViewer]=useState<string|null>(null)
  const [away,setAway]=useState(false)
  const scroll=useRef<HTMLDivElement>(null)
  const anchor=useRef<{height:number;top:number}|null>(null)
  const positioned=useRef(false)
  const pending=useRef<AbortController|null>(null)
  useEffect(()=>()=>pending.current?.abort(),[])
  const entries=useMemo(()=>[...(first.data?.messages||[]),...older].reverse(),[older,first.data])
  const media=entries.filter(isMedia)
  const mediaIndex=media.findIndex(m=>m.id===viewer)
  const roomNames=new Map(rooms.map(r=>[r.chat_id,r.is_main?'본방':r.chat_name||r.chat_id]))
  const next=cursor===undefined?first.data?.next_before:cursor
  useLayoutEffect(()=>{
    const el=scroll.current
    if(!el||!first.data)return
    if(anchor.current){el.scrollTop=anchor.current.top+(el.scrollHeight-anchor.current.height);anchor.current=null}
    else if(!positioned.current){el.scrollTop=el.scrollHeight;positioned.current=true}
  },[entries.length,first.data])
  async function more(){
    if(!next||busy)return
    pending.current?.abort()
    const controller=new AbortController();pending.current=controller
    setBusy(true);setError('')
    try{
      const page=await request<Page>('chat/messages'+query({...params,before:next}),{signal:controller.signal})
      if(controller.signal.aborted)return
      if(scroll.current)anchor.current={height:scroll.current.scrollHeight,top:scroll.current.scrollTop}
      setOlder(v=>[...v,...page.messages]);setCursor(page.next_before)
    }catch(e){if(!controller.signal.aborted)setError((e as Error).message)}
    finally{if(!controller.signal.aborted)setBusy(false)}
  }
  if(first.loading)return <Loading/>
  if(first.error)return <ErrorState message={first.error}/>
  if(!entries.length)return <Empty>조건에 맞는 채팅 기록이 없습니다.</Empty>
  return <>
    <div className="explorer-count">불러온 기록 {entries.length.toLocaleString('ko-KR')}개</div>
    <div className="explorer-scroll" ref={scroll} onScroll={e=>{
      const el=e.currentTarget;setAway(el.scrollHeight-el.scrollTop-el.clientHeight>160)
    }}>
      {next&&<div className="load-older"><button disabled={busy} onClick={()=>void more()}>{busy?'불러오는 중':'이전 기록 불러오기'}</button></div>}
      {error&&<ErrorState message={error}/>}
      {entries.map((e,i)=>{
        const day=localDay(e.created_at,zone)
        return <div key={e.id}>{(i===0||day!==localDay(entries[i-1].created_at,zone))&&
          <div className="chat-day"><span>{day?dayLabel(day):'날짜 미확인'}</span></div>}
          <EntryCard entry={e} zone={zone} room={e.is_main?'본방':e.room_name||roomNames.get(e.chat_id)||e.chat_id} showRoom={!room}
            term={filters.q} open={()=>setViewer(e.id)} filterSender={()=>filterSender(e)}/>
        </div>
      })}
    </div>
    {away&&<button className="jump-latest" onClick={()=>{scroll.current?.scrollTo({top:scroll.current.scrollHeight,behavior:'smooth'})}}>
      최신 기록으로 ↓</button>}
    {viewer&&mediaIndex>=0&&<MediaViewer items={media} index={mediaIndex} move={i=>setViewer(media[i].id)} close={()=>setViewer(null)}/>}
  </>
}
function parseUser(){
  const parts=location.hash.slice(1).split('/')
  if(parts[1]!=='user')return ''
  try{return decodeURIComponent(parts[2]||'')}catch{return ''}
}
export function ChatExplorer(){
  const initialUser=parseUser()
  const [revision,setRevision]=useState(0),[roomsRevision,setRoomsRevision]=useState(0)
  const rooms=useResource<{rooms:Room[];timezone:string;main_room:string|null}>('chat/rooms',roomsRevision)
  const profile=useResource<{user:{display_name:string|null}}>(initialUser?'user'+query({user_id:initialUser}):null)
  const [room,setRoom]=useState<string|undefined>(initialUser?'':undefined)
  const [selectedRoomName,setSelectedRoomName]=useState('')
  const [sender,setSender]=useState<{id:string;name:string}|null>(initialUser?{id:initialUser,name:initialUser}:null)
  const [draft,setDraft]=useState<Filters>(defaults),[filters,setFilters]=useState<Filters>(defaults)
  const zone=rooms.data?.timezone||'Asia/Seoul'
  const activeRoom=room??rooms.data?.main_room??''
  const ready=room!==undefined||!!rooms.data||!!rooms.error
  const roomName=activeRoom?(rooms.data?.rooms.find(r=>r.chat_id===activeRoom)?.is_main?'본방':rooms.data?.rooms.find(r=>r.chat_id===activeRoom)?.chat_name||selectedRoomName||activeRoom):'전체 대화방'
  const day=filters.day
  function apply(next:Filters){setDraft(next);setFilters({...next});setRevision(n=>n+1)}
  function selectRoom(id:string,info?:Room){setRoom(id);setSelectedRoomName(info?.is_main?'본방':info?.chat_name||'')}
  function pickSender(e:Entry){if(e.user_id){setSender({id:e.user_id,name:e.sender_name||e.user_id})}}
  const senderName=sender?.id===initialUser?(profile.data?.user.display_name||sender.name):sender?.name
  return <div className="chat-explorer">
    <div className="section-intro"><div><h1>채팅 기록</h1><p>대화방과 작성자를 선택하고 날짜별 기록을 살펴보세요.</p></div>
      <button onClick={()=>{setRevision(n=>n+1);setRoomsRevision(n=>n+1)}}><RefreshCw size={16}/> 새로고침</button></div>
    <div className="explorer-layout">
      <RoomSidebar rooms={rooms.data?.rooms||[]} selected={activeRoom} select={selectRoom}
        loading={rooms.loading} error={rooms.error} disabled={!ready}/>
      <section className="explorer-workspace">
        <header className="explorer-header">
          <div className="explorer-title"><div><small>현재 조회 범위</small><h2>{roomName}</h2></div>
            <SenderPicker selected={sender?{id:sender.id,name:senderName||sender.id}:null}
              choose={u=>setSender({id:u.user_id,name:u.alias||u.display_name||u.user_id})} clear={()=>setSender(null)}/></div>
          <form className="explorer-search" onSubmit={e=>{e.preventDefault();apply(draft)}}>
            <label className="chat-search"><Search size={17}/><input placeholder="채팅 내용 검색" aria-label="채팅 내용 검색" maxLength={200}
              value={draft.q} onChange={e=>setDraft({...draft,q:e.target.value})}/></label>
            <button className="primary">검색</button>
            <details className="explorer-filters"><summary><ListFilter size={16}/> 필터</summary>
              <div className="filter-popover">
                <label>메시지 유형<select value={draft.kind} onChange={e=>setDraft({...draft,kind:e.target.value})}>
                  <option value="">전체 유형</option>{Object.entries(labels).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
                <label>기록 상태<select value={draft.state} onChange={e=>setDraft({...draft,state:e.target.value})}>
                  <option value="all">전체 기록</option><option value="normal">일반 기록</option><option value="deleted">삭제된 기록</option></select></label>
                <button type="submit" className="primary">필터 적용</button>
                <button type="button" onClick={()=>apply(defaults)}>초기화</button>
              </div>
            </details>
          </form>
          <div className="day-controls">
            <CalendarDays size={17}/><button aria-label="이전 날짜" disabled={!day} onClick={()=>apply({...filters,day:shiftDay(day,-1)})}><ChevronLeft size={16}/></button>
            <input type="date" aria-label="조회 날짜" value={day} onChange={e=>apply({...filters,day:e.target.value})}/>
            <button aria-label="다음 날짜" disabled={!day} onClick={()=>apply({...filters,day:shiftDay(day,1)})}><ChevronRight size={16}/></button>
            <button onClick={()=>apply({...filters,day:localDay(new Date(),zone)})}>오늘</button>
            {day&&<button onClick={()=>apply({...filters,day:''})}>전체 날짜</button>}
          </div>
          {(filters.q||filters.kind||filters.state!=='all')&&<div className="active-filters">
            {[filters.q&&'검색어 '+filters.q,filters.kind&&labels[filters.kind],filters.state==='deleted'&&'삭제된 기록',filters.state==='normal'&&'일반 기록'].filter(Boolean).join(' · ')}
            <button onClick={()=>apply({...defaults,day:filters.day})}>필터 해제</button></div>}
        </header>
        {ready?<Timeline key={JSON.stringify([activeRoom,sender?.id,filters,revision])} room={activeRoom} user={sender?.id||''}
          filters={filters} zone={zone} rooms={rooms.data?.rooms||[]} revision={revision} filterSender={pickSender}/>:<Loading/>}
      </section>
    </div>
  </div>
}
