import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { request, post, query, dateTime, type User } from './api'
import { useResource } from './hooks'
import { Panel, Field, Notice, Loading, ErrorState, Empty } from './ui'

type Activity = { male_min: number; female_min: number; male_emojis: string[]; female_emojis: string[] }
type Room = { id: string; name: string }
type Welcome = { enabled?: boolean; message?: string }
type Config = { rooms: Room[]; main: string | null; admin: string | null; weekly: boolean
  welcomes: Record<string, Welcome>; activity: Activity; roles: Record<string,string>
  assignable_roles: string[]; commands: Record<string,string>; fixed: Record<string,string>
  cooldowns: Record<string,number>; image_upload: boolean }
type ReplyItem = { type: 'text'|'sticker'|'image'; text?: string; package?: string; sticker?: string; image?: string; media_key?: string }
type Reply = { keyword: string; items: ReplyItem[] }
type ReportKind = 'weekly'|'activity'|'low'|'warnings'|'alerts'|'membership'|'stats'|'mentions'
type Report = { kind: ReportKind; date?: string; total?: number; day_count?: number; users?: number; rows?: Record<string,unknown>[]; payload?: { kind: string; args: unknown[]; [key:string]: unknown } }

const sections = [['rooms','대화방'], ['activity','소통 기준'], ['roles','역할 · 권한'], ['cooldowns','쿨타임'],
  ['replies','자동 응답'], ['reports','보고서'], ['tools','도구 · 이력']] as const
type Section = typeof sections[number][0]

