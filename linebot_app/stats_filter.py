from __future__ import annotations

import re

_IGNORED_SHORT_REACTIONS = re.compile(
    r"^(?:ㅋ+|ㅎ+|ㅠ+|ㅜ+|ㅡ+|ㅇㅇ+|ㄴㄴ+|ㅇㅋ+|ㄱㄱ+|ㅊㅋ+|ㄴㅇㅅ+)$"
)


def is_countable_message(message_type: str, message_text: str | None) -> bool:
    """통계에 반영할 의미 있는 일반 텍스트인지 판별한다."""
    if message_type != "text" or not message_text:
        return False
    raw = message_text.strip()
    normalized = re.sub(r"[\s\W_]+", "", raw)
    if not normalized or raw.startswith("/"):
        return False
    if _IGNORED_SHORT_REACTIONS.fullmatch(normalized):
        return False
    # 짧더라도 단어·질문·답변은 그대로 인정한다.
    return True
