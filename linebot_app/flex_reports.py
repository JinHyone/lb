"""LINE Flex payloads; no external image or chart service required."""
NAVY='#172B40'; GREEN='#15803D'; GRAY='#64748B'
def text(value, size='sm', color='#172B40', bold=False):
    return {'type':'text','text':str(value) or '—','size':size,'color':color,'weight':'bold' if bold else 'regular','wrap':True}
def box(items, layout='vertical', **kw):
    return {'type':'box','layout':layout,'contents':items,**kw}
def row(label,value):
    return box([text(label,color=GRAY),dict(text(value,bold=True),align='end')],'horizontal',spacing='sm')
def section(label): return text(label,'md',bold=True)
def sep(): return {'type':'separator','margin':'md'}
def bar(label,n,maximum):
    width=max(1,round(100*n/max(1,maximum))) if n else 0
    track=box([box([{'type':'filler'}],height='10px',width=f'{width}%',backgroundColor=GREEN,cornerRadius='4px')] if width else [{'type':'filler'}],height='10px',backgroundColor='#E2E8F0',cornerRadius='4px')
    return box([row(label,f'{n:,}개'),track],spacing='xs')
def bubble(title,subtitle,items):
    return {'type':'bubble','size':'giga','header':box([text(title,'xl','#FFFFFF',True),text(subtitle,'xs','#B7C8D9')],backgroundColor=NAVY,paddingAll='20px',spacing='sm'),'body':box(items,spacing='md',paddingAll='20px'),'footer':box([text('한국 시간 기준 · 관리자 전용','xs',GRAY)],backgroundColor='#F1F5F9')}
def profile(name,metrics,days):
    return bubble('사용자 종합 정보',name,[section('활동 정보'),*[row(k,v) for k,v in metrics[:5]],sep(),section('최근 7일 활동'),*[bar(k,v,max(n for _,n in days)) for k,v in days],sep(),section('관리 정보'),*[row(k,v) for k,v in metrics[5:]]])
def history(name,records):
    items=[section(name),text(f'최근 변경 {len(records)}건 표시',color=GRAY)]
    for r in records: items += [sep(),text(f"{r['old_name']} → {r['new_name']}", 'md',bold=True),text(r['changed_at'], 'xs',GRAY)]
    if not records: items.append(text('감지된 변경 기록이 없습니다.'))
    return bubble('닉네임 변경 기록','최신 변경순',items)
def activity(name,days,counts,heat):
    total=sum(counts); peak=max(counts); labels=[f'{i:02d}~{i+3:02d}시' for i in range(0,24,3)]
    items=[text(f'{total:,}개','xxl',GREEN,True),row('최다 활동',labels[counts.index(peak)] if total else '기록 없음'),sep(),*[bar(k,v,peak) for k,v in zip(labels,counts)],sep(),section('요일별 활동 패턴'),box([text('요일','xxs'),*[text(f'{i:02d}','xxs') for i in range(0,24,3)]],'horizontal')]
    colors=['#EDF5F0','#CDE7D6','#9ACFAE','#55AA78','#16834A']; mx=max(max(r) for r in heat)
    for label,values in zip('월화수목금토일',heat):
        items.append(box([text(label,'xs'),*[box([{'type':'filler'}],height='15px',backgroundColor=colors[0 if not n else min(4,1+int(3*n/max(1,mx)))],cornerRadius='2px') for n in values]],'horizontal',spacing='xs'))
    return bubble('시간대별 활동 분석',f'{name} · 최근 {days}일',items)
def weekly(name,period,total,previous,users,days,top,joins,leaves,warnings):
    change=f'{(total-previous)/previous:+.1%}' if previous else '비교 기준 없음'
    return bubble('주간 활동 보고서',f'{name} · {period}',[text(f'{total:,}개','xxl',GREEN,True),row('지난주 대비',change),row('활동 인원',f'{users}명'),sep(),section('요일별 활동량'),*[bar(k,v,max(n for _,n in days)) for k,v in days],sep(),section('활동 TOP 3'),*[row(k,f'{v:,}개') for k,v in top],sep(),section('그룹 변동'),row('입장',joins),row('퇴장',leaves),row('경고',warnings)])
