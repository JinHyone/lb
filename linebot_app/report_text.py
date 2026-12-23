"""Mixed Korean and color emoji text, preserving grapheme clusters."""
import os
import unicodedata
from fontTools.ttLib import TTFont
from functools import lru_cache
import regex
from PIL import Image, ImageDraw, ImageFont
from .report_fonts import ROOT, font

EMOJI = regex.compile(r'\p{Extended_Pictographic}|\p{Regional_Indicator}|\u20e3')

@lru_cache(maxsize=1)
def emoji_font():
    for path in (os.getenv('REPORT_EMOJI_FONT_PATH'), ROOT/'fonts'/'NotoColorEmoji.ttf', '/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf'):
        if path:
            try: return ImageFont.truetype(str(path),109)
            except OSError: pass
    return None

@lru_cache(maxsize=512)
def emoji_tile(cluster,size):
    f=emoji_font()
    if f is None: return None
    try:
        l,t,r,b=f.getbbox(cluster)
        tile=Image.new('RGBA',(max(1,r-l),max(1,b-t)))
        ImageDraw.Draw(tile).text((-l,-t),cluster,font=f,embedded_color=True)
        bounds=tile.getbbox()
        if not bounds: return None
        tile=tile.crop(bounds)
        tile.thumbnail((size,size),Image.Resampling.LANCZOS)
        return tile
    except (OSError,ValueError): return None

@lru_cache(maxsize=64)
def coverage(path, index):
    try:
        with TTFont(path, fontNumber=index, lazy=True) as tt:
            return frozenset(tt.getBestCmap() or {})
    except (OSError, ValueError, KeyError):
        return frozenset()

@lru_cache(maxsize=64)
def fallback_fonts(size):
    paths = [ROOT/'fonts'/'STIXTwoMath-Regular.ttf',
             ROOT/'fonts'/'NotoSansSymbols2-Regular.ttf',
             ROOT/'fonts'/'NotoSansCJKkr-Regular.otf',
             '/usr/share/fonts/truetype/noto/NotoSansMath-Regular.ttf',
             '/usr/share/fonts/truetype/noto/NotoSansSymbols2-Regular.ttf',
             '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc']
    result = []
    for path in paths:
        try:
            result.append(ImageFont.truetype(str(path), size, index=1 if str(path).endswith('.ttc') else 0))
        except OSError:
            pass
    return tuple(result)

def supports(f, cluster):
    cmap = coverage(str(f.path), f.index)
    return all(ord(c) in cmap or c in '\u200d\ufe0e\ufe0f' for c in cluster)

@lru_cache(maxsize=4096)
def choose_text(cluster, size):
    primary = font(size, bold=size>=30)
    fonts = (primary,) + fallback_fonts(size)
    for candidate in (cluster, unicodedata.normalize('NFKC', cluster)):
        for f in fonts:
            if supports(f, candidate):
                return candidate, f
    return '[?]', primary

def draw_text(im,x,y,value,size,color,anchor='la',limit=None):
    d=ImageDraw.Draw(im); f=font(size,bold=size>=30)
    parts=[]
    for c in regex.findall(r'\X',str(value).replace('\n',' ')):
        tile=emoji_tile(c,size) if EMOJI.search(c) else None
        if tile is not None:
            parts.append((tile,None,size))
        else:
            text, face=choose_text(c,size)
            if text=='[?]' and EMOJI.search(c): text='[이모지]'
            parts.append((text,face,d.textlength(text,font=face)))
    width=sum(w for _,_,w in parts)
    if limit is not None and width>limit:
        ell=d.textlength('…',font=f)
        while parts and width+ell>limit:
            width-=parts.pop()[2]
        if ell<=limit:
            parts.append(('…',f,ell)); width+=ell
    if anchor[0]=='r': x-=width
    elif anchor[0]=='m': x-=width/2
    bbox=f.getbbox('한',anchor='l'+anchor[1]); center=y+(bbox[1]+bbox[3])/2
    baseline=y+(f.getmetrics()[0] if anchor[1]=='a' else 0)
    for item,face,w in parts:
        if isinstance(item,Image.Image): im.paste(item,(round(x+(w-item.width)/2),round(center-item.height/2)),item)
        else: d.text((x,baseline),item,font=face,fill=color,anchor='ls')
        x+=w
