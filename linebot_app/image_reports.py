"""Compact PNG reports, with expiring unguessable URLs."""
import asyncio, io, os, secrets, time, logging, json
from functools import lru_cache
from collections import OrderedDict
import hashlib
from PIL import Image, ImageDraw, ImageFont
from .config import settings
NAVY='#172B40'; GRAY='#64748B'; GREEN='#15803D'; BG='#F1F5F9'
from .render_engine import draw_text, render_personal, render_analysis, png_bytes, card_background
def render(p):
    if p['kind']=='fun':
        from .render_engine import render_fun
        return render_fun(p['args'][0])
    if p['kind']=='personal':
        return render_personal(*p['args'])
    if p['kind'] in ('weekly','activity'):
        return render_analysis(p)
    kind=p['kind']; a=p['args']; h=1040 if kind=='weekly' else 950 if kind=='activity' else 760 if kind!='history' else max(300,160+len(a[1])*76)
    im=Image.new('RGB',(1200,h),BG); d=ImageDraw.Draw(im)
    def txt(x,y,s,size=25,color=NAVY,anchor='la',limit=None):
        draw_text(im,x,y,s,size,color,anchor,limit)
    def card(x,y,w,h,c='white'): card_background(d,x,y,w,h,16,c)
    def header(title,sub):
        card(20,20,1160,100,NAVY); txt(44,32,title,38,'white'); txt(44,82,sub,23,'#C5D4E3',limit=1100)
    def metric(x,y,w,label,value):
        card(x,y,w,100); txt(x+18,y+10,label,23,GRAY,limit=w-36); txt(x+18,y+43,value,36,GREEN,limit=w-36)
    def bars(x,y,w,h,values):
        mx=max([v for _,v in values]+[1]); step=w/len(values)
        for i,(k,v) in enumerate(values):
            cx=x+step*(i+.5); bh=(h-65)*v/mx
            if v: card(cx-step*.27,y+h-35-bh,step*.54,bh,GREEN if v==mx else '#91ADC4')
            txt(cx,y+h-40-bh,f'{v:,}',19,GRAY,'ms'); txt(cx,y+h-27,k,20,GRAY,'ma')
    if kind=='profile':
        name,m,days=a; header('사용자 종합 정보',name+' · 집계: '+p.get('room_name','본방'))
        for i,(k,v) in enumerate(m[:4]): metric(20+i*292,135,284,k,v)
        card(20,250,650,480); txt(42,270,'최근 7일 활동',30); txt(42,310,f'활동 {p.get("active_days",0)}일 · 연속 {p.get("streak",0)}일',20,GRAY); bars(40,340,610,340,days)
        card(684,250,496,480); txt(706,270,'관리 정보',30)
        for i,(k,v) in enumerate(m[4:]): txt(706,330+i*60,k,23,GRAY); txt(1158,330+i*60,v,24,NAVY,'ra',220)
    elif kind=='history':
        name,records=a; header('닉네임 변경 기록',name+' · 최근 '+str(len(records))+'건')
        if not records: txt(45,175,'변경 기록이 없습니다.',30)
        for i,r in enumerate(records):
            y=135+i*76; card(20,y,1160,68); txt(42,y+10,r['old_name'],26,GRAY,limit=330); txt(390,y+10,'→',26,GREEN); txt(440,y+10,r['new_name'],26,limit=370); txt(1155,y+12,r['changed_at'],22,GRAY,'ra')
    elif kind=='activity':
        name,days,counts,heat=a; header('시간대별 활동 분석',f'{name} · 최근 {days}일'); total=sum(counts); mx=max(counts)
        metric(20,135,570,'최다 활동 시간대',f'{counts.index(mx)*3:02d}~{counts.index(mx)*3+3:02d}시' if total else '기록 없음'); metric(610,135,570,'전체 채팅',f'{total:,}개')
        card(20,250,1160,330); txt(44,270,'시간대별 채팅량',30)
        bars(50,320,1100,235,[(f'{i*3:02d}~{i*3+3:02d}시',v) for i,v in enumerate(counts)])
        card(20,595,1160,335); txt(44,615,'요일별 활동 분포',30)
        hourly=p.get('hourly',heat); cols=len(hourly[0]); peak=max(max(r) for r in hourly); colors=['#EDF2F7','#D5E5F5','#A5C9EB','#639DDB','#2563A9']; cell=1060/cols
        for i,r in enumerate(hourly):
            txt(48,675+i*27,'월화수목금토일'[i],21,GRAY)
            for j,v in enumerate(r):
                d.rounded_rectangle((95+j*cell,675+i*27,95+(j+1)*cell-4,697+i*27),radius=4,fill=colors[0 if not v else min(4,1+int(3*v/max(1,peak)))])
        for j in range(cols):
            if cols==8 or j%3==0: txt(95+(j+.5)*cell,870,f'{j*(24//cols):02d}시',18,GRAY,'ma')
        txt(870,900,'적음',18,GRAY)
        for i,c in enumerate(colors): card(930+i*27,901,23,17,c)
        txt(1075,900,'많음',18,GRAY)
    else:
        name,period,total,previous,users,days,top,joins,leaves,warnings=a; header(p.get('title','활동 분석'),f'{name} · {period}')
        pu=p.get('previous_users',users); span=p.get('span',len(days)) or 1
        def delta(v,old): return f'{(v-old)/old:+.1%}' if old else ('변화 없음' if not v else '이전 기록 없음')
        def kpi(x,y,label,value,change):
            card(x,y,570,125); txt(x+22,y+12,label,23,GRAY); txt(x+22,y+43,value,38,NAVY); txt(x+545,y+83,change,22,GREEN if change.startswith('+') else '#B45309' if change.startswith('-') else GRAY,'ra')
        kpi(20,135,'채팅 수',f'{total:,}개',delta(total,previous)); kpi(610,135,'활동 인원',f'{users:,}명',f'{users-pu:+d}명 · '+delta(users,pu))
        kpi(20,272,'하루 평균',f'{total/span:,.1f}개',delta(total,previous)); kpi(610,272,'상위 10% 채팅 비중',f'{p.get("concentration",0):.1%}','활동 집중도')
        card(20,412,1160,325); txt(44,430,'기간별 활동 변화',30)
        prev=p.get('previous_days',[]); vals=[v for _,v in days]; peak=max(vals+prev+[1]); x0=130; x1=1140; y0=675; y1=490
        for i in range(5):
            y=y0-(y0-y1)*i/4; d.line((x0,y,x1,y),fill='#E2E8F0',width=2); txt(x0-12,y-12,f'{peak*i/4:,.0f}',18,GRAY,'ra')
        step=(x1-x0)/max(1,len(vals)); xs=[x0+step*(i+.5) for i in range(len(vals))]
        for series,color in [(prev,'#94A3B8'),(vals,'#2563A9')]:
            points=[(x,y0-(y0-y1)*v/peak) for x,v in zip(xs,series)]
            if len(points)>1: d.line(points,fill=color,width=5,joint='curve')
            for x,y in points: d.ellipse((x-5,y-5,x+5,y+5),fill=color)
        for x,(label,_) in zip(xs,days): txt(x,690,label,20,GRAY,'ma')
        for x,c,label in [(760,'#94A3B8','이전 기간'),(960,'#2563A9','현재 기간')]:
            d.line((x,452,x+30,452),fill=c,width=5); txt(x+40,440,label,20,GRAY)
        card(20,752,680,268); txt(44,770,'활동 TOP 3',30)
        for i,(n,v) in enumerate(top):
            y=820+i*57; txt(44,y,f'{i+1}. {n}',25,limit=390); txt(675,y,f'{v:,}개',25,NAVY,'ra'); change=p.get('rank_changes',[None]*len(top))[i]; txt(675,y+28,'이전 기록 없음' if change is None else f'순위 변화 {change:+d}',18,GRAY,'ra')
        card(715,752,465,268); txt(739,770,'대화방 관리',30)
        for i,(k,v) in enumerate([('입장',joins),('퇴장',leaves),('경고',warnings)]):
            txt(739,820+i*39,k,23,GRAY); txt(1155,820+i*39,f'{v}회',24,NAVY,'ra')
        retained,eligible=p.get('retention',(0,0)); txt(739,955,'7일 이내 신규 활동',20,GRAY); txt(1155,955,f'{retained}/{eligible}명' if eligible else '대상 없음',22,NAVY,'ra')
    return png_bytes(im)
