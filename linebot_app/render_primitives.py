"""Shared drawing primitives for light report layouts."""
from PIL import ImageDraw
from .report_text import draw_text

def divider(image, y, color, left=40, right=960):
    ImageDraw.Draw(image).line((left,y,right,y),fill=color,width=2)

def progress_bar(image,x,y,width,fraction,track,accent,height=20):
    d=ImageDraw.Draw(image)
    d.rounded_rectangle((x,y,x+width,y+height),height//2,fill=track)
    if fraction>0:
        d.rounded_rectangle((x,y,x+max(1,int(width*min(1,fraction))),y+height),height//2,fill=accent)
