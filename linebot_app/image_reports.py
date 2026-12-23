"""Compact PNG reports, with expiring unguessable URLs."""
import asyncio, io, os, secrets, time, logging, json
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont
from .config import settings
NAVY='#172B40'; GRAY='#64748B'; GREEN='#15803D'; BG='#F1F5F9'
from .report_text import draw_text
def render(p):
    kind=p['kind']; a=p['args']; h=760 if kind!='history' else max(300,160+len(a[1])*76)
    im=Image.new('RGB',(1200,h),BG); d=ImageDraw.Draw(im)
    def txt(x,y,s,size=25,color=NAVY,anchor='la',limit=None):
        draw_text(im,x,y,s,size,color,anchor,limit)
    def card(x,y,w,h,c='white'): d.rounded_rectangle((x,y,x+w,y+h),radius=16,fill=c)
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
        card(20,250,560,480); txt(40,270,'시간대별 채팅량',30)
        for i,v in enumerate(counts):
            y=330+i*45; txt(40,y,f'{i*3:02d}~{i*3+3:02d}',22,GRAY); card(130,y+3,300,22,'#E2E8F0');
            if v: card(130,y+3,max(2,300*v/max(1,mx)),22,GREEN if v==mx else '#91ADC4')
            txt(555,y,f'{v:,}',22,NAVY,'ra')
        card(595,250,585,480); txt(615,270,'요일별 활동 히트맵',30); colors=['#EDF5F0','#CDE7D6','#9ACFAE','#55AA78','#16834A']; peak=max(max(r) for r in heat)
        for i,r in enumerate(heat):
            txt(615,335+i*45,'월화수목금토일'[i],23,GRAY)
            for j,v in enumerate(r): card(655+j*63,330+i*45,56,38,colors[0 if not v else min(4,1+int(3*v/max(1,peak)))])
        for j in range(8): txt(683+j*63,655,f'{j*3:02d}',20,GRAY,'ma')
        txt(615,695,'연한 색: 낮음 / 진한 색: 높음',20,GRAY)
    else:
        name,period,total,previous,users,days,top,joins,leaves,warnings=a; header(p.get('title','활동 분석'),f'{name} · {period}')
        for i,(k,v) in enumerate([('전체 채팅',f'{total:,}개'),('이전 기간 대비',f'{(total-previous)/previous:+.1%}' if previous else '비교 없음'),('활동 인원',f'{users}명 ({users-p.get("previous_users",users):+d})')]): metric(20+i*390,135,380,k,v)
        card(20,250,650,350); txt(40,270,'기간별 활동량',30); bars(40,320,610,250,days)
        card(685,250,495,350); txt(705,270,'활동 TOP 3',30); txt(705,305,f'상위 10% 채팅 비중 {p.get("concentration",0):.0%}',19,GRAY)
        for i,(n,v) in enumerate(top):
            txt(705,340+i*75,f'{i+1}. {n}',26,limit=300); txt(1155,340+i*75,f'{v:,}',26,NAVY,'ra')
            change=p.get('rank_changes',[None]*len(top))[i]; txt(705,372+i*75,'이전 기록 없음' if change is None else f'순위 변화 {change:+d}',19,GRAY)
        retained,eligible=p.get('retention',(0,0)); txt(705,570,f'첫 기록 입장 후 7일 활동: {retained}/{eligible}명' if eligible else '7일 관찰 완료 가입자 없음',19,GRAY)
        for i,(k,v) in enumerate([('입장',joins),('퇴장',leaves),('경고',warnings)]): metric(20+i*390,620,380,k,f'{v}회')
    out=io.BytesIO(); im.save(out,format='PNG',optimize=True); return out.getvalue()
@lru_cache(maxsize=16)
def cached_render(serialized):
    return render(json.loads(serialized))

def payload(kind,*args,**kw): return dict(kind=kind,args=args,**kw)
async def message(p):
    from .database import db_connect
    from linebot.v3.messaging import ImageMessage,TextMessage
    base=settings.public_base_url or os.getenv('RENDER_EXTERNAL_URL','').rstrip('/')
    try:
        if not base.startswith('https://'): raise ValueError('HTTPS PUBLIC_BASE_URL required')
        data=await asyncio.to_thread(cached_render,json.dumps(p,ensure_ascii=False,sort_keys=True)); token=secrets.token_urlsafe(32)
        async with db_connect() as db:
            await db.execute('DELETE FROM report_images WHERE expires_at<=?',(int(time.time()),))
            await db.execute('INSERT INTO report_images(token,image_data,expires_at) VALUES(?,?,?)',(token,data,int(time.time())+86400))
        url=f'{base}/report-images/{token}'; return ImageMessage(original_content_url=url,preview_image_url=url)
    except Exception:
        logging.getLogger(__name__).exception('Report image failed')
        from . import flex_reports as f
        bubble=getattr(f,p['kind'])(*p['args']); lines=[]
        def walk(node):
            if isinstance(node,dict):
                if node.get('type')=='text': lines.append(node['text'])
                for v in node.values(): walk(v)
            elif isinstance(node,list):
                for v in node: walk(v)
        walk(bubble)
        if p.get('room_name'): lines.insert(0,'집계: '+p['room_name'])
        return TextMessage(text=('이미지 생성 실패 · 텍스트 대체\n'+'\n'.join(lines))[:4500])
