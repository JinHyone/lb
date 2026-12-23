import io
from datetime import date,timedelta
from PIL import Image,ImageDraw
from .report_text import draw_text
from .render_primitives import divider, progress_bar
from .personal import progress

INK='#202124'; MUTED='#687386'; BLUE='#6487BD'; SOFT='#F3F5F8'; GRID='#E5EAF1'

def render_personal(command,p):
    im=Image.new('RGB',(1000,1100),'white'); d=ImageDraw.Draw(im)
    def txt(x,y,s,size=28,color=INK,anchor='la',limit=900): draw_text(im,x,y,str(s),size,color,anchor,limit)
    def rule(y): divider(im,y,GRID)
    def bar(x,y,w,f): progress_bar(im,x,y,w,f,GRID,BLUE)
    def card(i,y,label,value,detail=''):
        x=40+472*(i%2); y+=145*(i//2)
        d.rounded_rectangle((x,y,x+448,y+130),16,fill=SOFT)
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
            n=p['days'].get(day.isoformat(),0); x=90+(i//7)*61;y=865+(i%7)*26; d.rounded_rectangle((x,y,x+49,y+21),4,fill=colors[0 if not n else min(4,1+int(3*n/mx))])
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
    out=io.BytesIO(); im.save(out,format='PNG',optimize=True); return out.getvalue()
