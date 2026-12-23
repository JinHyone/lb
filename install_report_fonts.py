"""Install pinned upstream fonts at build time, not during a LINE request."""
from pathlib import Path
from urllib.request import urlopen
from PIL import ImageFont

root = Path(__file__).resolve().parent / 'fonts'
root.mkdir(exist_ok=True)
for weight in ('Regular', 'Bold'):
    name = f'Pretendard-{weight}.otf'
    target = root / name
    url = 'https://raw.githubusercontent.com/orioncactus/pretendard/v1.3.9/packages/pretendard/dist/public/static/' + name
    try:
        ImageFont.truetype(str(target), 24)
        continue
    except OSError:
        pass
    temp = target.with_suffix('.tmp')
    with urlopen(url, timeout=60) as response:
        temp.write_bytes(response.read())
    ImageFont.truetype(str(temp), 24)
    temp.replace(target)
    print('Installed', name)

# Color emoji uses a bitmap strike (usually 109 px), scaled by the renderer.
name = 'NotoColorEmoji.ttf'
target = root / name
try:
    ImageFont.truetype(str(target), 109)
except OSError:
    temp = target.with_suffix('.tmp')
    with urlopen('https://raw.githubusercontent.com/googlefonts/noto-emoji/main/fonts/NotoColorEmoji.ttf', timeout=90) as response:
        temp.write_bytes(response.read())
    ImageFont.truetype(str(temp), 109)
    temp.replace(target)
print('Emoji font ready')
