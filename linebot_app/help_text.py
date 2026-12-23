"""Permission-aware command reference. Hidden commands are intentionally omitted."""

from .personal import COMMANDS

SECTIONS = {
    "개인": [("personal", f"{cmd} — {desc}") for cmd,desc in COMMANDS.items()],
    '통계': [('stats me','/통계 나 — 내 채팅 통계'), ('stats','/통계 — 본방 누적 통계'), ('stats user','/통계 @사용자 — 개인 통계'), ('stats day','/통계 -7 — 7일 전 통계 (최대 365일)'), ('stats all','/통계 전체 — 전체 통계'), ('stats group','/통계 대화방 — 대화방별 통계')],
    '분석': [('user_search','/검색 닉네임 — 현재·과거 닉네임 검색 (번호 선택 5분)'), ('user_report','/유저 @사용자 또는 /유저 번호 — 사용자 정보'), ('nickname_report','/닉변 @사용자 또는 /닉변 번호 — 전체 방의 닉네임 변경 15건'), ('weekly_report','/분석 — 이번 주 활동 분석'), ('weekly_report','/분석 지난주 — 지난주 활동'), ('weekly_report','/분석 이번주 — 이번 주 활동'), ('weekly_report','/분석 한달 — 최근 30일'), ('activity_report','/분석 시간대 — 최근 7일'), ('activity_report','/분석 시간대 30 — 기간 지정 (1~90일)')],
    '관리': [('warnings','/경고 @사용자 — 경고 부여'), ('warnings','/경고 취소 @사용자 — 경고 취소'), ('warnings','/경고 — 경고 현황'), ('warning_alerts','/경고주의 — 기준 도달 조회'), ('low_activity','/소통미달 · /소통미달 -1 — 오늘·어제 미달'), ('activity_settings','/설정 소통 — 소통 기준 설정'), ('keyword_settings','/키워드 설정 안녕 3 — 반응 등록'), ('keyword_settings','/키워드 목록 · /키워드 삭제 안녕 · /키워드 취소'), ('membership','/입퇴장 — 본방 기록'), ('membership','/입퇴장 전체 — 전체 방 기록'), ('membership','/입퇴장 @사용자 — 사용자별 전체 방 기록')],
    '설정': [('settings_overview','/설정 — 현재 설정'), ('main_room_settings','/설정 본방 · /설정 본방 해제'), ('admin_report_room','/설정 관리자방 · /설정 관리자방 해제'), ('weekly_report','/설정 주간보고 켜기 · /설정 주간보고 끄기'), ('role_settings','/설정 역할 — 역할 이모티콘'), ('permission_settings','/설정 권한 — 직급별 권한'), ('welcome_settings','/설정 환영 — 현재 방 환영 메시지'), ('welcome_settings','/설정 환영 문구 {이름}님, 환영합니다!'), ('welcome_settings','/설정 환영 켜기 · /설정 환영 끄기 · /설정 환영 초기화')],
}
DELEGABLE = {'warnings','warning_alerts','low_activity','activity_settings','keyword_settings','membership'}


def build_help(activity_standard: str, *, admin=False, granted=(), section='') -> str:
    def allowed(key):
        return key in {'stats me','personal'} or admin or (key in DELEGABLE and key in granted)
    visible = {name: [line for key,line in entries if allowed(key)] for name,entries in SECTIONS.items()}
    visible = {name: lines for name,lines in visible.items() if lines}
    if section:
        if section not in visible:
            query = section.strip().lstrip('/')
            matches = [line for entries in visible.values() for line in entries if query and query.casefold() in line.casefold()]
            if matches: return '\n'.join(['명령어 검색', *matches])
            return '조회할 수 있는 도움말: ' + ', '.join(visible)
        lines = [f'{section} 도움말', *visible[section]]
        if section == '분석': lines.append('본방의 남아 있는 채팅 기록을 분석해요. 핵심 지표, 기간별 비교 그래프, 활동 순위 5명과 시간대별 활동 분포를 이미지로 제공해요.')
        if section == '관리' and allowed('low_activity'): lines.append('현재 소통 기준: ' + activity_standard)
        if section == '설정': lines.append('설정 확인: /설정 본방 확인 · /설정 관리자방 확인 · /설정 주간보고 확인 · /설정 소통 확인 · /설정 환영 확인 · /설정 역할 확인 · /설정 권한 확인\n자동 주간 보고는 본방·관리자방 지정 후 켜면 월요일에 지난주 결과를 발송해요.')
        return '\n'.join(lines)
    lines = ['📖 도움말', '/도움말 — 명령어 안내']
    for name, entries in visible.items():
        # Show one representative entry per command family in the overview.
        seen = set(); short = []
        for entry in entries:
            family = entry.split()[0]
            if family == '/통계' and entry.startswith('/통계 나'): family = '/통계 나'
            if family not in seen: short.append(entry); seen.add(family)
        lines.extend(['', name, *short, f'상세: /도움말 {name}'])
    return '\n'.join(lines)


def usage_for(text, *, admin=False, granted=()):
    """Use the same visible reference for invalid arguments, not hidden commands."""
    head = text.split(maxsplit=1)[0] if text.strip() else ''
    if not head.startswith('/') or head in {'/멘션','/데이터베이스','/db','/mentions'}: return None
    result = build_help('',admin=admin,granted=granted,section=head)
    return result if result.startswith('명령어 검색\n') else None