@lru_cache(maxsize=16)
def cached_render(serialized):
    return render(json.loads(serialized))

# Public URL tokens stay unguessable and expire even on a cache hit.
_recent_reports = OrderedDict()


def report_bytes(token):
    entry = _recent_reports.get(token)
    if entry and entry[0] > time.time():
        return entry[2]
    _recent_reports.pop(token, None)
    return None


async def publish_report(data, connect):
    digest = hashlib.sha256(data).digest()
    now = int(time.time())
    for token, (expires, saved, _) in _recent_reports.items():
        if saved == digest and expires > now + 3600:
            return token
    token = secrets.token_urlsafe(32)
    async with connect() as db:
        await db.execute('INSERT INTO report_images(token,image_data,expires_at) VALUES(?,?,?)',
                         (token, data, now+86400))
    if len(data) <= 512*1024:
        _recent_reports[token] = (now+86400, digest, data)
        while len(_recent_reports) > 16:
            _recent_reports.popitem(last=False)
    return token


def payload(kind,*args,**kw): return dict(kind=kind,args=args,**kw)
async def message(p):
    from .database import db_connect
    from linebot.v3.messaging import ImageMessage,TextMessage
    base=settings.public_base_url or os.getenv('RENDER_EXTERNAL_URL','').rstrip('/')
    try:
        if not base.startswith('https://'): raise ValueError('HTTPS PUBLIC_BASE_URL required')
        data=await asyncio.to_thread(cached_render,json.dumps(p,ensure_ascii=False,sort_keys=True))
        token = await publish_report(data, db_connect)
        url=f'{base}/report-images/{token}'; return ImageMessage(original_content_url=url,preview_image_url=url)
    except Exception:
        logging.getLogger(__name__).exception('Report image failed')
        if p['kind']=='fun':
            from .fun_reports import fallback
            return TextMessage(text=fallback(p['args'][0])[:4500])
        if p['kind']=='personal':
            from .personal import lines
            return TextMessage(text="\n".join(lines(*p['args']))[:4500])
        bubble=FALLBACK_BUILDERS[p['kind']](*p['args']); lines=[]
        def walk(node):
            if isinstance(node,dict):
                if node.get('type')=='text': lines.append(node['text'])
                for v in node.values(): walk(v)
            elif isinstance(node,list):
                for v in node: walk(v)
        walk(bubble)
        if p.get('room_name'): lines.insert(0,'집계: '+p['room_name'])
        return TextMessage(text=('이미지 생성 실패 · 텍스트 대체\n'+'\n'.join(lines))[:4500])


