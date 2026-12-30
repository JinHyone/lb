import { lazy, Suspense, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { LayoutDashboard, Users, ChartNoAxesCombined, Trophy, ClipboardList, Settings2, MessagesSquare, LogOut, Menu, ShieldCheck, ArrowRight, Bot, X, type LucideIcon } from 'lucide-react'
import { request, setLoginToken, setSession, type Summary } from './api'
import { Loading } from './ui'
import './style.css'
import { QuickSearch } from './QuickSearch'

const BotOpsPage = lazy(() => import('./BotOps').then(m => ({ default: m.BotOpsPage })))
const Overview = lazy(() => import('./Analytics').then(m => ({ default: m.Overview })))
const ActivityPage = lazy(() => import('./Analytics').then(m => ({ default: m.ActivityPage })))
const ChatExplorer = lazy(() => import('./ChatExplorer').then(m => ({ default: m.ChatExplorer })))
const UsersPage = lazy(() => import('./Users').then(m => ({ default: m.UsersPage })))
const LevelsPage = lazy(() => import('./Operations').then(m => ({ default: m.LevelsPage })))
const AuditPage = lazy(() => import('./Operations').then(m => ({ default: m.AuditPage })))
const SystemPage = lazy(() => import('./Operations').then(m => ({ default: m.SystemPage })))

const pages = [
  { id: 'overview', title: '운영 현황', icon: LayoutDashboard },
  { id: 'bot', title: '봇 운영', icon: Bot },
  { id: 'users', title: '사용자 관리', icon: Users },
  { id: 'chat', title: '채팅 기록', icon: MessagesSquare },
  { id: 'activity', title: '활동 분석', icon: ChartNoAxesCombined },
  { id: 'levels', title: '레벨 순위', icon: Trophy },
  { id: 'audit', title: '관리 기록', icon: ClipboardList },
  { id: 'system', title: '시스템 · 설정', icon: Settings2 }
] as const
type Page = typeof pages[number]['id']
function currentPage(): Page {
  const hash = location.hash.slice(1).split('/')[0]
  return pages.find(p => p.id === hash)?.id || 'overview'
}
function Brand() {
  return <div className="brand"><span className="brand-mark"><span/><span/><span/></span><div><strong>Neverland</strong><small>관리자 콘솔</small></div></div>
}
function Login({ onLogin }: { onLogin: () => void }) {
  const [value, setValue] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function login(e: React.FormEvent) {
    e.preventDefault()
    if (!value.trim()) { setError('관리자 토큰을 입력하세요.'); return }
    setBusy(true); setError(''); setLoginToken(value.trim())
    try { await request<Summary>('summary'); setSession(value.trim()); onLogin() }
    catch (e) { setLoginToken(''); setError((e as Error).message) } finally { setBusy(false) }
  }
  return <div className="login-screen">
    <div className="login-art" aria-hidden="true"><div className="orbit orbit-one"/><div className="orbit orbit-two"/><div className="orbit orbit-three"/></div>
    <div className="login-card"><Brand/><div className="login-heading"><span className="eyebrow">ADMIN ACCESS</span><h1>관리자 로그인</h1>
      <p>관리 API 토큰으로 콘솔에 연결하세요.</p></div>
      <form className="form-stack" onSubmit={login}>
        <label className="field"><span>관리자 토큰</span><input autoFocus type="password" autoComplete="off" value={value} onChange={e => setValue(e.target.value)} placeholder="토큰 입력"/></label>
        {error && <p role="alert" className="error">{error}</p>}
        <button className="primary login-button" disabled={busy} type="submit">{busy ? '연결 중' : '콘솔 연결'} <ArrowRight size={17}/></button>
      </form><p className="muted login-note"><ShieldCheck size={15}/> 토큰은 이 페이지의 메모리에만 유지됩니다.</p>
    </div>
  </div>
}
function App() {
  const [authenticated, setAuthenticated] = useState(false)
  const [page, setPage] = useState<Page>(currentPage)
  const [revision, setRevision] = useState(0)
  const [menu, setMenu] = useState(false)
  const [expired, setExpired] = useState(false)
  useEffect(() => {
    if (!menu) return
    const close = (e: KeyboardEvent) => { if (e.key === 'Escape') setMenu(false) }
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [menu])
  useEffect(() => {
    const hash = () => { setPage(currentPage()); setRevision(n=>n+1); window.scrollTo(0,0); setMenu(false) }
    const expire = () => { setSession(''); setAuthenticated(false); setExpired(true); setMenu(false) }
    window.addEventListener('hashchange', hash)
    window.addEventListener('dashboard-session-expired', expire)
    return () => { window.removeEventListener('hashchange', hash); window.removeEventListener('dashboard-session-expired', expire) }
  }, [])
  function logout() { setSession(''); setAuthenticated(false); setMenu(false); setExpired(false) }
  if (!authenticated) return <>{expired && <div className="session-alert" role="alert">관리자 인증이 만료되었습니다. 다시 연결하세요.</div>}
    <Login onLogin={() => { setAuthenticated(true); setExpired(false) }}/></>
  const active = pages.find(p => p.id === page)!
  return <div className="app-shell">
    {menu && <button className="scrim" aria-label="메뉴 닫기" onClick={() => setMenu(false)}/>}
    <aside className={'sidebar ' + (menu ? 'open' : '')}>
      <Brand/>
      <button className="close-menu" aria-label="메뉴 닫기" onClick={()=>setMenu(false)}><X size={19}/></button>
      <nav aria-label="관리자 메뉴">{[
        {label:'워크스페이스', ids:['overview','users','chat','activity','levels']},
        {label:'운영 관리', ids:['bot','audit','system']}
      ].map(group=><div className="nav-group" key={group.label}><div className="nav-label">{group.label}</div>
        {group.ids.map(id=>pages.find(p=>p.id===id)!).map(({id,title,icon:Icon})=>
          <a key={id} href={'#'+id} className={page===id?'nav-active':''} aria-current={page===id?'page':undefined} onClick={()=>setMenu(false)}>
            <Icon size={19}/><span>{title}</span></a>)}</div>)}</nav>
      <div className="sidebar-footer"><span className="admin-icon"><ShieldCheck size={19}/></span><div><strong>관리자 세션</strong><small>인증됨</small></div>
        <button className="logout" aria-label="로그아웃" title="로그아웃" onClick={logout}><LogOut size={17}/></button></div>
    </aside>
    <div className="workspace">
      <header className="topbar"><div className="breadcrumb"><button className="menu-button" aria-label="메뉴 열기" aria-expanded={menu} onClick={() => setMenu(true)}><Menu size={20}/></button>
        <span>관리자 콘솔</span><span className="crumb-sep">/</span><strong>{active.title}</strong></div>
        <QuickSearch pages={pages}/><div className="session-pill"><span className="status-dot"/> 관리자 연결됨</div></header>
      <main className="content">
        <Suspense key={location.hash} fallback={<Loading/>}>
        {page === 'overview' && <Overview revision={revision} refresh={() => setRevision(n => n + 1)}/>}
        {page === 'bot' && <BotOpsPage revision={revision}/>}
        {page === 'users' && <UsersPage revision={revision}/>}
        {page === 'chat' && <ChatExplorer/>}
        {page === 'activity' && <ActivityPage revision={revision}/>}
        {page === 'levels' && <LevelsPage revision={revision}/>}
        {page === 'audit' && <AuditPage revision={revision}/>}
        {page === 'system' && <SystemPage revision={revision}/>}
        </Suspense>
      </main>
    </div>
  </div>
}
createRoot(document.getElementById('root')!).render(<App/>)
