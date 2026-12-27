"""Generate a copyable nickname without changing LINE profiles or permissions."""
import unicodedata

GENDERS = {"남자": "남자노미클", "남성": "남자노미클", "남": "남자노미클",
           "여자": "여자", "여성": "여자", "여": "여자"}
DEFAULT_ICONS = {"남자노미클": "🎢", "여자": "👩"}
STYLES = {"돔": "𝓓", "스위치": "𝓢𝔀", "섭": "𝓢", "바닐라": "𝓥"}
SUPERSCRIPT = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


def generate_nickname(arguments: str, role_emojis: dict) -> str:
    parts = arguments.split()
    if len(parts) != 4:
        raise ValueError("사용법: /닉생성 성별 이름 두자리숫자 성향\n예: /닉생성 남자 준이 09 바닐라")
    gender, name, age, style = parts
    role = GENDERS.get(gender)
    if not role:
        raise ValueError("성별은 남자 또는 여자로 입력해 주세요.")
    if not 1 <= len(name) <= 20 or any(unicodedata.category(c).startswith("C") or c in "/_" for c in name):
        raise ValueError("이름은 공백과 특수 구분자 없이 1~20자로 입력해 주세요.")
    if len(age) != 2 or not age.isascii() or not age.isdigit():
        raise ValueError("숫자는 예시처럼 09 등 두 자리로 입력해 주세요.")
    if style not in STYLES:
        raise ValueError("성향은 돔, 스위치, 섭, 바닐라 중에서 골라 주세요.")
    icon = (role_emojis.get(role) or "").strip() or DEFAULT_ICONS[role]
    return f"{icon}{name}{age.translate(SUPERSCRIPT)}_{STYLES[style]}"
