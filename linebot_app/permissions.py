"""Serialize role permission updates without changing role identification."""

import json
from .command_registry import DELEGABLE
import hmac


async def update_role_permission(role, command, enabled):
    from .database import db_connect
    if role not in {'부방장', '여자', '남자미클', '남자노미클'} or command not in DELEGABLE:
        raise ValueError('Invalid role or command')
    async with db_connect() as db:
        async with db.conn.transaction():
            await db.execute("INSERT INTO bot_metadata(key,value) VALUES(?,?) ON CONFLICT(key) DO NOTHING", ('role_permissions', '{}'))
            row = await (await db.execute('SELECT value FROM bot_metadata WHERE key=? FOR UPDATE', ('role_permissions',))).fetchone()
            data = json.loads(row[0])
            if not isinstance(data, dict):
                raise ValueError('Invalid stored role permissions')
            granted = set(data.get(role, []))
            if enabled:
                granted.add(command)
            else:
                granted.discard(command)
            data[role] = sorted(granted)
            await db.execute('UPDATE bot_metadata SET value=? WHERE key=?', (json.dumps(data, ensure_ascii=False), 'role_permissions'))


# security
"""Shared constant-time token comparison, including non-ASCII inputs."""

def token_matches(expected: str | None, supplied: str | None) -> bool:
    if not expected or not supplied:
        return False
    return hmac.compare_digest(expected.encode("utf-8"), supplied.encode("utf-8"))

# Explicit command access overrides. Security settings remain administrator-only.
ROLES = ("방장", "관리자", "부방장", "인증자", "여자", "남자미클", "남자노미클")
ASSIGNABLE_ROLES = ("부방장", "인증자", "여자", "남자미클", "남자노미클")
PROTECTED = frozenset({"permission_settings", "role_settings", "main_room_settings", "admin_report_room", "db", "nickname_generate"})


def access_key(key, text):
    if key == "personal":
        return "personal:" + text.split(maxsplit=1)[0]
    return key


def command_catalog():
    from .command_registry import COMMAND_ALIASES, COMMANDS, REGISTRY
    from .cooldowns import DEFAULTS
    catalog = {}
    for alias, key in COMMAND_ALIASES.items():
        if alias.startswith("/") and key in REGISTRY and key not in PROTECTED:
            catalog[alias[1:]] = key
    for cmd in COMMANDS:
        catalog[cmd[1:]] = "personal:" + cmd
    catalog.update({"통계 나": "stats me", "통계 전체": "stats all", "통계 대화방": "stats group",
                    "통계 대상": "stats user", "분석 시간대": "activity_report",
                    "분석": "weekly_report", "검색": "user_search", "선택": "search_select",
                    "유저": "user_report", "닉변": "nickname_report", "설정": "settings_overview"})
    return catalog


def fixed_command_catalog():
    """Commands whose administrator-only access cannot be delegated."""
    from .command_registry import COMMAND_ALIASES, HIDDEN
    fixed = {alias: key for alias, key in COMMAND_ALIASES.items()
             if key in PROTECTED and key not in HIDDEN}
    fixed["/관리자방설정"] = "admin_report_room"
    return fixed


def resolve_override_name(name):
    return command_catalog().get(name.strip().lstrip("/"))


def parse_access_edit(text):
    try:
        subject_and_command, action = text.rsplit(maxsplit=1)
    except ValueError:
        raise ValueError("사용법 /권한설정 역할 인증자 경고 허용") from None
    if action not in {"허용", "차단", "기본"}:
        raise ValueError("허용, 차단, 기본 중 하나를 입력해 주세요.")
    catalog = command_catalog()
    for name in sorted(catalog, key=len, reverse=True):
        for spelling in (name, "/" + name):
            suffix = " " + spelling
            if subject_and_command.endswith(suffix):
                return subject_and_command[:-len(suffix)].strip(), name, catalog[name], action
    for name in fixed_command_catalog():
        if subject_and_command.endswith(" " + name) or subject_and_command.endswith(" " + name.lstrip("/")):
            raise ValueError(name + " 명령어는 관리자 전용이라 권한을 변경할 수 없어요.")
    raise ValueError("설정할 수 없는 명령어예요. /권한설정 목록을 확인해 주세요.")


def effective_rules(rows, roles, user_id):
    """User rules take precedence; conflicting role rules deny access."""
    role_rules, user_rules = {}, {}
    for row in rows:
        key = row["command"]
        if key in PROTECTED:
            continue
        if row["scope"] == "user" and row["subject"] == user_id:
            user_rules[key] = row["enabled"]
        elif row["scope"] == "role" and row["subject"] in roles:
            role_rules[key] = role_rules.get(key, True) and row["enabled"]
    return {**role_rules, **user_rules}


async def load_access(db, roles, user_id):
    rows = await (await db.execute(
        "SELECT scope,subject,command,enabled FROM command_access_rules WHERE "
        "(scope='role' AND subject=ANY(?::text[])) OR (scope='user' AND subject=?)",
        (list(roles), user_id or ""),
    )).fetchall()
    return effective_rules(rows, roles, user_id)


async def set_access(scope, subject, command, enabled):
    from .database import db_connect
    if scope not in {"role", "user"} or command in PROTECTED or command not in command_catalog().values():
        raise ValueError("설정할 수 없는 명령어예요.")
    if scope == "role" and subject not in ASSIGNABLE_ROLES:
        raise ValueError("설정할 수 없는 직급이에요.")
    async with db_connect() as db:
        if scope == "user" and not await (await db.execute("SELECT 1 FROM users WHERE user_id=?", (subject,))).fetchone():
            raise ValueError("사용자를 찾지 못했어요.")
        if enabled is None:
            await db.execute("DELETE FROM command_access_rules WHERE scope=? AND subject=? AND command=?",
                             (scope, subject, command))
        else:
            await db.execute("""INSERT INTO command_access_rules(scope,subject,command,enabled) VALUES(?,?,?,?)
                ON CONFLICT(scope,subject,command) DO UPDATE SET enabled=excluded.enabled""",
                (scope, subject, command, enabled))


async def list_access(scope, subject):
    from .database import db_connect
    async with db_connect() as db:
        return await (await db.execute(
            "SELECT command,enabled FROM command_access_rules WHERE scope=? AND subject=? ORDER BY command",
            (scope, subject),
        )).fetchall()
