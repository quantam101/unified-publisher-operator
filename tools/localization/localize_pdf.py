#!/usr/bin/env python3
"""Extract stable text segments, validate translated editions, preserve PDF artwork.

The renderer uses real font files and removes only source text. It never silently
claims an incomplete or unreviewed translation is production-ready.
"""
from __future__ import annotations
import argparse, collections, hashlib, json, re, unicodedata
from pathlib import Path
import fitz

def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def extract(path):
    out=[]
    with fitz.open(path) as doc:
        for pi,page in enumerate(doc):
            for block in page.get_text("dict")["blocks"]:
                if block["type"]!=0: continue
                for line in block["lines"]:
                    for span in line["spans"]:
                        if not span["text"].strip(): continue
                        out.append({"id":f"p{pi+1:04d}-s{len(out)+1:05d}","page":pi+1,
                            **{k:span[k] for k in ("text","bbox","origin","font","size","color")}})
        if not out: raise ValueError("source contains no selectable text; OCR and editorial review are required")
        return {"schema":1,"source_sha256":sha(path),"source_name":Path(path).name,"page_count":len(doc),"segments":out}

def normalized_digits(t):
    return [str(unicodedata.digit(x)) if x.isdecimal() else x for x in re.findall(r"\d",t)]

def validate(source, edition):
    errors=[]
    if edition.get("source_sha256")!=source["source_sha256"]: errors.append("source hash mismatch")
    if not isinstance(edition.get("locale"),str) or not re.fullmatch(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*",edition["locale"]):errors.append("invalid locale")
    rows=edition.get("translations")
    if not isinstance(rows,list):return errors+["translations must be an array"]
    indexed=collections.Counter(x.get("id") for x in rows if isinstance(x,dict))
    ids={x["id"] for x in source["segments"]}
    if set(indexed)!=ids or any(n!=1 for n in indexed.values()):errors.append("missing, extra, or duplicate segment IDs")
    if [x.get("id") for x in rows if isinstance(x,dict)]!=[x["id"] for x in source["segments"]]:errors.append("segment order changed")
    original={x["id"]:x["text"] for x in source["segments"]}
    for row in rows:
        if not isinstance(row,dict): errors.append("invalid translation row");continue
        ident=row.get("id"); t=row.get("text")
        if not isinstance(t,str) or not t.strip():errors.append(f"{ident}: empty translation");continue
        if any(ord(ch)<32 and ch not in "\n\t" for ch in t):errors.append(f"{ident}: forbidden control character")
        if ident in original:
            # Digits are an inexpensive invariant; intentionally spelled-out numbers
            # require explicit human semantic review (not automatic substitution).
            if normalized_digits(original[ident])!=normalized_digits(t):errors.append(f"{ident}: numeric references changed")
        if re.search(r"\b(?:TODO|TRANSLATE ME|TBD|PLACEHOLDER)\b",t,re.I):errors.append(f"{ident}: placeholder")
    return errors

def format_request(source,locale,audience,region):
    return {"schema":1,"source_sha256":source["source_sha256"],"source_name":source["source_name"],"locale":locale,"audience":audience,"region":region,
        "instructions":["Translate every segment fully, retaining facts, safety warnings, page references, proper names, activity objectives and reading level.",
          "Use locally natural language, not word-for-word calques. Consider dialect, cultural relevance, units and literacy. Do not invent or change facts. Preserve numeric references.",
          "Return exactly one translation object per ID. Preserve the order. Use a newline only for intentional layout fitting. Flag any material adaptation for owner review.",
          "A native or qualified reviewer must confirm meaning, fluency, register, context and all instructions before public distribution."],
        "segments":[{"id":s["id"],"page":s["page"],"text":s["text"]} for s in source["segments"]]}

def render(path,edition,dest,regular,bold,*,min_ratio=.80):
    source=extract(path); errors=validate(source,edition)
    if errors:raise ValueError("; ".join(errors))
    rows={x["id"]:x for x in edition["translations"]}; bypage=collections.defaultdict(list)
    fonts={False:fitz.Font(fontfile=str(regular)),True:fitz.Font(fontfile=str(bold))}
    for s in source["segments"]:bypage[s["page"]].append(s)
    audit=[]
    with fitz.open(path) as doc:
        for pi,page in enumerate(doc):
            segments=bypage[pi+1]
            for s in segments:
                # Transparent redactions: remove text only, not maze paths or images.
                page.add_redact_annot(fitz.Rect(s["bbox"]),fill=False,cross_out=False)
            page.apply_redactions(images=0,graphics=0,text=0)
            for s in segments:
                r=rows[s["id"]];t=r["text"]; x0,y0,x1,y1=s["bbox"]; cx=r.get("center_x",(x0+x1)/2); width=page.rect.width
                original=s["size"]; baseline=s["origin"][1]
                # Optional editor-controlled geometry, restricted to the original page.
                limit=float(r.get("max_width",min(x1-x0+48,2*min(cx-28,width-cx-28))))
                if limit<=0 or limit>width or not 0<cx<width:raise ValueError(f"{s['id']}: invalid text frame")
                font=fonts["bold" in s["font"].lower()]; lines=t.split("\n")
                # Direct text insertion is intentionally fail-closed for shaping-dependent
                # scripts; the localized edition must use a tested complex-script renderer.
                if any(unicodedata.bidirectional(c) in ("R","AL") or "\u0900"<=c<="\u0dff" or "\u0e00"<=c<="\u0fff" for c in t):
                    raise ValueError(f"{s['id']}: complex script requires a shaped-text renderer")
                for c in t:
                    if not c.isspace() and not font.has_glyph(ord(c)):raise ValueError(f"{s['id']}: missing glyph U+{ord(c):04X}")
                longest=max(font.text_length(l,fontsize=original) for l in lines)
                size=min(original,original*limit/longest) if longest else original
                if size<original*min_ratio:raise ValueError(f"{s['id']}: translation needs layout revision: {size:.2f}/{original:.2f}")
                isbold="bold" in s["font"].lower(); name="LocBold" if isbold else "LocRegular";file=bold if isbold else regular
                page.insert_font(fontname=name,fontfile=str(file))
                rgb=tuple(((s["color"]>>shift)&255)/255 for shift in (16,8,0))
                for li,line in enumerate(lines):
                    length=font.text_length(line,fontsize=size)
                    y=baseline+li*size*1.14+float(r.get("baseline_shift",0))
                    x=cx-length/2
                    if x<1 or x+length>width-1 or y-size<0 or y+size*.4>page.rect.height:raise ValueError(f"{s['id']}: outside page")
                    page.insert_text((x,y),line,fontname=name,fontsize=size,color=rgb,overlay=True)
                audit.append({"id":s["id"],"page":pi+1,"original":s["text"],"translated":t,"original_size":original,"rendered_size":round(size,3),"lines":len(lines)})
        meta=doc.metadata;meta["title"]=edition.get("title",meta.get("title",""));meta["subject"]="Localized edition • "+edition["locale"];doc.set_metadata(meta)
        doc.xref_set_key(doc.pdf_catalog(),"Lang",fitz.get_pdf_str(edition["locale"]))
        doc.save(dest,garbage=4,deflate=True)
    # Reopen and verify every segment survived extraction. Page text may arrange
    # spans differently, so use per-page ordered token coverage, not raw PDF bytes.
    with fitz.open(dest) as result:
        if len(result)!=source["page_count"]:raise ValueError("page count changed")
        for row in audit:
            actual=" ".join(result[row["page"]-1].get_text().split())
            expect=" ".join(row["translated"].split())
            if expect not in actual:raise ValueError(f"{row['id']}: rendered text not recoverable")
    return {"source_sha256":source["source_sha256"],"output_sha256":sha(dest),"locale":edition["locale"],"page_count":source["page_count"],"segments_total":len(audit),"segments_rendered":len(audit),"rows":audit,
        "release_status":"EDITORIAL_REVIEW_REQUIRED","note":"Automated completeness and rendering checks are not native linguistic review."}

def write(path,obj):Path(path).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest="cmd",required=True)
    x=sub.add_parser("request");x.add_argument("source");x.add_argument("output");x.add_argument("--locale",required=True);x.add_argument("--audience",required=True);x.add_argument("--region",required=True)
    x=sub.add_parser("render");x.add_argument("source");x.add_argument("edition");x.add_argument("output");x.add_argument("--regular",required=True);x.add_argument("--bold",required=True);x.add_argument("--audit",required=True)
    a=p.parse_args()
    if a.cmd=="request":write(a.output,format_request(extract(a.source),a.locale,a.audience,a.region))
    else:write(a.audit,render(a.source,json.loads(Path(a.edition).read_text(encoding="utf-8")),a.output,a.regular,a.bold))
if __name__=="__main__":main()
