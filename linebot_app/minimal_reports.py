"""Light, mobile-first analysis images. All values come from report payloads."""
import io
from PIL import Image, ImageDraw
from .report_text import draw_text
from .render_primitives import divider, progress_bar
INK='#202124'; MUTED='#666B73'; BLUE='#3978CE'; GRID='#E8EAED'; SOFT='#F5F6F8'; GREEN='#16834B'; RED='#C43D45'

def render_analysis(p):
    kind=p['kind']; a=p['args']; weekly=kind=='weekly'
    height=1030+len(a[6])*82 if weekly else 1060
    im=Image.new('RGB',(1000,height),'white'); d=ImageDraw.Draw(im)
    def text(x,y,s,size=25,color=INK,anchor='la',limit=None):
        draw_text(im,x,y,s,size,color,anchor,limit)
    def rule(y): divider(im,y,GRID)
    def card(x,y,label,value,detail='',color=MUTED):
        d.rounded_rectangle((x,y,x+448,y+144),radius=18,fill=SOFT)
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
                d.rounded_rectangle((85+j*cell,yy,85+(j+1)*cell-4,yy+28),radius=4,fill=colors[0 if not v else min(4,1+int(3*v/mx))])
        for j in range(cols):
            if cols==8 or j%3==0: text(85+(j+.5)*cell,975,f'{j*unit}시',20,MUTED,'ma')
        text(690,1010,'적음',20,MUTED)
        for i,c in enumerate(colors): d.rounded_rectangle((745+i*28,1015,768+i*28,1035),radius=3,fill=c)
        text(900,1010,'많음',20,MUTED)
    out=io.BytesIO(); im.save(out,format='PNG',optimize=True); return out.getvalue()
