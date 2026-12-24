"""Resolve report fonts independently of the working directory."""

import os
from pathlib import Path
from functools import lru_cache
from PIL import ImageFont
import unicodedata
from fontTools.ttLib import TTFont
import regex
from PIL import Image, ImageDraw, ImageFont
from PIL import ImageDraw
import io
from PIL import Image, ImageDraw
from datetime import date,timedelta
from PIL import Image,ImageDraw
from .personal import progress


ROOT = Path(__file__).resolve().parent.parent

@lru_cache(maxsize=64)
def font(size, bold=False):
    weight = 'Bold' if bold else 'Regular'
    candidates = [os.getenv('REPORT_FONT_BOLD_PATH' if bold else 'REPORT_FONT_PATH'),
                  ROOT / 'fonts' / f'Pretendard-{weight}.otf',
                  os.getenv('REPORT_FONT_PATH'),
                  '/usr/share/fonts/opentype/noto/NotoSansCJK-'+weight+'.ttc',
                  '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc']
    for path in candidates:
        if path:
            try:
                return ImageFont.truetype(str(path), size, index=1 if str(path).endswith('.ttc') else 0)
            except OSError:
                continue
    raise OSError('Korean report font unavailable; run python install_report_fonts.py during build')


# report_text
"""Mixed Korean and color emoji text, preserving grapheme clusters."""

EMOJI = regex.compile(r'\p{Extended_Pictographic}|\p{Regional_Indicator}|\u20e3')

@lru_cache(maxsize=1)
def emoji_font():
    for path in (os.getenv('REPORT_EMOJI_FONT_PATH'), ROOT/'fonts'/'NotoColorEmoji.ttf', '/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf'):
        if path:
            try: return ImageFont.truetype(str(path),109)
            except OSError: pass
    return None

@lru_cache(maxsize=512)
def emoji_tile(cluster,size):
    f=emoji_font()
    if f is None: return None
    try:
        l,t,r,b=f.getbbox(cluster)
        tile=Image.new('RGBA',(max(1,r-l),max(1,b-t)))
        ImageDraw.Draw(tile).text((-l,-t),cluster,font=f,embedded_color=True)
        bounds=tile.getbbox()
        if not bounds: return None
        tile=tile.crop(bounds)
        tile.thumbnail((size,size),Image.Resampling.LANCZOS)
        return tile
    except (OSError,ValueError): return None

@lru_cache(maxsize=64)
def coverage(path, index):
    try:
        with TTFont(path, fontNumber=index, lazy=True) as tt:
            return frozenset(tt.getBestCmap() or {})
    except (OSError, ValueError, KeyError):
        return frozenset()

@lru_cache(maxsize=64)
def fallback_fonts(size):
    paths = [ROOT/'fonts'/'STIXTwoMath-Regular.ttf',
             ROOT/'fonts'/'NotoSansSymbols2-Regular.ttf',
             ROOT/'fonts'/'NotoSansCJKkr-Regular.otf',
             '/usr/share/fonts/truetype/noto/NotoSansMath-Regular.ttf',
             '/usr/share/fonts/truetype/noto/NotoSansSymbols2-Regular.ttf',
             '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc']
    result = []
    for path in paths:
        try:
            result.append(ImageFont.truetype(str(path), size, index=1 if str(path).endswith('.ttc') else 0))
        except OSError:
            pass
    return tuple(result)

def supports(f, cluster):
    cmap = coverage(str(f.path), f.index)
    return all(ord(c) in cmap or c in '\u200d\ufe0e\ufe0f' for c in cluster)

@lru_cache(maxsize=4096)
def choose_text(cluster, size):
    primary = font(size, bold=size>=30)
    fonts = (primary,) + fallback_fonts(size)
    for candidate in (cluster, unicodedata.normalize('NFKC', cluster)):
        for f in fonts:
            if supports(f, candidate):
                return candidate, f
    return '[?]', primary

