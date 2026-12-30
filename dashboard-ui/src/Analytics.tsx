import { Analysis } from './Console'
import { Activity as ActivityIcon, BarChart3, Users, MessagesSquare, UserRound, TrendingUp, RefreshCw, UsersRound, ShieldCheck, History, HeartPulse, ArrowUpRight } from 'lucide-react'
import { type Activity, type Summary, type Keywords, type KeywordSettings, number, post } from './api'
import { useResource } from './hooks'
import { Empty, ErrorState, Loading, Metric, Notice, Panel } from './ui'
import { useEffect, useState } from 'react'

function ActivityChart({ data }: { data: Activity }) {
  if (!data.configured) return <Empty>본방이 설정되지 않았습니다.</Empty>
  const max = Math.max(1, ...data.days.map(d => d.messages))
  return <div className="chart" aria-label="최근 7일 메시지 수">
    {data.days.map(d => <div className="chart-column" key={d.date} title={d.date + ' · ' + number(d.messages) + '개 · ' + number(d.users) + '명'}>
      <span className="chart-value">{number(d.messages)}</span>
      <div className="chart-track"><div className="chart-bar" style={{ height: Math.max(2, d.messages / max * 100) + '%' }}/></div>
      <span className="chart-date">{d.date.slice(5).replace('-', '/')}</span>
    </div>)}
  </div>
}
export function Overview({ revision, refresh }: { revision: number; refresh: () => void }) {
  const summary = useResource<Summary>('summary', revision)
  const activity = useResource<Activity>('activity', revision)
  const health = useResource<{alerts:Record<string,number>}>('console/health', revision)
  if (summary.loading) return <Loading/>
  if (summary.error) return <ErrorState message={summary.error}/>
  if (!summary.data) return null
  const d = summary.data
  return <>
    <div className="section-intro"><div><span className="eyebrow">OPERATIONS</span><h1>운영 현황</h1><p>커뮤니티의 활동과 운영 상태를 한눈에 확인하세요.</p></div>
      <button onClick={refresh}><RefreshCw size={16}/> 새로고침</button></div>
    {!!Object.keys(health.data?.alerts || {}).length && <a className="attention-banner" href="#system/health">
      <HeartPulse size={20}/><span><strong>확인이 필요한 운영 알림</strong>
      <small>{Object.keys(health.data!.alerts).slice(0,3).join(' · ')}</small></span><ArrowUpRight size={18}/>
    </a>}
    <div className="metrics">
      <Metric label="누적 채팅" value={number(d.messages_total)} icon={MessagesSquare} caption="본방 유효 채팅"/>
      <Metric label="오늘 채팅" value={number(d.messages_today)} icon={ActivityIcon} tone="blue" caption={d.date}/>
      <Metric label="오늘 활동 사용자" value={number(d.active_users_today)} icon={Users} tone="violet"/>
      <Metric label="등록 사용자" value={number(d.users_total)} icon={UserRound} tone="amber"/>
    </div>
    <div className="shortcuts">{[
      {label:'사용자 비교 · 일괄 관리',path:'users/batch',Icon:UsersRound},
      {label:'명령어 권한',path:'bot/roles',Icon:ShieldCheck},
      {label:'활동 타임라인',path:'audit',Icon:History},
      {label:'운영 알림 · 데이터 점검',path:'system/health',Icon:HeartPulse}
    ].map(({label,path,Icon})=><a href={'#'+path} key={path}><Icon size={18}/>{label}<ArrowUpRight size={15}/></a>)}</div>
    <div className="overview-grid">
      <Panel title="최근 7일 활동" subtitle="본방 유효 채팅 수" action={<BarChart3 size={20} className="muted"/>}>
        {activity.loading ? <Loading/> : activity.error ? <ErrorState message={activity.error}/> : activity.data && <ActivityChart data={activity.data}/>}
      </Panel>
      <Panel title="운영 요약" subtitle="현재 저장된 운영 지표">
        <div className="rows">
          <div><span>대화방 수</span><strong>{number(d.chats_total)}</strong></div>
          <div><span>대기 멘션</span><strong>{number(d.pending_mentions)}</strong></div>
          <div><span>상세 기록 보존</span><strong>{d.retention_days ? d.retention_days + '일' : '자동 정리 안 함'}</strong></div>
        </div>
      </Panel>
    </div>
  </>
}
export function ActivityPage({ revision }: { revision: number }) {
  const activity = useResource<Activity>('activity', revision)
  const keywords = useResource<Keywords>('fun?kind=keywords', revision)
  const settings = useResource<KeywordSettings>('keyword-settings', revision)
  return <>
    <div className="section-intro"><div><span className="eyebrow">ANALYTICS</span><h1>활동 분석</h1><p>본방 활동과 키워드 흐름을 살펴보세요.</p></div></div>
    <Analysis/><Panel title="최근 7일 활동" subtitle="본방 유효 채팅 수">
      {activity.loading ? <Loading/> : activity.error ? <ErrorState message={activity.error}/> : activity.data && <ActivityChart data={activity.data}/>}
    </Panel>
    <div className="two-col">
      <Panel title="키워드 분석" subtitle={keywords.data?.subtitle}>
        {keywords.loading ? <Loading/> : keywords.error ? <ErrorState message={keywords.error}/> : keywords.data && <>
          {keywords.data.index_pending && <Notice text="키워드 집계가 진행 중입니다."/>}
          {!keywords.data.items?.length ? <Empty/> : <div className="rows">{keywords.data.items.map(([word, count], i) =>
            <div key={word}><span><b className="rank">{i + 1}</b> {word}</span><strong>{number(count)}</strong></div>)}</div>}
          {!!keywords.data.rising?.length && <><h3 className="subheading"><TrendingUp size={16}/> 급상승</h3><div className="chips">{keywords.data.rising.map(([w, pct]) =>
            <span className="chip" key={w}>{w} · {pct === null ? '신규' : '+' + pct + '%'}</span>)}</div></>}
        </>}
      </Panel>
      <Panel title="키워드 설정" subtitle="제외 단어와 사용자 사전을 관리합니다.">
        {settings.loading ? <Loading/> : settings.error ? <ErrorState message={settings.error}/> : settings.data && <KeywordEditor key={revision} initial={settings.data}/>}
      </Panel>
    </div>
  </>
}
function KeywordEditor({ initial }: { initial: KeywordSettings }) {
  const [excluded, setExcluded] = useState(initial.excluded.join('\n'))
  const [dictionary, setDictionary] = useState(initial.dictionary.join('\n'))
  const [busy, setBusy] = useState(false)
  const [status, setStatus] = useState('')
  const split = (s: string) => s.split('\n').map(v => v.trim()).filter(Boolean)
  async function save() {
    setBusy(true); setStatus('')
    try { await post('keyword-settings', { excluded: split(excluded), dictionary: split(dictionary) }); setStatus('저장했습니다.') }
    catch (e) { setStatus((e as Error).message) } finally { setBusy(false) }
  }
  return <div className="form-stack">
    <span className="chip">{initial.kiwi ? '형태소 분석 사용 중' : '기본 분석 사용 중'}</span>
    <label className="field"><span>제외 단어</span><textarea rows={5} value={excluded} onChange={e => setExcluded(e.target.value)} placeholder="한 줄에 하나"/></label>
    <label className="field"><span>사용자 사전</span><textarea rows={5} value={dictionary} onChange={e => setDictionary(e.target.value)} placeholder="한 줄에 하나"/></label>
    <button className="primary" disabled={busy} onClick={save}>설정 저장</button><Notice text={status}/>
  </div>
}
