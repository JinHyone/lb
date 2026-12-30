import { chromium } from 'playwright-core'
import { createServer } from 'node:http'
import { readFile } from 'node:fs/promises'
import { resolve, extname } from 'node:path'
import assert from 'node:assert/strict'

const dist = resolve('../linebot_app/web/dist')
const server = createServer(async (req, res) => {
  const path = new URL(req.url, 'http://localhost').pathname
  const file = path === '/' ? 'index.html' : path.replace(/^\/dashboard-assets\//, '')
  if (file.includes('..')) { res.writeHead(400).end(); return }
  try {
    const body = await readFile(resolve(dist, file))
    res.setHeader('Content-Type', ({ '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css' })[extname(file)] || 'application/octet-stream')
    res.end(body)
  } catch { res.writeHead(404).end() }
})
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve))
let browser
try {
  browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined, headless: true, args: ['--no-sandbox'] })
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
  const errors = []
  page.on('pageerror', e => errors.push(e.message))
  const data = {
    'console/health':{alerts:{},logs:[],webhook:{count:1,errors:0,ms:23},latency:5},
    'console/people':{users:[{user_id:'U1',display_name:'테스트',roles:['인증자'],recent:52,previous:21,warnings:1}],more:false},
    'console/timeline':[], 'console/backups':[], 'console/simulate':{allowed:true,source:'예상'},
    'console/insights':{heat:Array.from({length:7},()=>Array(24).fill(5)),events:[],trends:[]},
    'ops/config': { rooms: [{id:'group:G',name:'본방 테스트'}], main:'group:G', admin:null, weekly:false,
      welcomes:{}, activity:{male_min:80,female_min:60,male_emojis:['🎢'],female_emojis:['👩']},
      roles:{'방장':'','인증자':''}, assignable_roles:['인증자'], commands:{'닉':'nickname_generate'},
      fixed:{}, cooldowns:{'내정보':3600}, image_upload:true },
    'ops/replies': [], 'ops/audit': [], 'ops/access': {},
    'ops/report': {kind:'stats',date:'2026-12-29',total:10,day_count:2,users:1,rows:[]},
    summary: { date: '2026-12-29', messages_total: 12345, messages_today: 321, active_users_today: 42, users_total: 120, chats_total: 5, pending_mentions: 2, retention_days: 180 },
    activity: { configured: true, days: Array.from({length: 7}, (_, i) => ({ date: '2026-12-' + (23+i), messages: 30+i*11, users: 10+i })) },
    users: { users: [{ user_id: 'U1', display_name: '테스트', alias: '', last_seen: '2026-12-29' }], more: false },
    user: { user: { display_name: '테스트', first_seen: '2026-12-01', last_seen: '2026-12-29' }, nicknames: [], membership: [], warnings: [] },
    progression: { total: 100, chat_total: 100, level: 2, xp: 20, need: 100, ranks: [[1, 2]], days: {}, today: '2026-12-29' },
    'user/edits': { alias: '', memo: '', audit: [] },
    'chat/rooms': {rooms:[{chat_id:'group:g',chat_name:'본방 테스트',is_main:true,last_at:'2026-12-29'}],timezone:'Asia/Seoul',main_room:'group:g'},
    'chat/messages': {messages:[{id:'1',user_id:'U1',sender_name:'테스트',room_name:'본방 테스트',is_main:true,
      chat_id:'group:g',message_type:'text',message_text:'테스트 메시지',created_at:'2026-12-29T12:00:00+00:00',unsent_at:null}],next_before:null},
    'user/message-rooms': { rooms: [{chat_id:'group:g',chat_name:'본방 테스트',is_main:true}] },
    'user/messages': { messages: [{ id: '1', chat_id: 'group:g', is_main: true, message_type: 'text', message_text: '테스트 메시지', created_at: '2026-12-29', unsent_at: null }], next_before: null },
    fun: { title: '키워드 분석', subtitle: '최근 7일', items: [['테스트', 3]], rising: [] },
    'keyword-settings': { excluded: [], dictionary: [], kiwi: false },
    levels: { levels: [{ rank: 1, name: '테스트', level: 2, total_count: 100 }] },
    audit: { entries: [] },
    settings: { main_room_configured: true, admin_room_configured: true, weekly_enabled: false },
    system: { uptime_seconds: 123, requests: 10, errors: 0, average_ms: 5, jobs: {}, migrations: [] }
  }
  const pixel=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=','base64')
  data['chat/messages'].messages.push({...data['chat/messages'].messages[0],id:'2',message_type:'image',message_text:null,media_status:'ready'})
  let opened=false
  await page.route('https://media.example.invalid/**', async route=>{
    assert.equal(route.request().headers()['x-admin-token'],undefined)
    opened=true
    await route.fulfill({body:pixel,contentType:'image/png'})
  })
  let accessAllowed=false
  await page.route('**/api/dashboard/**', async route => {
    const url = new URL(route.request().url())
    const key = url.pathname.replace('/api/dashboard/', '')
    if (route.request().headers()['x-admin-token'] !== 'secret') return route.fulfill({ status: 403, json: { detail: '인증 실패' } })
    if(key==='message-thumbnail/2')return route.fulfill({body:pixel,contentType:'image/png'})
    if(key==='message-media/2'){
      assert.equal(url.searchParams.get('direct'),'true')
      return route.fulfill({json:{url:'https://media.example.invalid/preview',download:'https://media.example.invalid/download',type:'image/png'}})
    }
    if (key==='ops/access' && route.request().method()==='POST') {
      accessAllowed=route.request().postDataJSON().enabled===true
      return route.fulfill({json:{ok:true}})
    }
    if (key==='ops/access' && url.searchParams.get('scope')==='user')
      return route.fulfill({json:accessAllowed?{nickname_generate:true}:{}})
    if (key==='ops/access-state')
      return route.fulfill({json:{user:{user_id:'U1',display_name:'테스트',last_seen:'2026-12-29',display_name_updated_at:'2026-12-29'},
        roles:['인증자'],admin:false,permission_manager:false,commands:{nickname_generate:{allowed:accessAllowed,source:accessAllowed?'개인 설정':'기본 제한'}}}})
    const body = key === 'chat/messages' && url.searchParams.get('state') === 'deleted'
      ? {messages:[{...data['chat/messages'].messages[0],message_text:'삭제 테스트',unsent_at:'2026-12-29'}],next_before:null}
      : key === 'user/messages' && url.searchParams.get('state') === 'deleted'
      ? { messages: [{ ...data[key].messages[0], message_text: '삭제 테스트', unsent_at: '2026-12-29' }], next_before: null }
      : data[key] || { ok: true }
    await route.fulfill({ json: body })
  })
  await page.goto('http://127.0.0.1:' + server.address().port)
  await page.getByLabel('관리자 토큰').fill('secret')
  await page.getByRole('button', { name: '콘솔 연결' }).click()
  await page.getByText('12,345').waitFor()
  if (process.env.SCREENSHOT_PATH) await page.screenshot({ path: process.env.SCREENSHOT_PATH })
  await page.getByRole('link', { name: '봇 운영' }).click()
  await page.getByRole('heading', {name:'대화방 설정'}).waitFor()
  await page.getByRole('link', {name:'소통 기준',exact:true}).click()
  await page.getByLabel('남성 하루 기준').fill('90')
  await page.getByRole('button', {name:'저장', exact:true}).click()
  await page.getByText('변경 사항을 반영했습니다.').waitFor()
  await page.getByRole('link', {name:'역할 · 권한',exact:true}).click()
  await page.getByRole('heading', {name:'명령어 권한'}).waitFor()
  await page.getByRole('button', {name:'개인별'}).click()
  await page.getByPlaceholder('닉네임 또는 ID, 2자 이상').fill('테스트')
  await page.getByRole('button', {name:'테스트 · U1'}).click()
  await page.getByText('차단 · 기본 제한').first().waitFor()
  await page.getByRole('combobox').last().selectOption('true')
  await page.getByRole('button', {name:'권한 저장'}).click()
  await page.getByText('허용 · 개인 설정').first().waitFor()
  await page.getByText('사용자의 전체 명령어 권한').click()
  await page.getByRole('link', {name:'쿨타임',exact:true}).click()
  await page.getByRole('heading', {name:'명령어별 쿨타임'}).waitFor()
  await page.getByRole('link', {name:'자동 응답',exact:true}).click()
  await page.getByRole('heading', {name:'자동 응답 등록'}).waitFor()
  await page.getByRole('link', {name:'보고서',exact:true}).click()
  await page.getByRole('combobox').first().selectOption('stats')
  await page.getByRole('button', {name:'조회',exact:true}).click()
  await page.getByText('선택일 채팅').waitFor()
  await page.getByRole('link', {name:'도구 · 이력',exact:true}).click()
  await page.getByRole('heading', {name:'닉네임 생성'}).waitFor()
  await page.getByRole('link', { name: '사용자 관리' }).click()
  await page.getByRole('link',{name:'상세 검색 · 비교 · 일괄 관리'}).click()
  await page.getByLabel('테스트 선택').check()
  await page.getByText('변경 미리 보기').waitFor()
  await page.getByRole('link',{name:'개인별 관리'}).click()
  await page.locator('.user-list').getByRole('button', { name: /테스트/ }).click()
  await page.getByText('활동 캘린더').click()
  await page.getByLabel('활동 월').waitFor()
  await page.getByRole('link', { name: '채팅 기록' }).last().click()
  await page.getByText('테스트 메시지').waitFor()
  await page.getByLabel('이미지 크게 보기').click()
  await page.getByAltText('채팅 이미지',{exact:true}).waitFor()
  await page.waitForFunction(()=>document.querySelector('.media-stage img')?.naturalWidth===1)
  assert.ok(opened)
  assert.equal(await page.locator('.media-download').getAttribute('href'),'https://media.example.invalid/download')
  await page.getByLabel('미디어 닫기').click()
  await page.getByLabel('채팅 내용 검색').fill('테스트')
  await page.getByRole('button',{name:'검색',exact:true}).click()
  await page.getByText('검색어 테스트').waitFor()
  await page.getByText('필터', {exact:true}).click()
  await page.getByLabel('기록 상태').selectOption('deleted')
  await page.getByRole('button',{name:'필터 적용'}).click()
  await page.getByText('삭제 테스트').waitFor()
  await page.getByRole('link',{name:'사용자 관리'}).click()
  await page.locator('.user-list').getByRole('button',{name:/테스트/}).click()
  await page.getByRole('button', { name: '정보 수정 · 경고' }).click()
  await page.getByText('본방 경고 관리').waitFor()
  for (const title of ['활동 분석', '레벨 순위', '관리 기록', '시스템 · 설정']) {
    await page.getByRole('link', { name: title, exact:true }).click()
    await page.getByRole('heading', { name: title, exact: true, level: 1 }).waitFor()
  }
  await page.getByRole('link',{name:'운영 알림 · 점검'}).click()
  await page.getByRole('heading',{name:'운영 알림'}).waitFor()
  await page.goBack()
  await page.getByRole('link',{name:'설정 백업 · 복원'}).click()
  await page.getByRole('heading',{name:'설정 백업 · 복원'}).waitFor()
  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('button', { name: '메뉴 열기' }).click()
  await page.getByRole('link', { name: '운영 현황' }).click()
  await page.getByText('12,345').waitFor()
  await page.getByRole('button',{name:'메뉴 열기'}).click()
  await page.getByRole('link',{name:'사용자 관리'}).click()
  await page.locator('.user-list').getByRole('button',{name:/테스트/}).click()
  await page.getByRole('button',{name:'사용자 목록'}).click()
  await page.getByLabel('사용자 검색').waitFor()
  await page.keyboard.press('Control+k')
  await page.getByPlaceholder('메뉴, 사용자, 명령어 검색').fill('활동 분석')
  await page.getByRole('combobox',{name:'빠른 검색어'}).press('Enter')
  await page.getByText('요일 · 시간대별 유효 채팅').waitFor()
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  assert.deepEqual(errors, [])
  console.log('Dashboard browser smoke test passed')
} finally {
  await browser?.close()
  await new Promise(resolve => server.close(resolve))
}