"""LINE Flex payloads; no external image or chart service required."""
FALLBACK_NAVY='#172B40'; FALLBACK_GREEN='#15803D'; FALLBACK_GRAY='#64748B'
def fallback_text(value, size='sm', color='#172B40', bold=False):
    return {'type':'text','text':str(value) or '—','size':size,'color':color,'weight':'bold' if bold else 'regular','wrap':True}
def fallback_box(items, layout='vertical', **kw):
    return {'type':'box','layout':layout,'contents':items,**kw}
def fallback_row(label,value):
    return fallback_box([fallback_text(label,color=FALLBACK_GRAY),dict(fallback_text(value,bold=True),align='end')],'horizontal',spacing='sm')
def fallback_section(label): return fallback_text(label,'md',bold=True)
def fallback_sep(): return {'type':'separator','margin':'md'}
def fallback_bar(label,n,maximum):
    width=max(1,round(100*n/max(1,maximum))) if n else 0
    track=fallback_box([fallback_box([{'type':'filler'}],height='10px',width=f'{width}%',backgroundColor=FALLBACK_GREEN,cornerRadius='4px')] if width else [{'type':'filler'}],height='10px',backgroundColor='#E2E8F0',cornerRadius='4px')
    return fallback_box([fallback_row(label,f'{n:,}개'),track],spacing='xs')
