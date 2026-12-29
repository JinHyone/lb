import {useState,useEffect,useRef} from 'react'
import {Search,Bell,ArrowUpRight,ChevronLeft,ChevronRight} from 'lucide-react'
import {query,post,dateTime,number,type User,type Progress} from './api'
import {useResource} from './hooks'
import {Panel,Loading,ErrorState,Empty,Field,Notice} from './ui'

type Person=User & {level:number;membership:string|null;roles:string[];important:boolean;memo:string;recent:number;previous:number;warnings:number;total:number;xp:number}
type Config={commands:Record<string,string>;roles:Record<string,string>}
type Change={id:string;name:string;before:string;after:string;related?:string[]}
type Row=Record<string,string|number|boolean|null>
function csv(name:string,rows:Row[]){
  if(!rows.length)return
  const keys=Object.keys(rows[0])
  const quote=(x:unknown)=>'"'+String(x??'').replace(/^(?=\s*[=+@-])/,"'").replaceAll('"','""')+'"'
  const text=[keys,...rows.map(r=>keys.map(k=>r[k]))].map(line=>line.map(quote).join(',')).join('\r\n')
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob(['\ufeff'+text],{type:'text/csv;charset=utf-8'}))
  a.download=name+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
function PageNav({page,more,set}:{page:number;more:boolean;set:(n:number)=>void}){
 return <div className="pagination"><button aria-label="앞으로" disabled={page===1} onClick={()=>set(page-1)}><ChevronLeft size={16}/></button>{page} 페이지<button aria-label="뒤로" disabled={!more} onClick={()=>set(page+1)}><ChevronRight size={16}/></button></div>
}
function useDelay(q:string){
 const [term,set]=useState(q)
 useEffect(()=>{const t=setTimeout(()=>set(q),250);return ()=>clearTimeout(t)},[q])
 return term
}
export function Quick({pages}:{pages:readonly {id:string;title:string}[]}){
 const dialog=useRef<HTMLDialogElement>(null)
 const [q,set]=useState(''), term=useDelay(q.trim())
 const [open,show]=useState(false)
 const users=useResource<{users:User[]}>(open&&term?'users'+query({q:term}):null)
 const config=useResource<Config>(open?'ops/config':null)
 const [tick,update]=useState(0)
 useEffect(()=>{const timer=setInterval(()=>{if(!document.hidden)update(n=>n+1)},60000);return ()=>clearInterval(timer)},[])
 const health=useResource<Health>('console/health',tick)
 const launch=()=>{show(true);dialog.current?.showModal()}
 useEffect(()=>{const key=(e:KeyboardEvent)=>{if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'){e.preventDefault();launch()}}
 window.addEventListener('keydown',key);return ()=>window.removeEventListener('keydown',key)},[])
 const destinations=[...pages,{title:'상세 검색 · 비교 · 일괄 관리',id:'users/batch'},{title:'설정 백업 · 복원',id:'system'},{title:'데이터 점검 · 오류 로그',id:'system/health'},...Object.entries({'대화방 · 환영':'rooms','소통 기준':'activity','역할 · 권한':'roles','쿨타임':'cooldowns','자동 응답':'replies','보고서':'reports','닉네임 생성':'tools'}).map(([title,k])=>({title,id:'bot/'+k}))]
 function go(id:string){dialog.current?.close();if(location.hash==='#'+id)window.dispatchEvent(new Event('hashchange'));else location.hash=id}
 const count=Object.keys(health.data?.alerts||{}).length
 return <div className="toolbar quick"><button onClick={launch} aria-label="빠른 검색"><Search size={16}/><span>빠른 검색　⌘ K</span></button>
 <button aria-label="운영 알림" onClick={()=>go('system/health')}><Bell size={16}/>{count||''}</button>
 <dialog className="palette" ref={dialog} onClose={()=>{show(false);set('')}}>
 <div className="toolbar"><input autoFocus placeholder="메뉴, 사용자, 명령어 검색" value={q} onChange={e=>set(e.target.value)}/><button onClick={()=>dialog.current?.close()}>닫기</button></div>
 {destinations.filter(x=>x.title.includes(q)).map(x=><button key={x.id} onClick={()=>go(x.id)}>{x.title}<ArrowUpRight size={16}/></button>)}
 {users.data?.users.map(u=><button key={u.user_id} onClick={()=>go('users/'+encodeURIComponent(u.user_id))}>{u.display_name||u.alias} <small>{u.user_id.slice(-8)}</small></button>)}
 {q&&Object.keys(config.data?.commands||{}).filter(k=>k.includes(q.replace(/^\//,''))).map(k=><button key={k} onClick={()=>go('bot/roles/'+encodeURIComponent(k))}>/{k}<small>권한 설정</small></button>)}
 </dialog></div>
}

export function Calendar({p}:{p:Progress}){
 const [month,set]=useState(p.today.slice(0,7))
 const [y,m]=month.split('-').map(Number)
 const offset=(new Date(y,m-1,1).getDay()+6)%7
 const n=new Date(y,m,0).getDate()
 const counts=Array.from({length:n},(_,i)=>p.days[month+'-'+String(i+1).padStart(2,'0')]||0)
 return <details className="disclosure"><summary>활동 캘린더</summary><div className="toolbar spread block"><input aria-label="활동 월" type="month" value={month} max={p.today.slice(0,7)} onChange={e=>{if(e.target.value)set(e.target.value)}}/><strong>{number(counts.reduce((a,b)=>a+b,0))}개</strong></div>
 <div className="calendar">{Array.from('월화수목금토일').map(d=><small key={d}>{d}</small>)}{counts.map((v,i)=><div key={i} style={{gridColumn:i===0?offset+1:undefined,background:shade(v,Math.max(...counts))}}>{i+1}<b>{v||'·'}</b></div>)}</div></details>
}
function shade(n:number,max:number){return 'rgba(24,171,143,'+(n ? .12+.44*n/Math.max(1,max):.035)+')'}
export function Directory(){
 const [q,setQ]=useState(''),term=useDelay(q),[role,setRole]=useState(''),[important,flag]=useState(false)
 const [warnings,warn]=useState(''),[minimum,min]=useState(''),[maximum,max]=useState('')
 const [page,setPage]=useState(1),[rev,refresh]=useState(0),[picked,pick]=useState<Person[]>([])
 const config=useResource<Config>('ops/config')
 const data=useResource<{users:Person[];more:boolean}>('console/people'+query({q:term,role,important:String(important),warnings:warnings||0,minimum:minimum||0,maximum:maximum||1000000000,page}),rev)
 function toggle(u:Person){pick(old=>old.some(x=>x.user_id===u.user_id)?old.filter(x=>x.user_id!==u.user_id):[...old,u])}
 return <>
 <Panel title="상세 검색" subtitle="최근 7일의 유효 채팅과 본방 경고를 기준으로 검색합니다.">
 <div className="filters" onChange={()=>setPage(1)}>
 <Field label="이름 · 과거 이름 · 메모"><input value={q} onChange={e=>setQ(e.target.value)}/></Field>
 <Field label="직급"><select value={role} onChange={e=>setRole(e.target.value)}><option value="">전체</option>{Object.keys(config.data?.roles||{}).map(k=><option key={k}>{k}</option>)}</select></Field>
 {([['경고 이상',warnings,warn],['채팅 최소',minimum,min],['채팅 최대',maximum,max]] as const).map(([label,v,set])=><Field key={label} label={label}><input min="0" type="number" value={v} onChange={e=>set(e.target.value)}/></Field>)}
 <label className="check"><input type="checkbox" checked={important} onChange={e=>flag(e.target.checked)}/>중요 사용자</label></div>
 {data.error?<ErrorState message={data.error}/>:data.loading?<Loading/>:<div className="table-scroll block"><table><thead><tr><th>선택</th><th>사용자</th><th>직급</th><th>최근 7일</th><th>이전 7일</th><th>경고</th><th>메모</th></tr></thead><tbody>
 {data.data?.users.map(u=><tr key={u.user_id}><td><input disabled={picked.length>=50&&!picked.some(x=>x.user_id===u.user_id)} aria-label={(u.display_name||u.user_id)+' 선택'} type="checkbox" checked={picked.some(x=>x.user_id===u.user_id)} onChange={()=>toggle(u)}/></td><td><a href={'#users/'+encodeURIComponent(u.user_id)}>{u.important?'★ ':''}{u.display_name||u.user_id}</a><small className="sub">{u.alias} · {u.user_id.slice(-6)}</small></td><td>{u.roles.join(' · ')||'—'}</td><td>{number(u.recent)}</td><td>{number(u.previous)}</td><td>{u.warnings}</td><td className="break">{u.memo?.slice(0,50)}</td></tr>)}</tbody></table>{!data.data?.users.length&&<Empty/>}</div>}
 <PageNav page={page} more={!!data.data?.more} set={setPage}/></Panel>
 {picked.length>0&&<Panel title={'선택한 사용자 '+picked.length+'명'} action={<button onClick={()=>pick([])}>선택 해제</button>}>
 <div className="chips">{picked.map(u=><button key={u.user_id} onClick={()=>toggle(u)}>{u.display_name||u.user_id} ×</button>)}</div>
 {picked.length===2&&<div className="table-scroll block"><table><thead><tr><th>비교 항목</th>{picked.map(u=><th key={u.user_id}>{u.display_name}</th>)}</tr></thead><tbody>{([['누적 채팅','total'],['레벨','level'],['경험치','xp'],['마지막 본방 기록','membership'],['최근 7일','recent'],['경고','warnings'],['최근 활동','last_seen']] as const).map(([label,k])=><tr key={k}><td>{label}</td>{picked.map(u=><td key={u.user_id}>{k==='last_seen'?dateTime(u.last_seen):k==='membership'?(u.membership==='joined'?'입장':u.membership==='left'?'퇴장':'기록 없음'):u[k]}</td>)}</tr>)}</tbody></table></div>}
 {config.data&&<Batch key={JSON.stringify(picked.map(u=>u.user_id))} ids={picked.map(u=>u.user_id)} config={config.data} done={()=>{pick([]);refresh(rev+1)}}/>}</Panel>}</>
}
function Batch({ids,config,done}:{ids:string[];config:Config;done:()=>void}){
 const [action,set]=useState('access'),[value,change]=useState('허용'),[cmd,select]=useState('닉')
 const [preview,show]=useState<Change[]>([]),[error,msg]=useState(''),[busy,wait]=useState(false)
 async function run(save:boolean){
 if(save&&!confirm(ids.length+'명에게 변경 사항을 적용할까요?'))return
 wait(true);msg('')
 try{const rows=await post<Change[]>('console/batch',{ids,action,value,command:config.commands[cmd],preview:!save,expected:preview})
 if(save)done();else show(rows)}catch(e){msg((e as Error).message);show([])}finally{wait(false)}
 }
 return <fieldset disabled={busy} className="form-stack block" onChange={()=>show([])}>
 <div className="toolbar"><select aria-label="일괄 작업" value={action} onChange={e=>{set(e.target.value);change(e.target.value==='access'?'허용':e.target.value==='memo'?'':'표시')}}><option value="access">명령어 권한</option><option value="memo">메모 교체</option><option value="important">중요 표시</option></select>
 {action==='access'&&<select aria-label="대상 명령어" value={cmd} onChange={e=>select(e.target.value)}>{Object.keys(config.commands).map(k=><option key={k} value={k}>/{k}</option>)}</select>}
 {action==='memo'?<textarea aria-label="새 메모" value={value} onChange={e=>change(e.target.value)}/>:<select aria-label="설정값" value={value} onChange={e=>change(e.target.value)}>{(action==='access'?['허용','차단','기본']:['표시','해제']).map(k=><option key={k}>{k}</option>)}</select>}
 <button onClick={()=>run(false)}>변경 미리 보기</button></div>
 {preview.map(x=><div className="change" key={x.id}><b>{x.name}</b><span>{x.before||'없음'} → {x.after||'없음'}</span><small>{x.related?.length?'함께 변경 · '+Object.keys(config.commands).filter(k=>x.related?.includes(config.commands[k])).join(', '):''}</small></div>)}
 {preview.length>0&&<button className="primary" onClick={()=>run(true)}>변경 적용</button>}<Notice text={error}/></fieldset>
}
type EventRow={at:string;name:string;kind:string;info:string;undo:string|null}
export function Timeline({uid=''}:{uid?:string}){
 const [kind,set]=useState(''),[page,move]=useState(1),[rev,refresh]=useState(0),[status,msg]=useState('')
 const r=useResource<EventRow[]>('console/timeline'+query({uid,kind,page}),rev)
 async function undo(x:EventRow){
 if(!confirm(x.name+' · '+x.info+'\n이 변경을 되돌릴까요?'))return
 try{await post('console/undo/'+x.undo,{});refresh(rev+1);msg('이전 값으로 복원했습니다.')}catch(e){msg((e as Error).message)}
 }
 return <Panel title="활동 타임라인" action={<select aria-label="기록 종류" value={kind} onChange={e=>{move(1);set(e.target.value)}}><option value="">모든 기록</option>{['입퇴장','닉네임','경고','경고 취소','정보 수정','중요 표시','권한','설정','운영'].map(k=><option key={k}>{k}</option>)}</select>}>
 <Notice text={status}/>{r.loading?<Loading/>:r.error?<ErrorState message={r.error}/>:!r.data?.length?<Empty/>:r.data.slice(0,50).map((x,i)=><div className="change" key={i}><div><span className="chip">{x.kind}</span> {x.name}<small className="sub">{dateTime(x.at)}</small></div><span>{x.info}</span>{x.undo&&<button onClick={()=>undo(x)}>되돌리기</button>}</div>)}
 <PageNav page={page} more={(r.data?.length||0)>50} set={move}/></Panel>
}
type Trend={name:string;user_id:string;recent:number;previous:number}
type Insights={heat:number[][];events:{day:string;reason:string;active:boolean;n:number}[];trends:Trend[]}
export function Analysis(){
 const [days,set]=useState('7'),[sort,order]=useState('desc')
 const r=useResource<Insights>('console/insights?days='+days)
 const d=r.data,peak=Math.max(1,...(d?.heat.flat()||[]))
 const delta=(x:Trend)=>x.recent-x.previous
 const week='월화수목금토일'
 const reasons=new Map<string,number>(),dates=new Map<string,number>()
 d?.events.forEach(x=>{const key=x.reason||'사유 없음';reasons.set(key,(reasons.get(key)||0)+x.n);dates.set(x.day,(dates.get(x.day)||0)+x.n)})
 return <Panel title="활동 변화" subtitle="직전 동일 기간과 비교합니다." action={<select aria-label="분석 기간" value={days} onChange={e=>set(e.target.value)}><option value="7">최근 7일</option><option value="30">최근 30일</option></select>}>
 {r.error?<ErrorState message={r.error}/>:!d?<Loading/>:<>
 <div className="toolbar spread"><h3>요일 · 시간대별 유효 채팅</h3><button onClick={()=>csv('활동-'+days+'일',d.heat.flatMap((line,i)=>line.map((v,h)=>({요일:week[i],시간:h,채팅:v}))))}>시간대 CSV</button></div>
 <div className="table-scroll"><div className="heat"><span/>{d.heat[0].map((_,h)=><small key={h}>{h}</small>)}{d.heat.map((line,i)=><div style={{display:'contents'}} key={i}><small>{week[i]}</small>{line.map((v,h)=><span key={h} title={week[i]+' '+h+'시 · '+v+'개'} style={{background:shade(v,peak)}}>{v||''}</span>)}</div>)}</div></div>
 <div className="two-col block"><div><div className="toolbar spread"><h3>사용자별 채팅 변화</h3><button onClick={()=>csv('사용자-'+days+'일',d.trends.map(x=>({사용자:x.name,현재:x.recent,이전:x.previous,증감:delta(x)})))}>CSV</button></div>
 <div className="segmented">{['desc','asc'].map((s,i)=><button aria-pressed={sort===s} key={s} onClick={()=>order(s)}>{i?'감소순':'증가순'}</button>)}</div>
 <div className="rows scrollrows">{[...d.trends].sort((a,b)=>(delta(b)-delta(a))*(sort==='desc'?1:-1)).map(x=><div key={x.user_id}><a href={'#users/'+encodeURIComponent(x.user_id)}>{x.name}</a><strong>{x.previous} → {x.recent} ({delta(x)>0?'+':''}{delta(x)})</strong></div>)}{!d.trends.length&&<Empty/>}</div></div>
 <div><div className="toolbar spread"><h3>본방 경고 추이</h3><button disabled={!d.events.length} onClick={()=>csv('경고-'+days+'일',d.events.map(x=>({부여일:x.day,사유:x.reason,유효:x.active,개수:x.n})))}>CSV</button></div>
 <small>부여 {d.events.reduce((n,x)=>n+x.n,0)}회 · 이 중 취소 {d.events.reduce((n,x)=>n+(x.active?0:x.n),0)}회</small>
 <div className="scrollrows">{[...dates].map(([k,v])=><div className="barline" key={k}>{k.slice(5)}<meter min={0} max={Math.max(...dates.values())} value={v}/>{v}</div>)}
 <div className="rows">{[...reasons].sort((a,b)=>b[1]-a[1]).map(([k,v])=><div key={k}><span className="break">{k}</span><b>{v}회</b></div>)}</div></div></div></div></>}
 </Panel>
}
type Health={latency:number|null;alerts:Record<string,number>;logs:{at:string;area:string;kind:string}[];webhook:{count:number;errors:number;ms:number}}
export function HealthPanel(){
 const [rev,refresh]=useState(0),[q,set]=useState('')
 const r=useResource<Health>('console/health?deep='+!!rev,rev)
 const d=r.data, w=d?.webhook
 const logs=d?.logs.filter(x=>(x.kind+' '+x.area).toLowerCase().includes(q.toLowerCase()))
 return <Panel title="운영 알림" subtitle="서버 지표와 오류는 현재 프로세스 시작 이후 기준입니다." action={<button onClick={()=>refresh(rev+1)}>데이터 점검</button>}>
 {r.error?<ErrorState message={r.error}/>:!d||!w?<Loading/>:<><div className="mini-metrics">
 {Object.entries({'DB 응답':d.latency===null?'연결 실패':d.latency+' ms','웹훅 평균':w.ms.toFixed(1)+' ms','웹훅 오류율':w.count?(100*w.errors/w.count).toFixed(2)+'%':'요청 없음'}).map(([k,v])=><div key={k}><small>{k}</small><strong>{v}</strong></div>)}</div>
 <div className="rows">{Object.entries(d.alerts).map(([k,v])=><div key={k}>{k}<span className="chip warning">{v}건</span></div>)}</div>
 {!Object.keys(d.alerts).length&&<Notice text="현재 확인된 알림이 없습니다."/>}
 <details className="disclosure"><summary>오류 로그 · 최근 {d.logs.length}건</summary>
 <input placeholder="오류 종류 또는 영역 검색" value={q} onChange={e=>set(e.target.value)}/><small> {logs?.length}건</small>
 <div className="rows scrollrows">{logs?.map((x,i)=><div key={i}><strong>{x.area} · {x.kind}</strong><small>{dateTime(x.at)}</small></div>)}</div></details></>}</Panel>
}
export function Backups(){
 const [rev,refresh]=useState(0),[status,msg]=useState(''),[busy,wait]=useState(false),[label,set]=useState('')
 const r=useResource<{id:number;label:string;at:string;bytes:number}[]>('console/backups',rev)
 async function run(restore=0){
 if(restore&&!confirm('설정 백업 #'+restore+'을 복원할까요? 현재 설정은 자동 백업됩니다.'))return
 wait(true)
 try{await post('console/backups'+query({label:label.trim()||'운영 설정',restore}),{});refresh(rev+1);msg(restore?'복원했습니다.':'백업했습니다.');set('')}catch(e){msg((e as Error).message)}finally{wait(false)}
 }
 return <Panel title="설정 백업 · 복원" subtitle="직급, 권한, 쿨타임, 관리자방, 주간 보고, 소통, 환영, 키워드와 응답 이미지를 같은 DB에 보관합니다. 본방과 채팅 기록은 유지됩니다.">
 <div className="toolbar"><input placeholder="백업 이름" maxLength={80} value={label} onChange={e=>set(e.target.value)}/><button className="primary" disabled={busy} onClick={()=>run()}>현재 설정 백업</button></div><Notice text={status}/>
 {r.error&&<ErrorState message={r.error}/>}<div className="rows scrollrows">{r.data?.map(x=><div key={x.id}><span>#{x.id} {x.label}<small className="sub">{dateTime(x.at)} · {Math.ceil(x.bytes/1024)} KB</small></span><button disabled={busy} onClick={()=>run(x.id)}>복원</button></div>)}</div></Panel>
}
