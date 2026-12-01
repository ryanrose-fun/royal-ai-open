"""Locate ruled schedules and verify cell transcriptions at two raster resolutions."""
import io
import json
import os
import re
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps


def runs(mask):
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    return zip(edges[::2], edges[1::2])


def table_boxes(image):
    gray=np.asarray(image.convert("L"))
    ink = gray < 185
    height, width = ink.shape
    groups = defaultdict(list)
    for y in range(height):
        for a,b in runs(ink[y]):
            if b-a > max(180,width*.11):
                groups[(round(a/12),round(b/12))].append((y,int(a),int(b)))
    boxes=[]
    for lines in groups.values():
        bands=[]
        for y,a,b in lines:
            if not bands or y-bands[-1][0]>1:
                bands.append((y,a,b))
            else:
                bands[-1]=(y,a,b)
        for i in range(len(bands)-2):
            y,a,b=bands[i]
            # A title cell spans the table. Beneath it, a header has vertical dividers.
            y1=bands[i+1][0]
            if not 12 < y1-y < height*.08:
                continue
            if np.count_nonzero(ink[y+3:y1-2,a+5:b-5].mean(axis=0)>.85)>4:
                continue
            # Search a bounded depth; the next table may have the same margins.
            end=min(height,y+max(100,5*(y1-y)))
            if any(x< a+10 and r>b-10 and top<=y<bottom for x,top,r,bottom in boxes):
                continue
            boxes.append((max(0,a-4),max(0,y-3),min(width,b+4),end))
    # Pale shaded title bands can survive rasterisation even when their fine
    # outlines break up. Merge horizontally across the short gaps in the title.
    shade=(gray>=193)&(gray<=244)
    shaded=defaultdict(list)
    for y in range(0,height,4):
        ranges=[(int(a),int(b)) for a,b in runs(shade[y]) if b-a>width*.055]
        if not ranges:
            continue
        merged=[ranges[0]]
        for a,b in ranges[1:]:
            l,r=merged[-1]
            if a-r < width*.05:
                merged[-1]=(l,b)
            else:
                merged.append((a,b))
        for a,b in merged:
            if b-a>width*.12:
                shaded[(round(a/10),round(b/10))].append((y,a,b))
    for band in shaded.values():
        groups=[]
        for y,a,b in band:
            if not groups or y-groups[-1][-1][0]>12:
                groups.append([])
            groups[-1].append((y,a,b))
        for g in groups:
            top,a,b=g[0]
            thick=g[-1][0]-top
            if 16<=thick<=height*.04:
                boxes.append((max(0,a-5),max(0,top-7),min(width,b+5),
                              min(height,top+max(int(height*.09),6*thick))))
    return list(dict.fromkeys(boxes))


def windows_ocr(images):
    script=os.environ.get("ROYAL_DRAWING_OCR")
    if script is None:
        script=Path(__file__).with_name("drawing_ocr.ps1").read_text(encoding="utf8")
    with tempfile.TemporaryDirectory() as temp:
        folder=Path(temp)
        for name,image in images.items():
            image.save(folder/(name+".png"))
        helper=folder/"read.ps1"
        helper.write_text(script,encoding="utf-8-sig")
        result=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-File",str(helper),temp],
                              capture_output=True,check=True,timeout=60)
        return json.loads(result.stdout.decode("utf-8-sig"))


def rect_text(words,left,top,right,bottom):
    inside=[w for w in words if left <= w[1]+w[3]/2 < right and top <= w[2]+w[4]/2 < bottom]
    return " ".join(str(w[0]) for w in inside)


