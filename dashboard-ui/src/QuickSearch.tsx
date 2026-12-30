import { useEffect, useMemo, useRef, useState } from 'react'
import { Search, Bell, ArrowUpRight, LayoutGrid, UserRound, ShieldCheck } from 'lucide-react'
import { query, type User } from './api'
import { useResource } from './hooks'

type Destination = { id: string; title: string }
type Config = { commands: Record<string, string> }
const shortcuts: Destination[] = [
  {id:'users/batch',title:'상세 검색 · 비교 · 일괄 관리'},
  {id:'system/health',title:'운영 알림 · 데이터 점검'},
  {id:'system/backups',title:'설정 백업 · 복원'},
  ...Object.entries({rooms:'대화방 · 환영',activity:'소통 기준',roles:'역할 · 권한',cooldowns:'쿨타임',replies:'자동 응답',reports:'보고서',tools:'닉네임 생성'})
    .map(([id,title])=>({id:'bot/'+id,title}))
]
export function QuickSearch({ pages }: { pages: readonly Destination[] }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  const [term, setTerm] = useState('')
  const [index, setIndex] = useState(0)
  const [tick, setTick] = useState(0)
  useEffect(()=>{const t=setTimeout(()=>setTerm(q.trim()),250);return ()=>clearTimeout(t)},[q])
  useEffect(()=>{
    let last=Date.now()
    const refresh=()=>{
      if(!document.hidden&&Date.now()-last>=60000){last=Date.now();setTick(n=>n+1)}
    }
    window.addEventListener('focus',refresh)
    document.addEventListener('visibilitychange',refresh)
    return ()=>{window.removeEventListener('focus',refresh);document.removeEventListener('visibilitychange',refresh)}
  },[])
  const users=useResource<{users:User[]}>(open&&term.length>=2?'users'+query({q:term}):null)
  const config=useResource<Config>(open?'ops/config':null)
  const health=useResource<{alerts:Record<string,number>}>('console/health',tick)
  const count=Object.keys(health.data?.alerts||{}).length
  const results=useMemo(()=>{
    const needle=q.trim().toLowerCase().replace(/^\//,'')
    const menus=[...pages,...shortcuts].filter(x=>x.title.toLowerCase().includes(needle))
      .map(x=>({...x,kind:'메뉴'}))
    const people=term && term===q.trim() && term.length>=2 ? (users.data?.users||[]).slice(0,8).map(u=>({
      id:'users/'+encodeURIComponent(u.user_id), title:u.alias||u.display_name||u.user_id,kind:'사용자'
    })): []
    const commands=needle ? Object.keys(config.data?.commands||{}).filter(k=>k.toLowerCase().includes(needle)).slice(0,8)
      .map(k=>({id:'bot/roles/'+encodeURIComponent(k),title:'/'+k,kind:'명령어'})) : []
    return [...menus,...people,...commands].slice(0,24)
  },[pages,q,term,users.data,config.data])
  function launch(){ if(!dialog.current?.open){setOpen(true);dialog.current?.showModal()} }
  function go(id:string){dialog.current?.close();if(location.hash==='#'+id)window.dispatchEvent(new Event('hashchange'));else location.hash=id}
  useEffect(()=>{
    const key=(e:KeyboardEvent)=>{if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'){e.preventDefault();launch()}}
    window.addEventListener('keydown',key);return ()=>window.removeEventListener('keydown',key)
  },[])
  useEffect(()=>{setIndex(0)},[q,term])
  useEffect(()=>{list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({block:'nearest'})},[index])
  return <div className="quick-actions">
    <button className="search-trigger" onClick={launch} aria-label="빠른 검색"><Search size={18}/><span>메뉴 · 사용자 검색</span><kbd>⌘ / Ctrl K</kbd></button>
    <button className="alert-trigger" aria-label={'운영 알림'+(count?' '+count+'종':'')} onClick={()=>go('system/health')}><Bell size={19}/>{count>0&&<i/>}</button>
    <dialog ref={dialog} className="search-dialog" onClose={()=>{setOpen(false);setQ('');setTerm('');setIndex(0)}}
      onClick={e=>{if(e.target===e.currentTarget)dialog.current?.close()}}>
      <div className="search-dialog-head"><Search size={20}/><input autoFocus placeholder="메뉴, 사용자, 명령어 검색" value={q}
        onChange={e=>setQ(e.target.value)} role="combobox" aria-expanded={open} aria-controls="quick-results" aria-activedescendant={results[index]?'quick-option-'+index:undefined} aria-label="빠른 검색어" onKeyDown={e=>{
          if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();setIndex(i=>Math.max(0,Math.min(results.length-1,i+(e.key==='ArrowDown'?1:-1))))}
          if(e.key==='Enter'&&results[index]){e.preventDefault();go(results[index].id)}
        }}/><button onClick={()=>dialog.current?.close()} aria-label="검색 닫기">Esc</button></div>
      <div className="search-results" ref={list} id="quick-results" role="listbox" aria-label="검색 결과">
        {!q&&<small className="search-caption">바로가기</small>}
        {results.map((r,i)=><button key={r.id} role="option" id={'quick-option-'+i} className={i===index?'search-selected':''} aria-selected={i===index}
          onMouseEnter={()=>setIndex(i)} onClick={()=>go(r.id)}>
          {r.kind==='사용자'?<UserRound size={17}/>:r.kind==='명령어'?<ShieldCheck size={17}/>:<LayoutGrid size={17}/>}
          <span>{r.title}</span><small>{r.kind}</small><ArrowUpRight size={15}/>
        </button>)}
        {q&&!results.length&&<p className="search-empty">{users.loading?'사용자 검색 중':'검색 결과가 없습니다.'}</p>}
        {users.error&&term.length>=2&&<p className="error">사용자 검색 실패 · {users.error}</p>}
      </div>
      <footer>↑ ↓ 이동 · Enter 열기 · Esc 닫기</footer>
    </dialog>
  </div>
}
