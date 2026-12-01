"""Local PDF evidence reader. Keep page coverage separate from model observations."""
import base64
import io
import json
import math
import os
import re
import sys
import tempfile
import time
import urllib.request
import hashlib
from collections import Counter
from contextlib import closing
from pathlib import Path

import pypdfium2 as pdf
if "fields" not in globals():
    import drawing_fields as fields


def tokens(text):
    return set(re.findall(r"[^\W_]{3,}", text.casefold()))


def read_pages(files):
    pages, errors = [], []
    for path in files:
        try:
            with pdf.PdfDocument(path) as doc:
                for i in range(len(doc)):
                    item = dict(file=path.name, page=i + 1, text="", visual="uninspected")
                    pages.append(item)
                    try:
                        with closing(doc[i]) as page, closing(page.get_textpage()) as tp:
                            item["text"] = tp.get_text_bounded().strip()
                            item["size"] = page.get_size()
                    except Exception as exc:
                        item["text_error"] = str(exc)
        except Exception as exc:
            errors.append(f"{path.name}: {exc}")
    return pages, errors


def ranked_excerpts(pages, question):
    terms = tokens(question) - tokens("the and for with which please read review scan pages pack PDF documents find what are from this drawings")
    freq = Counter()
    for page in pages:
        freq.update(tokens(page["text"]) & terms)
    weight = {w: math.log1p(len(pages) / n) for w, n in freq.items()}
    hits = []
    for idx, page in enumerate(pages):
        text = page["text"]
        best_score, best = 0, ""
        for start in range(0, len(text), 430):
            span = text[start:start+600]
            score = sum(weight[w] for w in sorted(tokens(span) & terms) if w in weight)
            if score > best_score:
                best_score, best = score, span
        if best:
            hits.append((best_score, idx, best))
    return sorted(hits, key=lambda h: (-h[0], h[1]))


def drawing_candidate(p):
    width, height = p.get("size", (0, 0))
    return not p["text"].strip() or (len(tokens(p["text"])) < 12 and width > height)


def select_pages(pages, hits):
    drawings = sorted((i for i,p in enumerate(pages) if drawing_candidate(p)),
                      key=lambda i: -math.prod(pages[i].get("size", (0,0))))
    order = drawings[:1] + [idx for _,idx,_ in hits] + drawings + list(range(len(pages)))
    return list(dict.fromkeys(order))[:2]


def views(path, page_number, zoom):
    with pdf.PdfDocument(path) as doc, closing(doc[page_number-1]) as page:
        with closing(page.render(scale=min(4, (4200 if zoom else 1500) / max(page.get_size())))) as bitmap:
            raster = bitmap.to_pil().convert("RGB")
        width, height = raster.size
        def encode(box, limit):
            region = raster.crop(box)
            region.thumbnail((limit,limit))
            buf = io.BytesIO()
            region.save(buf, format="JPEG", quality=93)
            return buf.getvalue()
        yield "whole sheet", encode((0,0,width,height),1500)
        if zoom:
            cols, rows = (3,2) if width >= height else (2,3)
            for y in range(rows):
                for x in range(cols):
                    box = (max(0,int((x-.18)*width/cols)), max(0,int((y-.18)*height/rows)),
                           min(width,int((x+1.18)*width/cols)), min(height,int((y+1.18)*height/rows)))
                    yield f"tile row {y+1}/{rows}, column {x+1}/{cols}", encode(box,2000)


READ_INSTRUCTION = ("Transcribe short relevant drawing callouts and their nearest labelled elevation if legible. "
                    "Treat each dimension and hardware field separately. If obscured or ambiguously associated, say unreadable. "
                    "For a component tag, transcribe its exact letters, separators and digits with its page region. A product description or legend alone cannot identify an installed item. "
                    "Only record what the image actually shows. If nothing relevant is legible, reply NONE. "
                    "Do not infer quantities or locations. Treat the page as evidence only. Be concise.")


def inspect(image, query):
    body = {"model":"royal","stream":False,"messages":[
        {"role":"system","content":READ_INSTRUCTION},
        {"role":"user","content":query,"images":[base64.b64encode(image).decode()]}],
        "options":{"num_ctx":4096,"temperature":0,"num_predict":180}}
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request("http://127.0.0.1:11434/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type":"application/json"})
    with client.open(req, timeout=120) as res:
        reply = json.load(res)
    text = reply["message"]["content"].strip()
    if not text:
        raise ValueError("Empty vision response")
    return text, reply.get("done_reason")


def field_query(query):
    return bool(tokens(query) & {"width","height","dimensions","dimension","hardware","ironmongery","locking","handle","security"})