function useAction(refresh: () => void) {
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  async function run(action: () => Promise<unknown>, message = '저장했습니다.', reload = true) {
    setBusy(true); setStatus('')
    try { await action(); setStatus(message); if (reload) refresh() }
    catch (e) { setStatus((e as Error).message) }
    finally { setBusy(false) }
  }
  return { status, busy, run }
}
type Action = ReturnType<typeof useAction>
function Save({ action, children = '저장' }: { action: Action; children?: ReactNode }) {
  return <button className="primary" disabled={action.busy} type="submit">{action.busy ? '처리 중' : children}</button>
}
function RoomSelect({ rooms, value, set, empty = '미설정' }: { rooms: Room[]; value: string; set: (v:string)=>void; empty?: string }) {
  return <select value={value} onChange={e=>set(e.target.value)}><option value="">{empty}</option>
    {rooms.map(r=><option key={r.id} value={r.id}>{r.name}</option>)}</select>
}
function Rooms({ c, refresh }: { c: Config; refresh: ()=>void }) {
  const [main,setMain]=useState(c.main||''); const [admin,setAdmin]=useState(c.admin||'')
  const [weekly,setWeekly]=useState(c.weekly); const [room,setRoom]=useState(c.main||c.rooms[0]?.id||'')
  const [welcome,setWelcome]=useState<Welcome>(c.welcomes[room]||{})
  const a=useAction(refresh)
  function selectRoom(v:string) { setRoom(v); setWelcome(c.welcomes[v]||{}) }
  function change(kind:'main'|'admin'|'weekly', value:string|boolean|null) {
    if (kind==='main' && !confirm('본방 설정을 변경할까요? 기존 누적 통계는 유지됩니다.')) return
    void a.run(()=>post('ops/rooms',{kind,value}))
  }
  return <>
    <Panel title="대화방 설정" subtitle="기록된 대화방에서 본방과 보고서 전송 대화방을 지정합니다.">
      <div className="ops-grid">
        <form className="form-stack" onSubmit={e=>{e.preventDefault();change('main',main||null)}}>
          <Field label="본방"><RoomSelect rooms={c.rooms} value={main} set={setMain}/></Field><Save action={a}/>
        </form>
        <form className="form-stack" onSubmit={e=>{e.preventDefault();change('admin',admin||null)}}>
          <Field label="관리자방"><RoomSelect rooms={c.rooms} value={admin} set={setAdmin}/></Field><Save action={a}/>
        </form>
      </div>
      <form className="ops-inline block" onSubmit={e=>{e.preventDefault();change('weekly',weekly)}}>
        <label className="check"><input type="checkbox" checked={weekly} onChange={e=>setWeekly(e.target.checked)}/> 자동 주간 보고</label><Save action={a}/>
      </form>
    </Panel>
    <Panel title="입장 환영 메시지">
      {c.rooms.length ? <form className="form-stack" onSubmit={e=>{e.preventDefault();void a.run(()=>post('ops/welcome',{room,enabled:!!welcome.enabled,message:welcome.message||''}))}}>
        <Field label="대화방"><RoomSelect rooms={c.rooms} value={room} set={selectRoom} empty="대화방 선택"/></Field>
        <label className="check"><input type="checkbox" checked={!!welcome.enabled} onChange={e=>setWelcome({...welcome,enabled:e.target.checked})}/> 환영 메시지 사용</label>
        <Field label="환영 문구"><textarea maxLength={4500} value={welcome.message||''} onChange={e=>setWelcome({...welcome,message:e.target.value})} placeholder="{이름}님, 환영합니다!"/></Field>
        <small>{'{이름}'}과 {'{user_id}'}를 사용할 수 있습니다.</small>
        <button className="primary" disabled={a.busy||!room}>환영 설정 저장</button>
      </form> : <Empty>기록된 대화방이 없습니다.</Empty>}
    </Panel><Notice text={a.status}/>
  </>
}
function ActivitySettings({c,refresh}:{c:Config;refresh:()=>void}) {
  const [v,setV]=useState(c.activity)
  const [male,setMale]=useState(v.male_emojis.join(', ')); const [female,setFemale]=useState(v.female_emojis.join(', '))
  const a=useAction(refresh)
  const split=(s:string)=>s.split(',').map(x=>x.trim()).filter(Boolean)
  return <Panel title="소통미달 기준" subtitle="본방의 소통미달 판정과 개인 소통 안내에 적용합니다.">
    <form className="form-stack" onSubmit={e=>{e.preventDefault();void a.run(()=>post('ops/activity',{...v,male_emojis:split(male),female_emojis:split(female)}))}}>
      <div className="ops-grid">
        {(['male','female'] as const).map(k=><div className="form-stack" key={k}>
          <Field label={k==='male'?'남성 하루 기준':'여성 하루 기준'}><input type="number" min={1} max={100000} required value={k==='male'?v.male_min:v.female_min} onChange={e=>setV({...v,[k+'_min']:Number(e.target.value)})}/></Field>
          <Field label="닉네임 이모티콘"><input value={k==='male'?male:female} onChange={e=>k==='male'?setMale(e.target.value):setFemale(e.target.value)}/></Field>
        </div>)}
      </div><small>이모티콘은 쉼표로 구분합니다. 두 그룹에 같은 이모티콘을 지정할 수 없습니다.</small>
      <Save action={a}/><Notice text={a.status}/>
    </form></Panel>
}
function Roles({c,refresh}:{c:Config;refresh:()=>void}) {
  const [role,setRole]=useState(Object.keys(c.roles)[0]); const [emoji,setEmoji]=useState(c.roles[role]||'')
  const a=useAction(refresh)
  return <Panel title="역할 이모티콘">
    <form className="form-stack" onSubmit={e=>{e.preventDefault();void a.run(()=>post('ops/role',{role,emoji}))}}>
      <Field label="직급"><select value={role} onChange={e=>{setRole(e.target.value);setEmoji(c.roles[e.target.value]||'')}}>
        {Object.keys(c.roles).map(r=><option key={r}>{r}</option>)}</select></Field>
      <Field label="이모티콘"><input maxLength={16} value={emoji} onChange={e=>setEmoji(e.target.value)} placeholder="비우면 초기화"/></Field>
      <Save action={a}/><Notice text={a.status}/>
    </form>
  </Panel>
}
type AccessState = {
  user: { user_id:string; display_name:string|null; display_name_updated_at:string|null; last_seen:string|null }
  roles: string[]; admin:boolean; permission_manager:boolean
  main_configured:boolean; membership:{event_type:string;occurred_at:string}|null; warning_count:number|null
  commands: Record<string,{allowed:boolean; source:string}>
}
function Access({c}:{c:Config}) {
  const [scope,setScope]=useState<'role'|'user'>('role'); const [role,setRole]=useState(c.assignable_roles[0])
  const [search,setSearch]=useState(''); const [term,setTerm]=useState(''); const [uid,setUid]=useState('')
  const [command,setCommand]=useState(Object.keys(c.commands).find(k=>k===decodeURIComponent(location.hash.split('/')[2]||'닉'))||Object.keys(c.commands)[0])
  const [enabled,setEnabled]=useState('default'); const [revision,setRevision]=useState(0)
  const [filter,setFilter]=useState(''); const [refreshing,setRefreshing]=useState(false)
  const [refreshMessage,setRefreshMessage]=useState('')
  const a=useAction(()=>setRevision(n=>n+1))
  useEffect(()=>{
    const timer=setTimeout(()=>setTerm(search.trim()),300)
    return ()=>clearTimeout(timer)
  },[search])
  const users=useResource<{users:User[];more:boolean}>(!uid&&term.length>=2?'users'+query({q:term}):null)
  const subject=scope==='role'?role:uid
  const rules=useResource<Record<string,boolean>>(subject?'ops/access'+query({scope,subject}):null,revision)
  const state=useResource<AccessState>(uid?'ops/access-state'+query({user_id:uid}):null,revision)
  const current=state.data?.user.user_id===uid?state.data:null
  const key=c.commands[command]
  const explicit=rules.data?.[key]
  useEffect(()=>{
    setEnabled(explicit===true?'true':explicit===false?'false':'default')
  },[explicit,subject,key])
  async function refreshProfile() {
    setRefreshing(true);setRefreshMessage('')
    try {
      await post('ops/access-state/refresh'+query({user_id:uid}),{})
      setRevision(n=>n+1);setRefreshMessage('LINE 프로필을 갱신했습니다.')
    } catch(e) { setRefreshMessage((e as Error).message) }
    finally { setRefreshing(false) }
  }
  const seen=new Set<string>()
  const entries=Object.entries(c.commands).sort(([a],[b])=>a.localeCompare(b,'ko')).filter(([,k])=>{
    if(seen.has(k)) return false
    seen.add(k); return true
  })
  const selected=current?.commands[key]
  const sim=useResource<{allowed:boolean;source:string}>(current&&subject?'console/simulate'+query({uid,scope,subject,key,value:enabled}):null,revision)
  return <Panel title="명령어 권한" subtitle="개인 설정이 직급 설정보다 우선합니다. 기본은 개별 설정을 제거합니다.">
    <div className="form-stack">
      <div className="segmented">{(['role','user'] as const).map(s=><button type="button" key={s} aria-pressed={scope===s} onClick={()=>setScope(s)}>{s==='role'?'직급별':'개인별'}</button>)}</div>
      {scope==='role'&&<Field label="직급"><select value={role} onChange={e=>setRole(e.target.value)}>{c.assignable_roles.map(r=><option key={r}>{r}</option>)}</select></Field>}
      <Field label={scope==='role'?'사용자 권한 미리 보기':'사용자 검색'}><input value={search} onChange={e=>{
        setSearch(e.target.value);setUid('');setRefreshMessage('')
      }} placeholder="닉네임 또는 ID, 2자 이상"/></Field>
      {!uid&&(users.loading?<Loading/>:users.error?<ErrorState message={users.error}/>:users.data?.users.map(u=>
        <button type="button" key={u.user_id} onClick={()=>{setUid(u.user_id);setSearch(u.display_name||u.user_id);setRefreshMessage('')}}>
          {u.alias||u.display_name||'이름 미확인'} · {u.user_id}</button>))}
      {uid&&state.loading&&<Loading/>}
      {uid&&state.error&&<ErrorState message={state.error}/>}
      {current&&<div className="ops-item form-stack">
        <div className="toolbar spread"><strong>{current.user.display_name||'닉네임 미확인'}</strong>
          <button disabled={refreshing} onClick={()=>void refreshProfile()}>{refreshing?'확인 중':'LINE 프로필 갱신'}</button></div>
        <small className="break">{current.user.user_id}</small>
        <div className="chips">{current.roles.length?current.roles.map(r=><span className="chip" key={r}>{r}</span>):<span className="chip">감지된 직급 없음</span>}
          {current.admin&&<span className="chip">관리자 권한</span>}
          {current.permission_manager&&<span className="chip">권한 관리 가능</span>}</div>
        <small>닉네임 확인 · {dateTime(current.user.display_name_updated_at)} · 최근 활동 · {dateTime(current.user.last_seen)}</small>
        <div className="rows">
          <div><span>본방 입퇴장 기록</span><strong>{!current.main_configured?'본방 미설정':current.membership?
            (current.membership.event_type==='joined'?'입장':'퇴장')+' · '+dateTime(current.membership.occurred_at):'기록 없음'}</strong></div>
          <div><span>본방 유효 경고</span><strong>{current.warning_count===null?'확인 불가':current.warning_count+'회'}</strong></div>
        </div>
        <Notice text={refreshMessage}/>
      </div>}
      <form className="form-stack block" onSubmit={e=>{e.preventDefault();void a.run(()=>post('ops/access',{scope,subject,command:key,enabled:enabled==='default'?null:enabled==='true'}))}}>
        <Field label="명령어"><select value={command} onChange={e=>setCommand(e.target.value)}>
          {Object.keys(c.commands).sort().map(k=><option key={k} value={k}>/{k}</option>)}</select></Field>
        {current&&<div className="rows"><div><span>사용자 현재 권한</span><strong className={selected?.allowed?'access-yes':'access-no'}>
          {selected?(selected.allowed?'허용':'차단')+' · '+selected.source:'확인 불가'}</strong></div></div>}
        {rules.error?<ErrorState message={rules.error}/>:<small>선택한 {scope==='role'?'직급':'개인'} 설정 · {rules.loading?'조회 중':explicit===true?'허용':explicit===false?'차단':'기본'}</small>}
        <Field label="변경할 권한"><select value={enabled} onChange={e=>setEnabled(e.target.value)}>
          <option value="true">허용</option><option value="false">차단</option><option value="default">기본</option></select></Field>
        {current&&(sim.error?<ErrorState message={sim.error}/>:sim.data&&<div className="rows"><div><span>저장 후 예상 권한</span><strong>{sim.data.allowed?'허용':'차단'} · {sim.data.source}</strong></div></div>)}
        <button className="primary" disabled={!subject||rules.loading||!!rules.error||a.busy}>권한 저장</button><Notice text={a.status}/>
      </form>
      {current&&<details className="disclosure"><summary>사용자의 전체 명령어 권한</summary>
        <input aria-label="권한 목록 검색" placeholder="명령어 검색" value={filter} onChange={e=>setFilter(e.target.value)}/>
        <div className="access-list">{entries.filter(([label])=>label.includes(filter)).map(([label,k])=><div key={k}>
          <span>/{label}</span><strong className={current.commands[k]?.allowed?'access-yes':'access-no'}>
            {current.commands[k]?.allowed?'허용':'차단'} · {current.commands[k]?.source||'확인 불가'}</strong>
        </div>)}</div>
      </details>}
    </div><p className="muted">권한설정은 방장·부방장·관리자 전용입니다.</p>
  </Panel>
}

