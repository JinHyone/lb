import { Directory, Calendar, Timeline } from './Console'
import { useEffect, useState, useRef } from 'react'
import { Search, ChevronLeft, ChevronRight, UserRound, MessageSquare, ShieldAlert, Pencil } from 'lucide-react'
import { type User, type UserDetail, type Progress, type Edits, dateTime, number, post, query } from './api'
import { useResource } from './hooks'
import { ChatHistory } from './ChatHistory'
import { Empty, ErrorState, Field, Loading, Notice, Panel } from './ui'

function safeDecode(value: string) { try { return decodeURIComponent(value) } catch { return '' } }

export function UsersPage({ revision }: { revision: number }) {
  const advanced=location.hash==="#users/batch"
  const uid=location.hash==='#users/batch'?'':safeDecode(location.hash.split('/')[1]||'')
  const listScroll = useRef(0)
  const [search, setSearch] = useState('')
  const [term, setTerm] = useState('')
  const [status, setStatus] = useState('all')
  const [page, setPage] = useState(1)
  const [selected, setSelected] = useState<User | null>(uid?{user_id:uid,display_name:null,last_seen:"",alias:""}:null)
  useEffect(() => {
    const timer = setTimeout(() => { setTerm(search.trim()); setPage(1) }, 300)
    return () => clearTimeout(timer)
  }, [search])
  const list = useResource<{ users: User[]; more: boolean }>('users' + query({ q: term, status, page }), revision)
  return <>
    <div className="section-intro"><div><span className="eyebrow">COMMUNITY</span><h1>사용자 관리</h1><p>사용자 정보, 채팅 기록과 경고를 관리합니다.</p></div></div>
    <nav className="tabs route-tabs" aria-label="사용자 관리 메뉴"><a href="#users" aria-current={!advanced?'page':undefined}>개인별 관리</a><a href="#users/batch" aria-current={advanced?'page':undefined}>상세 검색 · 비교 · 일괄 관리</a></nav>
    {advanced?<Directory/>:<div className={'users-layout '+(selected?'has-selection':'')}>
      <Panel title="사용자 목록" className="user-list-panel">
        <div className="form-stack">
          <div className="search-box"><Search size={17}/><input aria-label="사용자 검색" value={search} onChange={e => setSearch(e.target.value)} placeholder="닉네임 또는 ID"/></div>
          <select aria-label="참여 상태" value={status} onChange={e => { setStatus(e.target.value); setPage(1) }}>
            <option value="all">전체 사용자</option><option value="active">현재 참여자</option><option value="inactive">참여 확인 안 됨</option>
          </select>
        </div>
        {list.loading ? <Loading/> : list.error ? <ErrorState message={list.error}/> : <>
          {!list.data?.users.length && <Empty>검색 결과가 없습니다.</Empty>}
          <div className="user-list">{list.data?.users.map(u => <button key={u.user_id} className={'user-row ' + (selected?.user_id === u.user_id ? 'selected' : '')}
            onClick={() => {
              if (selected?.user_id === u.user_id) return
              listScroll.current = window.scrollY
              setSelected(u); history.pushState(null,'','#users/'+encodeURIComponent(u.user_id))
              if (window.matchMedia('(max-width: 650px)').matches) window.scrollTo(0,0)
            }} aria-pressed={selected?.user_id === u.user_id}>
            <span className="avatar"><UserRound size={17}/></span><span className="user-name"><strong>{u.alias || u.display_name || '이름 미확인'}</strong>
              <small>{u.last_seen?.slice(0, 10) || '활동 없음'}</small></span>
          </button>)}</div>
        </>}
        <div className="pagination"><button aria-label="이전 페이지" disabled={page === 1} onClick={() => setPage(p => p - 1)}><ChevronLeft size={16}/></button>
          <span>{page} 페이지</span><button aria-label="다음 페이지" disabled={!list.data?.more} onClick={() => setPage(p => p + 1)}><ChevronRight size={16}/></button></div>
      </Panel>
      {selected ? <UserPanel key={selected.user_id} user={selected} onBack={()=>{setSelected(null);history.replaceState(null,'','#users');requestAnimationFrame(()=>window.scrollTo(0,listScroll.current))}}/> : <Panel className="select-placeholder"><Empty>왼쪽에서 사용자를 선택하세요.</Empty></Panel>}
    </div>}
  </>
}
function AccountStatus({uid}:{uid:string}) {
  const [rev,setRev]=useState(0),[busy,setBusy]=useState(false),[error,setError]=useState('')
  const r=useResource<{status:string|null;checked_at:string|null}>('user/account-status'+query({user_id:uid}),rev)
  async function check(){
    setBusy(true);setError('')
    try { await post('user/account-status/check'+query({user_id:uid}),{});setRev(n=>n+1) }
    catch(e){setError((e as Error).message)} finally{setBusy(false)}
  }
  const labels:Record<string,string>={available:'프로필 확인 가능',unavailable:'프로필 조회 불가',unknown:'확인 불확실'}
  return <div className="block form-stack"><div className="toolbar spread">
    <strong>LINE 계정 상태 · {r.data?.status?labels[r.data.status]:'미확인'}</strong>
    <button disabled={busy} onClick={()=>void check()}>{busy?'확인 중':'상태 확인'}</button></div>
    <small>최근 확인 · {dateTime(r.data?.checked_at)}. 조회 불가만으로 LINE 탈퇴를 확정할 수 없습니다.</small>
    {(error||r.error)&&<p className="error">{error||r.error}</p>}
  </div>
}
function UserPanel({ user, onBack }: { user: User; onBack: () => void }) {
  const uid = user.user_id
  const q = query({ user_id: uid })
  const [tab, setTab] = useState('profile')
  const [revision, setRevision] = useState(0)
  const [feedback, setFeedback] = useState('')
  function saved(message: string) { setFeedback(message); setRevision(r => r + 1) }
  const detail = useResource<UserDetail>('user' + q, revision)
  const progress = useResource<Progress>('progression' + q, revision)
  const edits = useResource<Edits>('user/edits' + q, revision)
  const name = edits.data?.alias || detail.data?.user.display_name || user.alias || user.display_name || '이름 미확인'
  return <Panel className="user-detail-panel">
    <button className="back-to-list" onClick={onBack}><ChevronLeft size={16}/> 사용자 목록</button>
    <div className="profile-heading"><span className="avatar large"><UserRound size={23}/></span><div><h2>{name}</h2><small className="break">{uid}</small></div></div>
    <div className="tabs" role="group" aria-label="사용자 상세">
      {[['profile', '프로필', UserRound], ['chat', '채팅 기록', MessageSquare], ['manage', '정보 수정 · 경고', ShieldAlert]].map(([id, label, Icon]) => {
        const I = Icon as typeof UserRound
        return <button key={String(id)} aria-pressed={tab === id} onClick={() => setTab(String(id))}><I size={15}/> {String(label)}</button>
      })}
    </div>
    {tab === 'chat' ? <ChatHistory uid={uid}/> : tab === 'manage' ? <>
      <Notice text={feedback}/>
      {edits.loading ? <Loading/> : edits.error ? <ErrorState message={edits.error}/> : edits.data &&
        <EditForm uid={uid} edits={edits.data} progress={progress.data} onSaved={() => saved('사용자 정보를 저장했습니다.')}/>}
      <WarningForm uid={uid} onSaved={() => saved('경고를 변경했습니다.')}/>
    </> : detail.loading ? <Loading/> : detail.error ? <ErrorState message={detail.error}/> : detail.data && <>
      {progress.loading ? <Loading/> : progress.error ? <Notice text="본방 통계를 불러올 수 없습니다."/> : progress.data && <div className="mini-metrics">
        <div><small>누적 채팅</small><strong>{number(progress.data.chat_total)}</strong></div>
        <div><small>레벨</small><strong>Lv. {number(progress.data.level)}</strong></div>
        <div><small>경험치</small><strong>{number(progress.data.total)}</strong></div>
      </div>}
      <div className="rows">
        <div><span>첫 기록</span><strong>{dateTime(detail.data.user.first_seen)}</strong></div>
        <div><span>최근 활동</span><strong>{dateTime(detail.data.user.last_seen)}</strong></div>
        <div><span>관리자 메모</span><strong className="break">{edits.data?.memo || '없음'}</strong></div>
      </div>
      {progress.data&&<Calendar p={progress.data}/>}
      <details className="disclosure"><summary>사용자 활동 기록</summary><Timeline uid={uid}/></details>
      <HistoryList title="닉네임 변경" items={detail.data.nicknames.map(n => n.old_name + ' → ' + n.new_name + ' · ' + dateTime(n.changed_at))}/>
      <AccountStatus uid={uid}/>
      <HistoryList title="입퇴장 기록" items={detail.data.membership.map(n => (n.chat_name || '대화방') + ' · ' + (n.event_type === 'joined' ? '입장' : '퇴장') + ' · ' + dateTime(n.occurred_at))}/>
      <HistoryList title="경고 기록" items={detail.data.warnings.map(n => (n.active ? '유효' : '취소') + ' · ' + dateTime(n.created_at) + ' · ' + (n.reason || '사유 미기록'))}/>
    </>}
  </Panel>
}
function HistoryList({ title, items }: { title: string; items: string[] }) {
  return <details className="disclosure"><summary>{title} <span className="chip">{items.length}</span></summary>
    {items.length ? items.map((v, i) => <p className="break" key={i}>{v}</p>) : <p className="muted">기록 없음</p>}</details>
}
function EditForm({ uid, edits, progress, onSaved }: { uid: string; edits: Edits; progress: Progress | null; onSaved: () => void }) {
  const [field, setField] = useState('alias')
  const [value, setValue] = useState(edits.alias)
  const [day, setDay] = useState(progress?.today || new Date().toISOString().slice(0, 10))
  const [reason, setReason] = useState('')
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const numeric = !['alias', 'memo'].includes(field)
  function changeField(f: string, date = day) {
    setField(f)
    setValue(({ alias: edits.alias, memo: edits.memo, total: progress?.chat_total, daily: progress?.days[date] || 0,
      xp: progress?.total, level: progress?.level } as Record<string, string | number | undefined>)[f]?.toString() || '')
  }
  async function save() {
    if (!reason.trim() || (numeric && (value === '' || !Number.isInteger(Number(value)) || Number(value) < 0))) { setStatus('값과 수정 사유를 확인하세요.'); return }
    if (!confirm('사용자 정보를 저장할까요?')) return
    setBusy(true); setStatus('')
    try { await post('user/edit', { user_id: uid, field, value, reason: reason.trim(), day: field === 'daily' ? day : null }); setReason(''); setStatus('저장했습니다.'); onSaved() }
    catch (e) { setStatus((e as Error).message) } finally { setBusy(false) }
  }
  return <div className="form-stack block">
    <h3><Pencil size={16}/> 사용자 정보 수정</h3>
    <Field label="수정 항목"><select value={field} onChange={e => changeField(e.target.value)}>
      <option value="alias">관리자 표시 이름</option><option value="memo">관리자 메모</option>
      {progress && <><option value="total">누적 채팅 수</option><option value="daily">날짜별 채팅 수</option><option value="xp">누적 경험치</option><option value="level">목표 레벨</option></>}
    </select></Field>
    {field === 'daily' && <Field label="날짜"><input type="date" value={day} max={progress?.today} onChange={e => { setDay(e.target.value); changeField(field, e.target.value) }}/></Field>}
    <Field label="새 값">{numeric ? <input type="number" min={field === 'level' ? 1 : 0} value={value} onChange={e => setValue(e.target.value)}/>
      : <textarea rows={field === 'memo' ? 4 : 1} value={value} maxLength={field === 'alias' ? 100 : 4000} onChange={e => setValue(e.target.value)}/>}</Field>
    <Field label="수정 사유"><input maxLength={500} value={reason} onChange={e => setReason(e.target.value)}/></Field>
    <button className="primary" disabled={busy} onClick={save}>변경 저장</button><Notice text={status}/>
    <HistoryList title="수정 이력" items={edits.audit.map(a => a.field + ' · ' + a.before_value + ' → ' + a.after_value + ' · ' + a.reason + ' · ' + dateTime(a.created_at))}/>
  </div>
}
function WarningForm({ uid, onSaved }: { uid: string; onSaved: () => void }) {
  const [amount, setAmount] = useState(1)
  const [reason, setReason] = useState('')
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  async function change(action: 'warn' | 'cancel') {
    if (!reason.trim() || !Number.isInteger(amount) || amount < 1 || amount > 100) { setStatus('개수(1~100)와 사유를 입력하세요.'); return }
    if (!confirm('본방 경고 ' + amount + '개를 ' + (action === 'warn' ? '부여' : '취소') + '할까요?')) return
    setBusy(true); setStatus('')
    try { await post('moderation', { user_id: uid, action, amount, reason: reason.trim() }); setReason(''); setAmount(1); setStatus('변경했습니다.'); onSaved() }
    catch (e) { setStatus((e as Error).message) } finally { setBusy(false) }
  }
  return <div className="form-stack block"><h3><ShieldAlert size={16}/> 본방 경고 관리</h3>
    <Field label="경고 개수"><input type="number" min={1} max={100} value={amount} onChange={e => setAmount(Number(e.target.value))}/></Field>
    <Field label="변경 사유"><input maxLength={500} value={reason} onChange={e => setReason(e.target.value)}/></Field>
    <div className="toolbar"><button className="danger" disabled={busy} onClick={() => change('warn')}>경고 부여</button>
      <button disabled={busy} onClick={() => change('cancel')}>최근 경고 취소</button></div><Notice text={status}/>
  </div>
}