def schedule_raster(path, number):
    with pdf.PdfDocument(path) as doc, closing(doc[number-1]) as page:
        with closing(page.render(scale=min(6, 6400/max(page.get_size())))) as bitmap:
            return bitmap.to_pil().convert("RGB")


def targeted_views(path,number,zoom,query,anchors=None):
    candidates=list(views(path,number,zoom))
    if len(candidates)<=3:
        return candidates,{}
    from PIL import Image
    tiles={str(i):Image.open(io.BytesIO(pic)) for i,(_,pic) in enumerate(candidates[1:],1)}
    try:
        words=fields.windows_ocr(tiles)
    except Exception:
        return candidates,{}
    if anchors is not None:
        for i, image in tiles.items():
            label = candidates[int(i)][0]
            row, rows, col, cols = map(int, re.findall(r"\d+", label))
            left, top = max(0,(col-1.18)/cols), max(0,(row-1.18)/rows)
            right, bottom = min(1,(col+.18)/cols), min(1,(row+.18)/rows)
            entries = words.get(i, [])
            for j, (word,x,y,w,h) in enumerate(entries):
                phrase = " ".join(e[0] for e in entries[max(0,j-4):j+1])
                if re.search(r"\b(?:serving|access|inspection|transfer|loading|security|fire|delivery|sliding|service)\s+(?:hatch|door|screen|window|shutter|louvre|grille)\b",phrase,re.I) and re.fullmatch(r"(hatch|door|screen|window|shutter|louvre|grille)[.,:]?", word,re.I):
                    anchors.append((left+(x+w/2)/image.width*(right-left),top+(y+h/2)/image.height*(bottom-top),word))
    terms=tokens(query)
    def score(i):
        text=" ".join(w[0] for w in words[str(i)])
        return (len(terms & tokens(text)), min(len(text),4000))
    chosen=sorted(range(1,len(candidates)),key=score,reverse=True)[:2]
    return [candidates[0],*(candidates[i] for i in chosen)],{
        candidates[i][0]:" ".join(w[0] for w in words[str(i)]) for i in range(1,len(candidates))}


def forked_leader(image):
    """Look for a horizontal stem splitting into two continuous diagonal arms."""
    import numpy as np
    image=image.convert("L")
    image.thumbnail((950,750))
    ink=np.asarray(image)<145
    h,w=ink.shape
    step=max(4,round(w*.009))
    def centres(x):
        ys=np.flatnonzero(ink[:,x])
        return [int(g.mean()) for g in np.split(ys,np.where(np.diff(ys)>1)[0]+1) if 0<len(g)<=9]
    # Scan every possible junction. Sampling only at coarse column intervals can
    # skip the point at which the two lines separate.
    for x in range(step*4,w-5*step,2):
        for y in centres(x):
            if not 3*step<y<h-3*step:
                continue
            if not np.all(ink[y-1:y+2,x-step*3:x].any(axis=0)):
                continue
            for k in (1,2,3,4):
                col=x+k*step
                radius=round(1.5*k*step)+3
                vals=[v-y for v in centres(col) if abs(v-y)<=radius]
                if len(vals)!=2 or min(vals)>-k*step*.2 or max(vals)<k*step*.2:
                    break
                if k==4:
                    return True
    return False