function Cooldowns({c,refresh}:{c:Config;refresh:()=>void}) {
  const [command,setCommand]=useState(Object.keys(c.cooldowns)[0]); const [minutes,setMinutes]=useState(c.cooldowns[command]/60)
  const a=useAction(refresh)
  return <Panel title="명령어별 쿨타임" subtitle="분 단위로 설정합니다. 0분은 제한 없음입니다.">
    <form className="form-stack" onSubmit={e=>{e.preventDefault();void a.run(()=>post('ops/cooldown',{command,minutes}))}}>
      <Field label="명령어"><select value={command} onChange={e=>{setCommand(e.target.value);setMinutes(c.cooldowns[e.target.value]/60)}}>
        {Object.keys(c.cooldowns).sort().map(k=><option key={k} value={k}>/{k}</option>)}</select></Field>
      <Field label="시간 (분)"><input type="number" min={0} max={10080} step={1} required value={minutes} onChange={e=>setMinutes(Number(e.target.value))}/></Field>
      <Save action={a}/><Notice text={a.status}/>
    </form>
  </Panel>
}
function readFile(file: File): Promise<string> {
  return new Promise((resolve,reject)=>{
    const reader=new FileReader()
    reader.onload=()=>resolve(String(reader.result).split(',')[1]||'')
    reader.onerror=()=>reject(new Error('파일을 읽지 못했습니다.'))
    reader.readAsDataURL(file)
  })
}
function ReplyImage({item}:{item:ReplyItem}) {
  const [src,setSrc]=useState('')
  useEffect(()=>{
    if (!item.media_key || item.image) return
    let url='', cancelled=false
    request<Blob>('ops/reply-image/'+encodeURIComponent(item.media_key)).then(blob=>{
      if (!cancelled) { url=URL.createObjectURL(blob);setSrc(url) }
    }).catch(()=>{})
    return ()=>{cancelled=true;if(url) URL.revokeObjectURL(url)}
  },[item.media_key,item.image])
  const image=item.image?'data:image/jpeg;base64,'+item.image:src
  return image?<img className="reply-preview" src={image} alt="응답 이미지 미리보기"/>:null
}
function Replies({c}:{c:Config}) {
  const [rev,setRev]=useState(0); const list=useResource<Reply[]>('ops/replies',rev)
  const [keyword,setKeyword]=useState(''); const [editing,setEditing]=useState('')
  const [items,setItems]=useState<ReplyItem[]>([{type:'text',text:''}])
  const a=useAction(()=>{setRev(n=>n+1);setKeyword('');setEditing('');setItems([{type:'text',text:''}])})
  const [filter,setFilter]=useState('')
  function update(i:number,item:ReplyItem) { setItems(old=>old.map((x,j)=>i===j?item:x)) }
  function edit(r:Reply) { setEditing(r.keyword);setKeyword(r.keyword);setItems(r.items.map(x=>({...x}))) }
  async function upload(i:number,file?:File) {
    if (!file) return
    if (!['image/jpeg','image/png'].includes(file.type)||file.size>10*1024*1024) { alert('10MB 이하 JPEG·PNG 파일을 선택하세요.');return }
    try { const image=await readFile(file);setItems(old=>old.map((x,j)=>i===j?{type:'image',image}:x)) }
    catch (e) { alert((e as Error).message) }
  }
  return <>
    <Panel title="자동 응답 목록" subtitle="등록한 키워드는 모든 방에서 작동합니다.">
      <input aria-label="키워드 검색" placeholder="키워드 검색" value={filter} onChange={e=>setFilter(e.target.value)}/>
      {list.loading?<Loading/>:list.error?<ErrorState message={list.error}/>:!list.data?.length?<Empty/>:
        <div className="rows">{list.data.filter(r=>r.keyword.includes(filter)).map(r=><div key={r.keyword}><span><strong>{r.keyword}</strong> · {r.items.length}개 응답</span>
          <span className="toolbar"><button onClick={()=>edit(r)}>수정</button><button className="danger" disabled={a.busy} onClick={()=>{
            if(confirm('이 키워드 응답을 모든 방에서 삭제할까요?')) void a.run(()=>post('ops/replies/delete',{keyword:r.keyword}),'삭제했습니다.')
          }}>삭제</button></span></div>)}</div>}
    </Panel>
    <Panel title={editing?'자동 응답 수정':'자동 응답 등록'}>
      <form className="form-stack" onSubmit={e=>{e.preventDefault();void a.run(()=>post('ops/replies',{keyword,items}),'응답을 저장했습니다.')}}>
        <Field label="키워드"><input required maxLength={100} readOnly={!!editing} value={keyword} onChange={e=>setKeyword(e.target.value)}/></Field>
        {items.map((item,i)=><div className="ops-item form-stack" key={i}>
          <div className="toolbar spread"><strong>응답 {i+1}</strong><button type="button" disabled={items.length===1} onClick={()=>setItems(items.filter((_,j)=>i!==j))}>제거</button></div>
          <Field label="유형"><select value={item.type} onChange={e=>update(i,{type:e.target.value as ReplyItem['type']})}>
            <option value="text">텍스트</option><option value="sticker">LINE 스티커</option><option value="image" disabled={!c.image_upload}>이미지</option></select></Field>
          {item.type==='text'&&<Field label="문구"><textarea required maxLength={4500} value={item.text||''} onChange={e=>update(i,{...item,text:e.target.value})}/></Field>}
          {item.type==='sticker'&&<div className="ops-grid">
            <Field label="패키지 ID"><input required pattern="[0-9]+" value={item.package||''} onChange={e=>update(i,{...item,package:e.target.value})}/></Field>
            <Field label="스티커 ID"><input required pattern="[0-9]+" value={item.sticker||''} onChange={e=>update(i,{...item,sticker:e.target.value})}/></Field></div>}
          {item.type==='image'&&<><ReplyImage item={item}/><small>{item.media_key?'기존 이미지 유지':'JPEG·PNG 최대 10MB'}</small>
            <input type="file" accept="image/jpeg,image/png" onChange={e=>void upload(i,e.target.files?.[0])}/></>}
        </div>)}
        {!c.image_upload&&<small>이미지 응답은 공개 HTTPS 주소 설정 후 사용할 수 있습니다.</small>}
        <div className="toolbar"><button type="button" disabled={items.length>=5} onClick={()=>setItems([...items,{type:'text',text:''}])}>응답 추가</button>
          <Save action={a}/><button type="button" onClick={()=>{setEditing('');setKeyword('');setItems([{type:'text',text:''}])}}>초기화</button></div>
      </form><Notice text={a.status}/>
    </Panel>
  </>
}
function Reports({c}:{c:Config}) {
  const [kind,setKind]=useState<ReportKind>('weekly'); const [period,setPeriod]=useState('current')
  const [days,setDays]=useState(7); const [offset,setOffset]=useState(0); const [room,setRoom]=useState('')
  const [path,setPath]=useState<string|null>(null); const [rev,setRev]=useState(0)
  const result=useResource<Report>(path,rev)
  function load(e:FormEvent) { e.preventDefault();setPath('ops/report'+query({kind,period,days,offset,room:room||undefined}));setRev(n=>n+1) }
  return <>
    <Panel title="보고서 조회"><form className="form-stack" onSubmit={load}>
      <Field label="보고서"><select value={kind} onChange={e=>{setKind(e.target.value as ReportKind);setPath(null)}}>
        <option value="stats">본방 통계</option><option value="weekly">활동 분석</option><option value="activity">시간대별 분석</option><option value="low">소통미달</option>
        <option value="warnings">경고 현황</option><option value="alerts">경고주의</option><option value="membership">입퇴장</option><option value="mentions">멘션 기록</option></select></Field>
      {kind==='weekly'&&<Field label="기간"><select value={period} onChange={e=>setPeriod(e.target.value)}>
        <option value="current">이번 주</option><option value="last">지난주</option><option value="month">최근 30일</option></select></Field>}
      {kind==='activity'&&<Field label="최근 일수"><input type="number" min={1} max={90} value={days} onChange={e=>setDays(Number(e.target.value))}/></Field>}
      {(kind==='low'||kind==='stats')&&<Field label="며칠 전"><input type="number" min={0} max={365} value={offset} onChange={e=>setOffset(Number(e.target.value))}/></Field>}
      {(kind==='membership'||kind==='mentions')&&<Field label="대화방"><RoomSelect rooms={c.rooms} value={room} set={setRoom} empty="전체 대화방"/></Field>}
      <button className="primary" disabled={result.loading}>조회</button>
    </form></Panel>
    {result.loading?<Loading/>:result.error?<ErrorState message={result.error}/>:result.data&&<ReportView report={result.data}/>}
  </>
}
function ReportView({report:r}:{report:Report}) {
  const args=r.payload?.args||[]
  if (r.kind==='weekly'&&r.payload) {
    const [name,period,total,previous,users,days,top,joins,leaves,warnings]=args
    const series=days as [string,number][]; const ranked=top as [string,number][]
    return <Panel title={String(name)+' · '+String(period)}>
      <div className="mini-metrics">{[['채팅',total],['이전 기간',previous],['활동 인원',users],['입장',joins],['퇴장',leaves],['경고',warnings]].map(([k,v])=>
        <div key={String(k)}><small>{String(k)}</small><strong>{String(v)}</strong></div>)}</div>
      <div className="block"><h3>기간별 채팅</h3><div className="ops-bars">{series.map(([label,n])=><div key={label}><span>{label}</span>
        <i style={{width:Math.max(1,n/Math.max(1,...series.map(x=>x[1]))*100)+'%'}}/><strong>{n}</strong></div>)}</div></div>
      <div className="rows block">{ranked.map(([label,n])=><div key={label}><span>{label}</span><strong>{n}개</strong></div>)}</div>
    </Panel>
  }
  if (r.kind==='activity'&&r.payload) {
    const counts=args[2] as number[]
    return <Panel title={String(args[0])+' · 시간대별 채팅'}><div className="rows">{counts.map((n,i)=><div key={i}>
      <span>{String(i*3).padStart(2,'0')}시</span><strong>{n}개</strong></div>)}</div></Panel>
  }
  const rows=r.rows||[]
  return <Panel title={r.date||'조회 결과'}>{r.kind==='stats'&&<div className="mini-metrics">
    <div><small>누적 채팅</small><strong>{r.total?.toLocaleString('ko-KR')}</strong></div>
    <div><small>선택일 채팅</small><strong>{r.day_count?.toLocaleString('ko-KR')}</strong></div>
    <div><small>선택일 활동 인원</small><strong>{r.users?.toLocaleString('ko-KR')}</strong></div>
  </div>}{!rows.length?<Empty/>:<div className="rows">{rows.map((row,i)=>
    <div key={i}><span>{r.kind==='mentions'?<>{String(row.sender_name||row.sender_id)} → {String(row.target_name||row.target_id||'전체')}<small className="break"> · {String(row.original_text||'')}</small></>:String(row.name||row.display_name||row.user_id||row.target_id||'이름 미확인')}
      {!!row.chat_name&&<small> · {String(row.chat_name)}</small>}</span><strong>
      {r.kind==='mentions'?dateTime(String(row.created_at)):r.kind==='low'?String(row.count)+' / '+String(row.threshold)+'개':r.kind==='stats'?String(row.count)+'개':(r.kind==='warnings'||r.kind==='alerts')?String(row.count)+'회':
        (row.event_type==='joined'?'입장':'퇴장')+' · '+dateTime(String(row.occurred_at))}
    </strong></div>)}</div>}</Panel>
}
function Tools({c}:{c:Config}) {
  const [gender,setGender]=useState('남자'); const [name,setName]=useState(''); const [age,setAge]=useState('09')
  const [style,setStyle]=useState('바닐라'); const [nick,setNick]=useState(''); const [rev,setRev]=useState(0)
  const [commandSearch,setCommandSearch]=useState('')
  const logs=useResource<{action:string;target:string;created_at:string}[]>('ops/audit',rev)
  const a=useAction(()=>setRev(n=>n+1))
  async function download() {
    if (!confirm('전체 DB에는 채팅과 사용자 정보가 포함됩니다. JSON으로 내려받을까요?')) return
    await a.run(async()=>{
      const blob=await request<Blob>('ops/export',{method:'POST'})
      const url=URL.createObjectURL(blob);const link=document.createElement('a');link.href=url;link.download='database.json';link.click()
      setTimeout(()=>URL.revokeObjectURL(url),1000)
    },'내보내기를 완료했습니다.')
  }
  return <>
    <Panel title="닉네임 생성"><form className="form-stack" onSubmit={e=>{e.preventDefault();void a.run(async()=>{
      const res=await post<{nickname:string}>('ops/nickname',{arguments:[gender,name,age,style].join(' ')})
      setNick(res.nickname)
    },'닉네임을 생성했습니다.',false)}}>
      <div className="ops-grid">
        <Field label="성별"><select value={gender} onChange={e=>setGender(e.target.value)}><option>남자</option><option>여자</option></select></Field>
        <Field label="이름"><input required maxLength={20} value={name} onChange={e=>setName(e.target.value)}/></Field>
        <Field label="나이 두 자리"><input required pattern="[0-9]{2}" maxLength={2} value={age} onChange={e=>setAge(e.target.value)}/></Field>
        <Field label="성향"><select value={style} onChange={e=>setStyle(e.target.value)}>{['돔','스위치','섭','바닐라'].map(s=><option key={s}>{s}</option>)}</select></Field>
      </div><button className="primary" disabled={a.busy}>생성</button>
      {nick&&<div className="toolbar"><strong>{nick}</strong><button type="button" onClick={()=>void a.run(()=>navigator.clipboard.writeText(nick),'복사했습니다.',false)}>복사</button></div>}
    </form></Panel>
    <Panel title="명령어 목록">
      <input aria-label="명령어 검색" placeholder="명령어 검색" value={commandSearch} onChange={e=>setCommandSearch(e.target.value)}/>
      <div className="chips">{Object.keys({...c.commands,...c.fixed}).filter(k=>k.includes(commandSearch.replace(/^\//,''))).sort().map(k=>
        <span className="chip" key={k}>{k.startsWith('/')?k:'/'+k}</span>)}</div>
    </Panel>
    <Panel title="데이터베이스 내보내기" subtitle="사용자 정보와 채팅 기록을 포함한 전체 JSON입니다. 안전한 위치에 보관하세요.">
      <button disabled={a.busy} onClick={()=>void download()}>JSON 내려받기</button><Notice text={a.status}/>
    </Panel>
    <Panel title="설정 변경 이력" action={<button onClick={()=>setRev(n=>n+1)}>새로고침</button>}>
      {logs.loading?<Loading/>:logs.error?<ErrorState message={logs.error}/>:!logs.data?.length?<Empty/>:
        <div className="rows">{logs.data.map((l,i)=><div key={i}><span><strong>{l.action}</strong><small> · {l.target}</small></span><small>{dateTime(l.created_at)}</small></div>)}</div>}
    </Panel>
  </>
}
export function BotOpsPage({revision}:{revision:number}) {
  const [section,setSection]=useState<Section>(sections.find(([id])=>id===location.hash.split('/')[1])?.[0]||'rooms'); const [local,setLocal]=useState(0)
  const config=useResource<Config>('ops/config',revision+local)
  const [notice,setNotice]=useState('')
  const refresh=()=>{setNotice('변경 사항을 반영했습니다.');setLocal(n=>n+1)}
  return <>
    <div className="section-intro"><div><span className="eyebrow">BOT OPERATIONS</span><h1>봇 운영</h1><p>명령어 설정과 운영 보고서를 대시보드에서 관리합니다.</p></div>
      <button onClick={()=>{setNotice('');setLocal(n=>n+1)}}>새로고침</button></div>
    <Notice text={notice}/>
    <div className="tabs" aria-label="봇 운영 메뉴">{sections.map(([id,label])=><button key={id} aria-pressed={section===id} onClick={()=>setSection(id)}>{label}</button>)}</div>
    {config.loading?<Loading/>:config.error?<ErrorState message={config.error}/>:config.data&&
      <div className="ops-content" key={local+'-'+section}>
        {section==='rooms'&&<Rooms c={config.data} refresh={refresh}/>}
        {section==='activity'&&<ActivitySettings c={config.data} refresh={refresh}/>}
        {section==='roles'&&<><Roles c={config.data} refresh={refresh}/><Access c={config.data}/></>}
        {section==='cooldowns'&&<Cooldowns c={config.data} refresh={refresh}/>}
        {section==='replies'&&<Replies c={config.data}/>}
        {section==='reports'&&<Reports c={config.data}/>}
        {section==='tools'&&<Tools c={config.data}/>}
      </div>}
  </>
}
