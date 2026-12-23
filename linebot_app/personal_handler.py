"""Personal command dispatch, independent of webhook routing."""
async def personal_response(command, user_id, threshold, display_name):
    from .personal import snapshot, lines
    from .image_reports import message, payload
    data = await snapshot(user_id, threshold, display_name) if user_id else None
    if data is None:
        return '본방 또는 사용자 정보가 확인되지 않았어요.', None
    if command in {'/레벨', '/레벨순위'}:
        return '\n'.join(lines(command, data)), None
    return None, await message(payload('personal', command, data))
