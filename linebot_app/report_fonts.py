"""Resolve report fonts independently of the working directory."""
import os
from pathlib import Path
from functools import lru_cache
from PIL import ImageFont

ROOT = Path(__file__).resolve().parent.parent

@lru_cache(maxsize=64)
def font(size, bold=False):
    weight = 'Bold' if bold else 'Regular'
    candidates = [os.getenv('REPORT_FONT_BOLD_PATH' if bold else 'REPORT_FONT_PATH'),
                  ROOT / 'fonts' / f'Pretendard-{weight}.otf',
                  os.getenv('REPORT_FONT_PATH'),
                  '/usr/share/fonts/opentype/noto/NotoSansCJK-'+weight+'.ttc',
                  '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc']
    for path in candidates:
        if path:
            try:
                return ImageFont.truetype(str(path), size, index=1 if str(path).endswith('.ttc') else 0)
            except OSError:
                continue
    raise OSError('Korean report font unavailable; run python install_report_fonts.py during build')
