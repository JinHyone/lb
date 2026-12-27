"""Parse optional warning count and reason without changing target syntax."""

def parse_warning_options(text):
    if "|" not in text:
        return text, 1, ""
    parts = [part.strip() for part in text.split("|")]
    target = parts[0]
    if not target or target in {"/경고", "/경고 취소", "/경고 조회", "/경고 검색"}:
        raise ValueError("대상을 입력해 주세요.")
    if len(parts) == 2 and parts[1]:
        if parts[1].isascii() and parts[1].isdigit():
            amount, reason = int(parts[1]), ""
        else:
            amount, reason = 1, parts[1]
    elif len(parts) == 3 and parts[1].isascii() and parts[1].isdigit() and parts[2]:
        amount, reason = int(parts[1]), parts[2]
    else:
        raise ValueError("입력 형식을 확인해 주세요.")
    if not 1 <= amount <= 100 or len(reason) > 500:
        raise ValueError("경고 개수는 1~100개, 사유는 500자 이하여야 해요.")
    return target, amount, reason