def cell_rows(image,words):
    ink=np.asarray(image.convert("L")) < 190
    h,w=ink.shape
    boundary=np.array([any(b-a>max(55,w*.06) for a,b in runs(line)) for line in ink])
    ys=[(s+e)//2 for s,e in runs(boundary)]
    rows=[]
    for top,bottom in zip(ys,ys[1:]):
        if bottom-top < 8:
            continue
        xs=[int((s+e)//2) for s,e in runs(ink[top+2:bottom-2].mean(axis=0)>.87)]
        if len(xs)<2:
            continue
        row=[(l,r,rect_text(words,l,top,r,bottom)) for l,r in zip(xs,xs[1:]) if r-l>8]
        rows.append((top,bottom,row))
    return rows


def normal(s):
    return " ".join(re.findall(r"\w+",s.casefold()))


def locate(image,question):
    boxes=table_boxes(image)
    clips={str(i):image.crop(box) for i,box in enumerate(boxes) if box[2]-box[0]<=4000}
    if not clips:
        return None
    first=windows_ocr(clips)
    terms=set(normal(question).split())
    candidates=[]
    for name,clip in clips.items():
        words=first[name]
        rows=cell_rows(clip,words)
        if len(rows)<2 or len(rows[0][2])!=1:
            continue
        title=rows[0][2][0][2]
        if "schedule" not in normal(title).split():
            continue
        score=len(terms.intersection(normal(title).split()))
        if score>=2:
            candidates.append((score,name,title,rows))
    if not candidates:
        return None
    score,name,title,rows=max(candidates,key=lambda c:(c[0],len(c[3])))
    requested=terms & {"internal","external","interior","exterior","window"}
    if requested and not requested.intersection(normal(title).split()):
        return None
    return boxes[int(name)],title,rows,first[name]


def analyze(image,question):
    found=locate(image,question)
    if not found:
        return None
    box,title,rows,words=found
    clip=image.crop(box)
    # Use the deepest divided heading before the first marked item. The row may
    # be separated from the headings by a narrow white gap or have blank cells.
    for top,bottom,cols in rows[1:]:
        if len(cols)<4:
            continue
        def headers(l,r,heading):
            parents=[t for a,b,cells in rows if rows[0][1]<=a and b<=top+1
                     for pl,pr,t in cells if pl<=((l+r)/2)<pr and t and t!=heading]
            return " ".join([*parents,heading]).strip()
        labels=[headers(l,r,t) for l,r,t in cols]
        if not any(normal(t) in ("mark","type mark") for t in labels):
            continue
        if any(a==bottom and len(nextcols)>len(cols) for a,_,nextcols in rows):
            continue
        end=min((x[2] for x in words if x[2]>=bottom and normal(x[0])=="total"),default=clip.height)
        body=[(a,b) for a,b,cs in rows if bottom<=a<b<=end+2 and len(cs)>=3]
        if not body:
            continue
        images={}
        def add(key,l,t,r,b):
            chip=clip.crop((l+2,t+2,r-1,b-1)).convert("L")
            chip=ImageOps.autocontrast(chip)
            chip=ImageOps.expand(chip,border=12,fill=255)
            for suffix,scale in (("a",1.5),("b",2.0)):
                images[key+suffix]=chip.resize((round(chip.width*scale),round(chip.height*scale)),Image.Resampling.LANCZOS)
        for i,(l,r,_) in enumerate(cols):
            add(f"h{i}",l,top,r,bottom)
            for row,(y0,y1) in enumerate(body):
                add(f"v{row}_{i}",l,y0,r,y1)
        readings=windows_ocr(images)
        def agreed(key):
            a,b=(" ".join(w[0] for w in readings[key+s]) for s in ("a","b"))
            return a if a and a.casefold()==b.casefold() else "Unreadable / unconfirmed"
        output=[]
        for row,_ in enumerate(body):
            values=[]
            for i,(l,r,old) in enumerate(cols):
                heading=agreed(f"h{i}")
                if heading=="Unreadable / unconfirmed":
                    heading=old
                if heading:
                    value=agreed(f"v{row}_{i}")
                    if normal(heading) in ("mark","type mark") and re.fullmatch(r"[A-Z]+[OI]{2,}",value):
                        value="Unreadable / unconfirmed"
                    values.append((headers(l,r,heading),value))
                else:
                    values.append((f"Column {i+1} (unconfirmed heading)","Unreadable / unconfirmed"))
            if any(v!="Unreadable / unconfirmed" for _,v in values):
                output.append(values)
        if output:
            return dict(title=title,rows=output,region=box)
    return None
