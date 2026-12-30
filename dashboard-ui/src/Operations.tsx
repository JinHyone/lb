import { HealthPanel, Backups, Timeline } from './Console'
import { useState } from 'react'
import { dateTime, number, request } from './api'
import { useResource } from './hooks'
import { Empty, ErrorState, Loading, Notice, Panel } from './ui'

interface Level { rank: number; name: string; level: number; total_count: number }
interface Audit { name: string; action: string; reason: string; created_at: string }
interface Settings { main_room_configured: boolean; admin_room_configured: boolean; weekly_enabled: boolean }
interface System { uptime_seconds: number; requests: number; errors: number; average_ms: number
  jobs: Record<string, { ok: boolean; at: string }>; migrations: { version: number; applied_at: string }[] }

export function LevelsPage({ revision }: { revision: number }) {
  const r = useResource<{ levels: Level[] }>('levels', revision)
  return <>
    <div className="section-intro"><div><span className="eyebrow">PROGRESSION</span><h1>레벨 순위</h1><p>본방의 누적 경험치 순위를 확인합니다.</p></div></div>
    <Panel title="상위 50명">{r.loading ? <Loading/> : r.error ? <ErrorState message={r.error}/> : !r.data?.levels.length ? <Empty/> :
      <div className="table-scroll"><table><thead><tr><th>순위</th><th>사용자</th><th>레벨</th><th>경험치</th></tr></thead>
        <tbody>{r.data.levels.map((u, i) => <tr key={i}><td><span className="rank">{u.rank}</span></td><td><strong>{u.name}</strong></td><td>Lv. {u.level}</td><td>{number(u.total_count)} EXP</td></tr>)}</tbody></table></div>}</Panel>
  </>
}
export function AuditPage({ revision }: { revision: number }) {
  const [local, setLocal] = useState(0)
  const r = useResource<{ entries: Audit[] }>('audit', revision + local)
  return <>
    <div className="section-intro"><div><span className="eyebrow">MODERATION</span><h1>관리 기록</h1><p>경고 부여와 취소 이력을 확인합니다.</p></div>
      <button onClick={() => setLocal(n => n + 1)}>새로고침</button></div>
    <Timeline/><Panel title="경고 관리 이력">{r.loading ? <Loading/> : r.error ? <ErrorState message={r.error}/> : !r.data?.entries.length ? <Empty/> :
      <div className="table-scroll"><table><thead><tr><th>사용자</th><th>작업</th><th>사유</th><th>시각</th></tr></thead>
        <tbody>{r.data.entries.map((a, i) => <tr key={i}><td>{a.name}</td><td><span className={'chip ' + (a.action === 'warn' ? 'warning' : '')}>{a.action === 'warn' ? '경고' : '취소'}</span></td>
          <td className="break">{a.reason}</td><td>{dateTime(a.created_at)}</td></tr>)}</tbody></table></div>}</Panel>
  </>
}
export function SystemPage({ revision }: { revision: number }) {
  const settings = useResource<Settings>('settings', revision)
  const system = useResource<System>('system', revision)
  const [busy, setBusy] = useState(false)
  const [status, setStatus] = useState('')
  async function cleanup() {
    if (!confirm('보존 기간이 지난 상세 기록을 정리할까요? 삭제된 기록은 복구할 수 없습니다.')) return
    setBusy(true); setStatus('')
    try { await request('/admin/cleanup', { method: 'POST' }); setStatus('데이터 정리를 완료했습니다.') }
    catch (e) { setStatus((e as Error).message) } finally { setBusy(false) }
  }
  const section = ['health','backups'].includes(location.hash.split('/')[1]) ? location.hash.split('/')[1] : 'settings'
  return <>
    <div className="section-intro"><div><span className="eyebrow">SYSTEM</span><h1>시스템 · 설정</h1><p>봇 설정과 서버 상태를 확인합니다.</p></div></div>
    <nav className="tabs route-tabs" aria-label="시스템 메뉴">
      {[['settings','시스템 정보'],['health','운영 알림 · 점검'],['backups','설정 백업 · 복원']].map(([id,label])=>
        <a key={id} href={'#system/'+id} aria-current={section===id?'page':undefined}>{label}</a>)}
    </nav>
    {section==='health' ? <HealthPanel/> : section==='backups' ? <Backups/> : <><div className="two-col">
      <Panel title="봇 설정">{settings.loading ? <Loading/> : settings.error ? <ErrorState message={settings.error}/> : settings.data && <div className="rows">
        <div><span>본방</span><strong>{settings.data.main_room_configured ? '설정됨' : '미설정'}</strong></div>
        <div><span>관리자방</span><strong>{settings.data.admin_room_configured ? '설정됨' : '미설정'}</strong></div>
        <div><span>주간 보고</span><strong>{settings.data.weekly_enabled ? '켜짐' : '꺼짐'}</strong></div>
      </div>}</Panel>
      <Panel title="서버 상태">{system.loading ? <Loading/> : system.error ? <ErrorState message={system.error}/> : system.data && <div className="rows">
        <div><span>가동 시간</span><strong>{number(system.data.uptime_seconds)}초</strong></div>
        <div><span>요청</span><strong>{number(system.data.requests)}</strong></div>
        <div><span>서버 오류</span><strong>{number(system.data.errors)}</strong></div>
        <div><span>평균 응답</span><strong>{system.data.average_ms}ms</strong></div>
        {Object.entries(system.data.jobs || {}).map(([name, job]) => <div key={name}><span>{name}</span><strong>{job.ok ? '정상' : '실패'}</strong></div>)}
      </div>}</Panel>
    </div>
    <Panel title="데이터 관리" subtitle="보존 기간이 지난 상세 기록과 연결된 이미지를 정리합니다.">
      <button className="danger" disabled={busy} onClick={cleanup}>데이터 정리 실행</button><Notice text={status}/>
    </Panel>
    {system.data && <Panel title="DB 마이그레이션"><div className="rows">{system.data.migrations.map(m =>
      <div key={m.version}><span>버전 {m.version}</span><strong>{dateTime(m.applied_at)}</strong></div>)}</div></Panel>}</>}
  </>
}