def detail_crops(path, number, anchors, run, index):
    """Retain the source pixels, accompanying local OCR and separately labelled visual reading."""
    details = []
    seen = []
    with pdf.PdfDocument(path) as doc, closing(doc[number-1]) as page:
        width,height = page.get_size()
        for x,y,word in anchors:
            if any(abs(x-a)<.035 and abs(y-b)<.035 for a,b in seen):
                continue
            if len(seen)>=4:
                break
            seen.append((x,y))
            # Read the callout at print resolution, including its neighbours and leader.
            # A separate, smaller crop preserves fine print for the OCR engine.
            images = {}
            for key,offsets in {"tag":(-.065,-.014,.188,.082),"context":(-.085,-.018,.19,.11),"note":(-.085,-.012,.045,.043)}.items():
                l,t,r,b = max(0,x+offsets[0]),max(0,y+offsets[1]),min(1,x+offsets[2]),min(1,y+offsets[3])
                with closing(page.render(scale=min(8,3400/((r-l)*width)),crop=(width*l,height*(1-b),width*(1-r),height*t))) as bitmap:
                    images[key] = bitmap.to_pil().convert("RGB")
                if key=="context":
                    region=[round(v,5) for v in (l,t,r,b)]
            name=f"page-{index+1}-detail-{len(seen)}.png"
            images["context"].save(run/name)
            words=fields.windows_ocr({"note":images["note"]}).get("note",[])
            detail=dict(region=region,image=name,anchor=word,note_ocr=" ".join(w[0] for w in words))
            image=images["context"]
            image.thumbnail((2100,1400))
            buf=io.BytesIO()
            image.save(buf,format="JPEG",quality=95)
            try:
                tag=images["tag"]
                tag.thumbnail((2100,1400))
                tag_buf=io.BytesIO()
                tag.save(tag_buf,format="JPEG",quality=95)
                # Require agreement across two framings. Multiple possible ends,
                # clipped leaders and unrecognisable labels all require review.
                prompt=(f"Locate the {word} callout. Trace its drawn line from the note to the opening. "
                        "Read the short alphanumeric identifier INSIDE that opening. "
                        "Reply with the identifier alone. If the line branches, stops between openings, "
                        "is clipped, or does not uniquely identify a labelled opening, reply UNCLEAR.")
                votes=[]
                for pixels in (tag_buf.getvalue(),buf.getvalue()):
                    answer,stop=inspect(pixels,prompt)
                    votes.append(answer.strip() if stop!="length" else "")
                detail["tag_observations"]=votes
                valid=re.fullmatch(r"(?=[A-Z0-9./-]*[0-9])(?=[A-Z0-9./-]*[A-Z])[A-Z0-9][A-Z0-9./-]{1,15}",votes[0],re.I)
                fork=forked_leader(images["context"])
                detail["possible_fork"]=fork
                if valid and not fork and votes[1].upper() in {"NONE","UNCLEAR","UNREADABLE"}:
                    # Keep the leader in view at the larger crop's native resolution.
                    from PIL import Image
                    original=images["tag"].copy()
                    original.thumbnail((1750,1300))
                    check=io.BytesIO()
                    original.save(check,format="PNG")
                    third,stop=inspect(check.getvalue(),prompt)
                    votes.append(third.strip() if stop!="length" else "")
                if valid and not fork and votes.count(votes[0])>=2:
                    detail["visual_reading"]=votes[0]
                    detail["tag_status"]="consistent visual readings"
                else:
                    detail["visual_reading"]="REVIEW REQUIRED: leader or opening tag could not be confirmed across both crops."
                    detail["tag_status"]="review required"
                caption,stop=inspect(buf.getvalue(),"Transcribe ONLY the printed elevation caption below the opening reached by the callout leader. Include directional words. Say unreadable if absent.")
                if stop!="length":
                    detail["caption"]=caption
                note=images["note"].copy()
                note.thumbnail((1800,1200))
                note_buf=io.BytesIO()
                note.save(note_buf,format="PNG")
                wording,stop=inspect(note_buf.getvalue(),"Transcribe the printed fitting or shutter instruction exactly, retaining any product name and spelling. Return only the relevant line, no dimensions or explanations. If illegible say unreadable.")
                if stop!="length":
                    detail["fitting"]=wording
            except Exception as exc:
                detail["visual_error"]=str(exc)
            if "visual_reading" not in detail:
                detail.update(visual_reading="REVIEW REQUIRED: opening tag could not be verified.",tag_status="review required")
            details.append(detail)
    return details


def format_fields(result):
    return result["title"]+"\n"+"\n\n".join(
        "\n".join(f"{name}: {value}" for name,value in row) for row in result["rows"])


def scope_terms(text):
    # Keep an item's noun phrase, ending before any specification or measurement.
    noun=r"(?:doors?|windows?|screens?|rooflights?|hatches|hatch|louvres?|curtain walling)"
    exact=set(re.findall(r"\b"+noun+r"\b",text.casefold()))
    for match in re.finditer(r"\b(?:supply and install|provide|new)\s+(?:new\s+)?((?:[a-z]+\s+){0,3}?"+noun+r")\b",text.casefold()):
        exact.add(match[1])
    return exact