def fallback_bubble(title,subtitle,items):
    return {'type':'bubble','size':'giga','header':fallback_box([fallback_text(title,'xl','#FFFFFF',True),fallback_text(subtitle,'xs','#B7C8D9')],backgroundColor=FALLBACK_NAVY,paddingAll='20px',spacing='sm'),'body':fallback_box(items,spacing='md',paddingAll='20px')}
def fallback_profile(name,metrics,days):
    return fallback_bubble('사용자 종합 정보',name,[fallback_section('활동 정보'),*[fallback_row(k,v) for k,v in metrics[:5]],fallback_sep(),fallback_section('최근 7일 활동'),*[fallback_bar(k,v,max(n for _,n in days)) for k,v in days],fallback_sep(),fallback_section('관리 정보'),*[fallback_row(k,v) for k,v in metrics[5:]]])
def fallback_history(name,records):
    items=[fallback_section(name)]
    for r in records: items += [fallback_sep(),fallback_text(f"{r['old_name']} → {r['new_name']}", 'md',bold=True),fallback_text(r['changed_at'], 'xs',FALLBACK_GRAY)]
    if not records: items.append(fallback_text('변경 기록이 없습니다.'))
    return fallback_bubble('닉네임 변경 기록',f'{len(records)}건',items)
def fallback_activity(name,days,counts,heat):
    total=sum(counts); peak=max(counts); labels=[f'{i:02d}~{i+3:02d}시' for i in range(0,24,3)]
    items=[fallback_text(f'{total:,}개','xxl',FALLBACK_GREEN,True),fallback_row('최다 활동',labels[counts.index(peak)] if total else '기록 없음'),fallback_sep(),*[fallback_bar(k,v,peak) for k,v in zip(labels,counts)],fallback_sep(),fallback_section('요일별 활동 패턴'),fallback_box([fallback_text('요일','xxs'),*[fallback_text(f'{i:02d}','xxs') for i in range(0,24,3)]],'horizontal')]
    colors=['#EDF5F0','#CDE7D6','#9ACFAE','#55AA78','#16834A']; mx=max(max(r) for r in heat)
    for label,values in zip('월화수목금토일',heat):
        items.append(fallback_box([fallback_text(label,'xs'),*[fallback_box([{'type':'filler'}],height='15px',backgroundColor=colors[0 if not n else min(4,1+int(3*n/max(1,mx)))],cornerRadius='2px') for n in values]],'horizontal',spacing='xs'))
    return fallback_bubble('시간대별 활동 분석',f'{name} · 최근 {days}일',items)
def fallback_weekly(name,period,total,previous,users,days,top,joins,leaves,warnings):
    change=f'{(total-previous)/previous:+.1%}' if previous else '비교 기준 없음'
    return fallback_bubble('주간 활동 분석',f'{name} · {period}',[fallback_text(f'{total:,}개','xxl',FALLBACK_GREEN,True),fallback_row('지난주 대비',change),fallback_row('활동 인원',f'{users}명'),fallback_sep(),fallback_section('요일별 활동량'),*[fallback_bar(k,v,max(n for _,n in days)) for k,v in days],fallback_sep(),fallback_section('활동 TOP 3'),*[fallback_row(k,f'{v:,}개') for k,v in top],fallback_sep(),fallback_section('그룹 변동'),fallback_row('입장',joins),fallback_row('퇴장',leaves),fallback_row('경고',warnings)])

FALLBACK_BUILDERS = {"profile": fallback_profile, "history": fallback_history, "activity": fallback_activity, "weekly": fallback_weekly}
