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

# Optional color emoji: a failed upstream download must not block deployment.
name = 'NotoColorEmoji.ttf'
target = root / name
temp = target.with_suffix('.tmp')
urls = (
    'https://raw.githubusercontent.com/googlefonts/noto-emoji/v2.047/fonts/NotoColorEmoji.ttf',
    'https://raw.githubusercontent.com/googlefonts/noto-emoji/main/fonts/NotoColorEmoji.ttf',
    'https://github.com/googlefonts/noto-emoji/raw/refs/heads/main/fonts/NotoColorEmoji.ttf',
)
try:
    ImageFont.truetype(str(target), 109)
    print('Emoji font ready')
except OSError:
    for url in urls:
        try:
            with urlopen(url, timeout=30) as response:
                temp.write_bytes(response.read())
            ImageFont.truetype(str(temp), 109)
            temp.replace(target)
            print('Emoji font ready')
            break
        except (OSError, ValueError) as exc:
            print(f'Emoji font download failed: {url}: {exc}')
        finally:
            temp.unlink(missing_ok=True)
    else:
        print('WARNING: optional emoji font unavailable; reports use [이모지] fallback.')

# Optional scalable Unicode fallback fonts; never block deployment.
for name, urls in {
    'STIXTwoMath-Regular.ttf': ('https://raw.githubusercontent.com/google/fonts/main/ofl/stixtwomath/STIXTwoMath-Regular.ttf',),
    'NotoSansSymbols2-Regular.ttf': ('https://raw.githubusercontent.com/google/fonts/main/ofl/notosanssymbols2/NotoSansSymbols2-Regular.ttf',),
    'NotoSansCJKkr-Regular.otf': ('https://raw.githubusercontent.com/notofonts/noto-cjk/main/Sans/OTF/Korean/NotoSansCJKkr-Regular.otf',),
}.items():
    target = root / name
    temp = target.with_suffix('.tmp')
    try:
        ImageFont.truetype(str(target), 24)
        continue
    except OSError:
        pass
    for url in urls:
        try:
            with urlopen(url, timeout=30) as response:
                temp.write_bytes(response.read())
            ImageFont.truetype(str(temp), 24)
            temp.replace(target)
            print('Installed', name)
            break
        except (OSError, ValueError) as exc:
            print(f'Optional font unavailable: {name}: {exc}')
        finally:
            temp.unlink(missing_ok=True)