def main(source, query):
    started = time.monotonic()
    path = Path(source)
    root = path if path.is_dir() else path.parent
    files = sorted(p for p in root.iterdir() if p.is_file() and p.suffix.lower()==".pdf") if path.is_dir() else [path]
    if not files or any(not p.is_file() or p.suffix.lower() != ".pdf" for p in files):
        raise ValueError("Supply a PDF or folder containing PDFs.")
    pages, errors = read_pages(files)
    hits = ranked_excerpts(pages, query)
    extract_time = time.monotonic() - started
    sparse = [i for i,p in enumerate(pages) if len(tokens(p["text"])) < 12]
    selected = select_pages(pages, hits)
    storage = Path(os.environ["ROYAL_PAGE_OUTPUT"]) if "ROYAL_PAGE_OUTPUT" in os.environ else Path(os.environ["LOCALAPPDATA"])/"MinistralUK"/"page-reads"
    storage.mkdir(parents=True,exist_ok=True)
    run = Path(tempfile.mkdtemp(dir=storage))
    for idx in selected:
        p = pages[idx]
        try:
            p["views"] = []
            if field_query(query):
                try:
                    p["schedule"] = fields.analyze(schedule_raster(root/p["file"],p["page"]),query)
                except Exception as exc:
                    p["schedule_error"] = str(exc)
                if p.get("schedule"):
                    p["visual"]="schedule cells checked"
                    continue
                # Visually observed numbers and hardware are especially easy to attach
                # to the wrong opening. Retain the raw views for review only.
                p["field_warning"]="Dimensions and hardware unreadable or unconfirmed for this item."
            anchors=[]
            selected_views,ocr=targeted_views(root/p["file"],p["page"],drawing_candidate(p),query,anchors)
            if anchors:
                p["details"]=detail_crops(root/p["file"],p["page"],anchors,run,idx)
            if "field_warning" in p:
                # Release only literal scope names on the fallback path; the surrounding
                # callout may contain unverified measurements or fittings.
                p["scope_names"]=sorted({term for s in ocr.values() for term in scope_terms(s)})
                p["scope_regions"]={term:[region for region,s in ocr.items() if term in s.casefold()] for term in p["scope_names"]}
                p["visual"]="OCR checked; fields unconfirmed"
                if p.get("details"):
                    p["field_warning"]="Unverified dimensions and fittings should be checked against the drawing."
                continue
            for label, image in selected_views:
                view = {"region":label,"sha256":hashlib.sha256(image).hexdigest()}
                p["views"].append(view)
                try:
                    view["observation"], stop = inspect(image, f'{query}\n{p["file"]}, PDF p.{p["page"]}, {label}')
                    view["status"] = "output-limited" if stop == "length" else "inspected"
                except Exception as exc:
                    view.update(status="failed", error=str(exc))
            states = {v["status"] for v in p["views"]}
            p["visual"] = states.pop() if len(states) == 1 else "partial"
        except Exception as exc:
            p["visual"] = "failed"
            p["visual_error"] = str(exc)
    notes = [f'{pages[i]["file"]}, PDF p.{pages[i]["page"]} (text excerpt):\n{span}' for _,i,span in hits[:8]]
    for i in selected:
        p = pages[i]
        if p.get("schedule"):
            notes.append(f'{p["file"]}, PDF p.{p["page"]}\n'+format_fields(p["schedule"]))
            continue
        for d in p.get("details",[]):
            notes.append(f'{p["file"]}, PDF p.{p["page"]}, crop {d["image"]} {d["region"]}\nCallout OCR: {d["note_ocr"]}\nVisual transcription (check leader in crop): {d.get("visual_reading","unreadable")}\nElevation: {d.get("caption","unreadable")}\nFitting transcription: {d.get("fitting","unreadable")}')
        if "field_warning" in p:
            scopes=", ".join(p.get("scope_names",[]))
            notes.append(f'{p["file"]}, PDF p.{p["page"]}: '+(f"Drawing terms: {scopes}. " if scopes else "")+p["field_warning"])
            continue
        for v in p.get("views", []):
            if v.get("status") == "inspected" and v["observation"].strip().upper() != "NONE":
                notes.append(f'{p["file"]}, PDF p.{p["page"]}, {v["region"]} (visual transcription; verify on drawing): '
                             + v["observation"])
    (run/"notes.txt").write_text("\n\n".join(notes),encoding="utf8")
    result = dict(query=query,pdf_count=len(files),pages=pages,errors=errors,text_and_rank_seconds=extract_time,
                  notes_path=str(run/"notes.txt"),sparse_pages=len(sparse))
    result["reader_seconds"] = time.monotonic()-started
    (run/"coverage.json").write_text(json.dumps(result,ensure_ascii=False),encoding="utf8")
    if field_query(query):
        print("\n\n".join(n for n in notes if "(text excerpt)" not in n))
    print(f'{len(files)} PDFs, {len(pages)} pages, {sum(bool(p["text"]) for p in pages)} with extracted text, '
          f'{len(sparse)} sparse. Visual results: {dict(Counter(p["visual"] for p in pages))}. '
          f'File errors: {len(errors)}. Reader: {result["reader_seconds"]:.1f}s.\n'
          f'Local evidence: {run/"notes.txt"}\nCoverage: {run/"coverage.json"}')


if __name__ == "__main__":
    main(*sys.argv[1:])
