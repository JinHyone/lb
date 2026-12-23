"""Permission-aware command reference. Hidden commands are intentionally omitted."""

from .command_registry import SECTIONS, DELEGABLE, HIDDEN, COMMAND_ALIASES, allowed as command_allowed


def build_help(activity_standard: str, *, admin=False, granted=(), section='') -> str:
    def allowed(key):
        return key not in HIDDEN and command_allowed(key, admin=admin, granted=granted)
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
    if not head.startswith('/') or COMMAND_ALIASES.get(head.casefold()) in HIDDEN: return None
    result = build_help('',admin=admin,granted=granted,section=head)
    return result if result.startswith('명령어 검색\n') else None