def draw_text(im,x,y,value,size,color,anchor='la',limit=None):
    d=ImageDraw.Draw(im); f=font(size,bold=size>=30)
    parts=[]
    for c in regex.findall(r'\X',str(value).replace('\n',' ')):
        tile=emoji_tile(c,size) if EMOJI.search(c) else None
        if tile is not None:
            parts.append((tile,None,size))
        else:
            text, face=choose_text(c,size)
            if text=='[?]' and EMOJI.search(c): text='[이모지]'
            parts.append((text,face,d.textlength(text,font=face)))
    width=sum(w for _,_,w in parts)
    if limit is not None and width>limit:
        ell=d.textlength('…',font=f)
        while parts and width+ell>limit:
            width-=parts.pop()[2]
        if ell<=limit:
            parts.append(('…',f,ell)); width+=ell
    if anchor[0]=='r': x-=width
    elif anchor[0]=='m': x-=width/2
    bbox=f.getbbox('한',anchor='l'+anchor[1]); center=y+(bbox[1]+bbox[3])/2
    baseline=y+(f.getmetrics()[0] if anchor[1]=='a' else 0)
    for item,face,w in parts:
        if isinstance(item,Image.Image): im.paste(item,(round(x+(w-item.width)/2),round(center-item.height/2)),item)
        else: d.text((x,baseline),item,font=face,fill=color,anchor='ls')
        x+=w


# render_primitives
"""Shared drawing primitives for light report layouts."""

def divider(image, y, color, left=40, right=960):
    ImageDraw.Draw(image).line((left,y,right,y),fill=color,width=2)

