"""Mixed Korean and color emoji text, preserving grapheme clusters."""
import os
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

def draw_text(im,x,y,value,size,color,anchor='la',limit=None):
    d=ImageDraw.Draw(im); f=font(size,bold=size>=30)
    clusters=regex.findall(r'\X',str(value).replace('\n',' '))
    parts=[]
    for c in clusters:
        if EMOJI.search(c):
            tile=emoji_tile(c,size)
            parts.append((tile if tile is not None else '[이모지]', size if tile is not None else d.textlength('[이모지]',font=f)))
        else: parts.append((c,d.textlength(c,font=f)))
    width=sum(w for _,w in parts)
    if limit is not None and width>limit:
        ell=d.textlength('…',font=f)
        while parts and width+ell>limit:
            width-=parts.pop()[1]
        parts.append(('…',ell)); width+=ell
    if anchor[0]=='r': x-=width
    elif anchor[0]=='m': x-=width/2
    # Match the original Pillow vertical anchor for text; align emoji to ink center.
    bbox=f.getbbox('한',anchor='l'+anchor[1]); center=y+(bbox[1]+bbox[3])/2
    for item,w in parts:
        if isinstance(item,Image.Image): im.paste(item,(round(x+(w-item.width)/2),round(center-item.height/2)),item)
        else: d.text((x,y),item,font=f,fill=color,anchor='l'+anchor[1])
        x+=w
