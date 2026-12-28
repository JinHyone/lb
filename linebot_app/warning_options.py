"""Parse warning targets, optional counts and reasons."""
import re


def parse_warning_options(text):
    if "|" in text:
        raise ValueError("사용법 /경고 닉네임 2 사유")
    match = re.fullmatch(r"(/경고(?:\s+취소)?)\s+(.+)", text, re.DOTALL)
    if not match:
        return text, 1, ""
    prefix, rest = match.groups()
    if prefix == "/경고" and rest.split(maxsplit=1)[0] in {"조회", "검색"}:
        return text, 1, ""

    # The first token is always the target, including a numeric search result.
    tokens = rest.split()
    split_at = next((i for i in range(1, len(tokens))
                     if re.fullmatch(r"[+-]?[0-9]+", tokens[i]) or tokens[i] == "사유"), None)
    if split_at is None:
        return text, 1, ""
    target = " ".join(tokens[:split_at])
    options = tokens[split_at:]
    amount = 1
    if options[0] != "사유":
        if not options[0].isdigit() or len(options[0]) > 3:
            raise ValueError("경고 개수는 1~100개예요.")
        amount = int(options.pop(0))
    if options and options[0] == "사유":
        options.pop(0)
        if not options:
            raise ValueError("사유를 입력해 주세요.")
    reason = " ".join(options)
    if not 1 <= amount <= 100 or len(reason) > 500:
        raise ValueError("경고 개수는 1~100개, 사유는 500자 이하여야 해요.")
    return f"{prefix} {target}", amount, reason