def progress_bar(image,x,y,width,fraction,track,accent,height=20):
    d=ImageDraw.Draw(image)
    d.rounded_rectangle((x,y,x+width,y+height),height//2,fill=track)
    if fraction>0:
        d.rounded_rectangle((x,y,x+max(1,int(width*min(1,fraction))),y+height),height//2,fill=accent)


# minimal_reports
"""Light, mobile-first analysis images. All values come from report payloads."""


def render_analysis(p):
    INK='#202124'; MUTED='#666B73'; BLUE='#3978CE'; GRID='#E8EAED'; SOFT='#F5F6F8'; GREEN='#16834B'; RED='#C43D45'
    kind=p['kind']; a=p['args']; weekly=kind=='weekly'
    height=1030+len(a[6])*82 if weekly else 1060
    im=Image.new('RGB',(1000,height),'white'); d=ImageDraw.Draw(im)
    def text(x,y,s,size=25,color=INK,anchor='la',limit=None):
        draw_text(im,x,y,s,size,color,anchor,limit)
    def rule(y): divider(im,y,GRID)
    def card(x,y,label,value,detail='',color=MUTED):
        card_background(d,x,y,448,144,18,SOFT)
        text(x+22,y+13,label,24,MUTED); text(x+22,y+43,value,43,limit=404)
        text(x+22,y+101,detail,23,color,limit=404)
    def change(v,old):
        return (f'{(v-old)/old:+.1%}',GREEN if v>old else RED if v<old else MUTED) if old else ('이전 기록 없음' if v else '변화 없음',MUTED)
    def chart(values,previous,labels,y,h,bars=False):
        x0,x1=112,950; bottom=y+h; peak=max(values+previous+[1]); step=(x1-x0)/max(1,len(values)); xs=[x0+step*(i+.5) for i in range(len(values))]
        for i in range(5):
            yy=bottom-h*i/4; d.line((x0,yy,x1,yy),fill=GRID,width=2); text(x0-10,yy-14,f'{peak*i/4:,.0f}',20,MUTED,'ra')
        if bars:
            for x,v in zip(xs,values):
                if v: d.rounded_rectangle((x-step*.33,bottom-h*v/peak,x+step*.33,bottom),radius=3,fill=BLUE if v==peak else '#A4BFE9')
        else:
            for seq,c in [(previous,'#A9ADB5'),(values,BLUE)]:
                pts=[(x,bottom-h*v/peak) for x,v in zip(xs,seq)]
                if len(pts)>1: d.line(pts,fill=c,width=5,joint='curve')
                for x,yy in pts: d.ellipse((x-5,yy-5,x+5,yy+5),fill=c)
        for i,(x,label) in enumerate(zip(xs,labels)):
            if not bars or i%3==0: text(x,bottom+10,label,20,MUTED,'ma')
    if weekly:
        name,period,total,previous,users,days,top,joins,leaves,warnings=a
        text(40,25,p.get('title','활동 분석'),40); text(40,81,f'{name} · {period}',24,MUTED,limit=920)
        pu=p.get('previous_users',users); span=max(1,p.get('span',len(days)))
        card(40,130,'채팅 수',f'{total:,}개',*change(total,previous)); card(512,130,'활동 인원',f'{users:,}명',*change(users,pu))
        card(40,290,'하루 평균',f'{total/span:,.1f}개',*change(total,previous)); card(512,290,'상위 10% 채팅 비중',f'{p.get("concentration",0):.1%}','활동 집중도')
        text(40,465,'기간별 채팅량',32)
        for x,c,label in [(590,'#A9ADB5','이전 기간'),(790,BLUE,'현재 기간')]:
            d.line((x,487,x+26,487),fill=c,width=5); text(x+36,472,label,22,MUTED)
        chart([v for _,v in days],p.get('previous_days',[]),[k for k,_ in days],530,210)
        rule(795); text(40,812,'활동 순위',32)
        if not top: text(40,865,'활동 기록 없음',24,MUTED)
        for i,(name,v) in enumerate(top):
            y=865+i*82; text(40,y,str(i+1),25,MUTED); text(95,y,name,28,limit=550); text(800,y,f'{v:,}개',28,anchor='ra')
            changes=p.get('rank_changes',[]); ch=changes[i] if i<len(changes) else None
            text(960,y,'신규' if ch is None else f'▲ {ch}' if ch>0 else f'▼ {-ch}' if ch<0 else '—',23,GREEN if ch and ch>0 else RED if ch and ch<0 else MUTED,'ra')
            d.rounded_rectangle((95,y+44,800,y+54),radius=5,fill=GRID)
            if v: d.rounded_rectangle((95,y+44,95+705*v/max(1,top[0][1]),y+54),radius=5,fill=BLUE)
        y=875+len(top)*82; rule(y); text(40,y+15,'운영 현황',30)
        for i,(label,v) in enumerate([('입장',joins),('퇴장',leaves),('경고',warnings)]):
            x=190+i*310; text(x,y+60,label,23,MUTED,'ma'); text(x,y+91,f'{v:,}'+('회' if i==2 else '명'),32,anchor='ma')
        # Expand canvas for the final cohort row without changing chart scale.
        final=Image.new('RGB',(1000,y+205),'white'); final.paste(im,(0,0)); im=final; d=ImageDraw.Draw(im)
        rule(y+140); retained,eligible=p.get('retention',(0,0)); text(40,y+153,'신규 가입자 7일 내 활동률',24,MUTED); text(960,y+153,f'{retained/eligible:.1%} ({retained}/{eligible}명)' if eligible else '대상 없음',24,anchor='ra')
    else:
        name,days,counts,heat=a; hourly=p.get('hourly',heat); cols=len(hourly[0]); values=[sum(r[i] for r in hourly) for i in range(cols)]; totals=[sum(r) for r in hourly]; total=sum(values); peak=max(values+[1]); idx=values.index(max(values)); weekday=totals.index(max(totals)); unit=24//cols
        text(40,25,'시간대별 활동 분석',40); text(40,81,f'{name} · 최근 {days}일',24,MUTED,limit=920)
        card(40,130,'가장 활발한 시간',f'{idx*unit:02d}시' if unit==1 and total else f'{idx*unit:02d}~{(idx+1)*unit:02d}시' if total else '기록 없음',f'{max(values):,}개')
        card(512,130,'가장 활발한 요일','월화수목금토일'[weekday]+'요일' if total else '기록 없음',f'{max(totals):,}개')
        text(40,305,'시간대별 채팅량',32); chart(values,[],[f'{i*unit}시' for i in range(cols)],370,220,True)
        rule(645); text(40,665,'요일별 활동 분포',32)
        colors=['#F0F3F8','#DCE8F8','#ADC9ED','#75A3E0','#3978CE']; mx=max([v for r in hourly for v in r]+[1]); cell=870/cols
        for i,r in enumerate(hourly):
            yy=725+i*35; text(50,yy,'월화수목금토일'[i],23,MUTED)
            for j,v in enumerate(r):
                d.rounded_rectangle((85+j*cell,yy,85+(j+1)*cell-4,yy+28),radius=4,fill=heat_color(colors,v,mx))
        for j in range(cols):
            if cols==8 or j%3==0: text(85+(j+.5)*cell,975,f'{j*unit}시',20,MUTED,'ma')
        text(690,1010,'적음',20,MUTED)
        for i,c in enumerate(colors): d.rounded_rectangle((745+i*28,1015,768+i*28,1035),radius=3,fill=c)
        text(900,1010,'많음',20,MUTED)
    return png_bytes(im)


# personal_render



def render_personal(command,p):
    INK='#202124'; MUTED='#687386'; BLUE='#6487BD'; SOFT='#F3F5F8'; GRID='#E5EAF1'
    im=Image.new('RGB',(1000,1100),'white'); d=ImageDraw.Draw(im)
    def txt(x,y,s,size=28,color=INK,anchor='la',limit=900): draw_text(im,x,y,str(s),size,color,anchor,limit)
    def rule(y): divider(im,y,GRID)
    def bar(x,y,w,f): progress_bar(im,x,y,w,f,GRID,BLUE)
    def card(i,y,label,value,detail=''):
        x=40+472*(i%2); y+=145*(i//2)
        card_background(d,x,y,448,130,16,SOFT)
        txt(x+20,y+12,label,24,MUTED); txt(x+20,y+42,value,40,limit=408); txt(x+20,y+94,detail,22,MUTED,limit=408)
    def chart(items,y):
        peak=max([n for _,n in items]+[1]); step=880/max(1,len(items)); bottom=y+200
        for i in range(5):
            yy=bottom-i*50; d.line((70,yy,950,yy),fill=GRID,width=2)
        for i,(label,n) in enumerate(items):
            x=70+step*(i+.5); h=180*n/peak
            if n: d.rounded_rectangle((x-step*.28,bottom-h,x+step*.28,bottom),4,fill=BLUE)
            txt(x,bottom-h-30,f'{n:,}',22,anchor='ma'); txt(x,bottom+12,label,22,MUTED,'ma')
    today=date.fromisoformat(p['today']); rank=lambda r:f'{r}위' if r else '기록 없음'
    titles={'/내정보':'개인 활동 프로필','/내순위':'나의 활동 순위','/내소통':'나의 소통 현황','/내기록':'나의 활동 기록'}
    txt(40,30,titles[command],44); txt(40,92,f"{p['name']} · {p['today']}",26,MUTED,limit=920)
    if command=='/내정보':
        txt(40,150,f"Lv. {p['level']}",76,BLUE); txt(960,180,f"{p['xp']:,} / {p['need']:,} EXP",32,anchor='ra'); bar(40,250,920,p['xp']/p['need']); txt(40,285,f"다음 레벨까지 {p['need']-p['xp']:,} EXP",25,MUTED)
        for i,(label,value) in enumerate([('누적 경험치',f"{p['total']:,}"),('전체 레벨 순위',rank(p['rank'])),('오늘 유효 채팅',f"{p['ranks'][0][1]:,}개"),('활동 일수',f"{p['active']}일"),('현재 연속 활동',f"{p['current']}일"),('최장 연속 활동',f"{p['best']}일")]): card(i,340,label,value)
        rule(780); txt(40,800,'최근 90일 활동',32); start=today-timedelta(days=89); start-=timedelta(days=start.weekday()); mx=max([p['days'].get((today-timedelta(days=i)).isoformat(),0) for i in range(90)]+[1]); colors=['#EDF1F5','#C6D7ED','#95B3DC','#6487BD','#365B93']
        for i,label in enumerate('월화수목금토일'): txt(40,865+i*26,label,20,MUTED)
        for i in range((today-start).days+1):
            day=start+timedelta(days=i)
            if day<today-timedelta(days=89): continue
            n=p['days'].get(day.isoformat(),0); x=90+(i//7)*61;y=865+(i%7)*26; d.rounded_rectangle((x,y,x+49,y+21),4,fill=heat_color(colors,n,mx))
            if day.day<=7 and day.weekday()==0: txt(x,840,f'{day.month}월',19,MUTED)
        txt(700,1060,'적음',20,MUTED); txt(950,1060,'많음',20,MUTED,'ra')
        for i,c in enumerate(colors): d.rounded_rectangle((755+i*27,1065,777+i*27,1085),3,fill=c)
    elif command=='/내순위':
        for i,(label,(r,n)) in enumerate(zip(('오늘','이번 주','최근 30일'),p['ranks'])): card(i,150,label,rank(r),f'{n:,}개')
        card(3,150,'전체 레벨',rank(p['rank']),f"Lv. {p['level']}"); rule(445); txt(40,465,'내 주변 레벨 순위',32)
        for i,r in enumerate(p.get('nearby',[])):
            y=525+i*85
            if r['mine']: d.rounded_rectangle((40,y,960,y+70),12,fill=SOFT)
            txt(60,y+15,rank(r['rank']),28,MUTED); txt(180,y+15,r['name'],32,limit=480); txt(940,y+15,f"Lv. {progress(r['total_count'])[0]}",32,BLUE,'ra')
        if not p.get('nearby'): txt(40,530,'순위 기록 없음',28,MUTED)
        im=im.crop((0,0,1000,980))
    elif command=='/내소통':
        n=p.get('communication_count',p['ranks'][0][1]); t=p['threshold']; txt(40,155,f'{n:,} / {t:,}개' if t else f'{n:,}개',65,BLUE)
        if t: bar(40,250,920,n/t); txt(960,285,f'{n/t:.1%}',28,BLUE,'ra')
        else: txt(40,250,'소통 기준 적용 대상 아님',28,MUTED)
        card(0,335,'남은 채팅',('달성 완료' if n>=t else f'{t-n:,}개') if t else '해당 없음'); card(1,335,'마감까지 남은 시간',f"{p['seconds']//3600}시간 {p['seconds']//60%60}분")
        rule(490); txt(40,515,'최근 7일 유효 채팅',32); chart([(str((today-timedelta(days=i)).day)+'일',p['days'].get((today-timedelta(days=i)).isoformat(),0)) for i in range(6,-1,-1)],580); txt(40,845,'소통량은 전체 메시지, 경험치는 유효 채팅 기준',24,MUTED); im=im.crop((0,0,1000,910))
    else:
        for i,(label,value) in enumerate([('최고 일일 채팅',f"{p['peak']:,}개"),('최고 주간 채팅',f"{p['peak_week']:,}개"),('최장 연속 활동',f"{p['best']}일"),('현재 연속 활동',f"{p['current']}일")]): card(i,150,label,value)
        rule(445); txt(40,465,'월별 유효 채팅',32); chart([(m[5:]+'월',n) for m,n in p['months']],530); rule(790); txt(40,810,'최근 레벨 달성 기록',32)
        for i,(l,day) in enumerate(reversed(p['milestones'])): txt(40,860+i*40,f'Lv. {l} 달성',27,BLUE); txt(960,860+i*40,day,25,MUTED,'ra')
        if not p['milestones']: txt(40,860,'확인 가능한 기록 없음',25,MUTED)
    return png_bytes(im)


def png_bytes(im):
    out=io.BytesIO(); im.save(out,format="PNG",optimize=True); return out.getvalue()

def heat_color(colors, value, maximum):
    return colors[0 if not value else min(4,1+int(3*value/maximum))]


def card_background(draw,x,y,width,height,radius,color):
    draw.rounded_rectangle((x,y,x+width,y+height),radius=radius,fill=color)


def render_fun(p):
    im=Image.new('RGB',(1000, max(520,220+len(p.get('items',[]))*62) if 'points' not in p else 1000),'white'); d=ImageDraw.Draw(im)
    def txt(x,y,s,size=28,color='#202124',anchor='la',limit=920): draw_text(im,x,y,str(s),size,color,anchor,limit)
    txt(40,30,p['title'],44); txt(40,92,p['subtitle'],25,'#687386')
    if 'points' in p:
        for i,(label,value) in enumerate(p['summary']):
            x=40+i*310; card_background(d,x,150,300,110,12,'#F3F5F8'); txt(x+12,160,label,22,'#687386'); txt(x+12,200,value,32,limit=276)
        for index,label,y in [(2,'레벨 성장 추이',310),(1,'누적 경험치',610)]:
            txt(40,y,label,30); pts=p['points']; vals=[r[index] for r in pts]; lo=min(vals); hi=max(vals); span=max(1,hi-lo)
            for j in range(4):
                yy=y+240-j*55; d.line((130,yy,950,yy),fill='#E5EAF1',width=2); txt(115,yy-12,f'{lo+span*j/3:,.0f}',20,'#687386','ra')
            coords=[(130+820*i/max(1,len(vals)-1),y+240-165*(v-lo)/span) for i,v in enumerate(vals)]
            if len(coords)>1: d.line(coords,fill='#6487BD',width=5)
            else:
                x,z=coords[0]; d.ellipse((x-4,z-4,x+4,z+4),fill='#6487BD')
            txt(130,y+250,pts[0][0],20,'#687386'); txt(950,y+250,pts[-1][0],20,'#687386','ra')
    else:
        items=p.get('items',[])
        if '키워드' in p['title'] and items:
            # Compact word cloud above the frequency list, using the shared font renderer.
            im=Image.new('RGB',(1000,im.height+250),'white'); d=ImageDraw.Draw(im)
            txt(40,30,p['title'],44); txt(40,92,p['subtitle'],25,'#687386')
            for i,(word,count) in enumerate(items[:6]):
                x=190+(i%3)*310; y=155+(i//3)*105
                txt(x,y,word, min(48,22+int(26*count/max(v for _,v in items))),'#6487BD','ma',280)
        peak=max([v for _,v in items]+[1]);
        if not items: txt(40,170,'집계 진행 중' if p.get('index_pending') else '기록 없음',32)
        for i,(name,n) in enumerate(items):
            y=150+i*62+(250 if '키워드' in p['title'] else 0); txt(40,y,f'{i+1}. {name}',26,limit=590); txt(960,y,f'{n:,}회 · {p["keyword_details"][name]["users"]}명' if name in p.get('keyword_details',{}) else f'{n:,}',24,anchor='ra'); progress_bar(im,40,y+37,920,n/peak,'#E5EAF1','#6487BD',12)
    if p.get('rising'):
        old=im; im=Image.new('RGB',(1000,old.height+80+48*len(p['rising'])),'white'); im.paste(old,(0,0)); txt(40,old.height,'급상승 키워드',32)
        for i,(word,pct,n) in enumerate(p['rising']):
            txt(40,old.height+52+i*48,word,26,limit=650); txt(960,old.height+52+i*48,'새로운 키워드' if pct is None else f'+{pct:,}%',24,'#26835A','ra')
    if p.get('index_pending') and items: txt(40,im.height-42,'집계 진행 중 · 현재까지의 결과',22,'#687386')
    if p.get('note'): txt(40,im.height-42,p['note'],19,'#687386')
    return png_bytes(im)
