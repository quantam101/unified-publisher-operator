#!/usr/bin/env python3
"""Extract stable text segments, validate translated editions, preserve PDF artwork.

The renderer uses real font files and removes only source text. It never silently
claims an incomplete or unreviewed translation is production-ready.
"""
from __future__ import annotations
import argparse, collections, hashlib, json, math, os, re, tempfile, unicodedata
from pathlib import Path
from contextlib import ExitStack, contextmanager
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

def numeric_tokens(t):
    # Normalize Unicode decimal digits and minus signs, never flatten separators.
    # A single separator followed by three digits may mean grouping OR decimal;
    # multiple separators and space grouping also require human review.
    signs = str.maketrans("−－﹣＋﹢／⁄∕：％٪؉؊", "---++///:%%‰‱")
    normalized=[]
    for i,c in enumerate(t):
        if c.isdecimal():
            normalized.append(str(unicodedata.decimal(c)))
        elif unicodedata.name(c,"").startswith("VULGAR FRACTION"):
            if ((i and t[i-1].isdecimal()) or (i+1<len(t) and t[i+1].isdecimal())):
                raise ValueError("ambiguous mixed fraction requires editorial review")
            normalized.append(unicodedata.normalize("NFKC",c))
        elif c.isnumeric() and not c.isalpha():
            raise ValueError("unsupported numeric notation requires editorial review")
        else:
            normalized.append(c)
    t = "".join(normalized).translate(signs)
    tokens = []
    for match in re.finditer(r"[+\-]?\s*(?:[0-9]+(?:[.,\u066b\u066c\u00a0\u202f '][0-9]+)*|[.,\u066b][0-9]+)|[/:%‰‱]", t):
        token = match.group().strip()
        if token in ("/",":","%","‰","‱"):
            left=t[:match.start()].rstrip()
            right=t[match.end():].lstrip()
            before=bool(left and left[-1].isdigit())
            after=bool(re.match(r"[+\-]?\s*[0-9]",right))
            if (before and after if token in ("/",":") else before or after):
                tokens.append(("operator",token))
            continue
        sign = token[0] if token[0] in "+-" else ""
        body = token[len(sign):].lstrip()
        # ASCII spaces separating adjacent numbers are not interpreted as
        # grouping; stop on any ambiguous numeric formatting instead.
        parts = re.split(r"[.,\u066b\u066c\u00a0\u202f ']", body)
        if parts[0] == "" and len(parts) == 2:
            tokens.append((sign, "0", parts[1])); continue
        if len(parts) == 1:
            tokens.append((sign, body, None)); continue
        if (len(parts) != 2 or not re.fullmatch(r"[0-9]+[.,\u066b][0-9]+", body)
                or (len(parts[0]) <= 3 and len(parts[1]) == 3)):
            raise ValueError("ambiguous numeric separator requires editorial review")
        tokens.append((sign, parts[0], parts[1]))
    return tokens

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
            try:
                if numeric_tokens(original[ident]) != numeric_tokens(t):
                    errors.append(f"{ident}: numeric references changed")
            except ValueError as exc:
                errors.append(f"{ident}: {exc}")
        # "todo" is ordinary Spanish and Portuguese vocabulary. Only treat
        # uppercase TODO as a marker when standalone or explicitly annotated.
        if (re.search(r"\b(?:TRANSLATE ME|TBD|PLACEHOLDER)\b",t,re.I)
                or re.search(r"\bTODO\s*:",t)
                or t.strip()=="TODO"):
            errors.append(f"{ident}: placeholder")
    return errors

def format_request(source,locale,audience,region):
    return {"schema":1,"source_sha256":source["source_sha256"],"source_name":source["source_name"],"locale":locale,"audience":audience,"region":region,
        "instructions":["Translate every segment fully, retaining facts, safety warnings, page references, proper names, activity objectives and reading level.",
          "Use locally natural language, not word-for-word calques. Consider dialect, cultural relevance, units and literacy. Do not invent or change facts. Preserve numeric references.",
          "Return exactly one translation object per ID. Preserve the order. Use a newline only for intentional layout fitting. Flag any material adaptation for owner review.",
          "A native or qualified reviewer must confirm meaning, fluency, register, context and all instructions before public distribution."],
        "segments":[{"id":s["id"],"page":s["page"],"text":s["text"]} for s in source["segments"]]}

def guard_outputs(inputs, outputs):
    """Reject output aliases before reading or staging any data."""
    inputs=[Path(p) for p in inputs]
    outputs=[Path(p) for p in outputs]
    for index,out in enumerate(outputs):
        if out.is_symlink() or (out.exists() and not out.is_file()):
            raise ValueError(f"unsafe output path: {out}")
        for other in inputs+outputs[:index]:
            if (out.resolve()==other.resolve()
                    or (out.exists() and other.exists() and out.samefile(other))):
                raise ValueError(f"output aliases an input or another output: {out}")

@contextmanager
def stage_path(dest):
    dest=Path(dest)
    fd,tmp=tempfile.mkstemp(prefix=".localize-",suffix=dest.suffix,dir=dest.parent)
    os.close(fd)
    try:
        yield Path(tmp)
    finally:
        Path(tmp).unlink(missing_ok=True)

def promote_staged(inputs, pairs):
    """Stage all artifacts before promotion and roll back handled failures.
    Each rename is atomic; there is no claim of multi-file crash atomicity.
    """
    guard_outputs(inputs,[dest for _,dest in pairs])
    completed=[]
    with ExitStack() as stack:
        backups={}
        for _,dest in pairs:
            dest=Path(dest)
            if dest.exists():
                backup=stack.enter_context(stage_path(dest))
                backup.unlink()
                os.link(dest,backup)
                backups[dest]=backup
        try:
            for candidate,dest in pairs:
                dest=Path(dest)
                os.replace(candidate,dest)
                completed.append(dest)
        except BaseException:
            for dest in reversed(completed):
                if dest in backups:
                    os.replace(backups[dest],dest)
                else:
                    dest.unlink(missing_ok=True)
            raise

def render(path,edition,dest,regular,bold,*,min_ratio=.80):
    inputs=[path,regular,bold]
    guard_outputs(inputs,[dest])
    with stage_path(dest) as tmp:
        audit = _render_candidate(path,edition,tmp,regular,bold,min_ratio=min_ratio)
        promote_staged(inputs,[(tmp,dest)])
        return audit

def _render_candidate(path,edition,dest,regular,bold,*,min_ratio=.80):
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
            occupied=[]
            planned=[]
            for s in segments:
                r=rows[s["id"]];t=r["text"]; x0,y0,x1,y1=s["bbox"]; cx=r.get("center_x",(x0+x1)/2); width=page.rect.width
                original=s["size"]; baseline=s["origin"][1]
                # Optional editor-controlled geometry, restricted to the original page.
                limit=float(r.get("max_width",min(x1-x0+48,2*min(cx-28,width-cx-28))))
                if not math.isfinite(limit) or not math.isfinite(cx) or limit<=0 or limit>width or not 0<cx<width:raise ValueError(f"{s['id']}: invalid text frame")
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
                    if not math.isfinite(y) or x<1 or x+length>width-1 or y-size*font.ascender<0 or y-size*font.descender>page.rect.height:raise ValueError(f"{s['id']}: outside page")
                    if line.strip():
                        bounds=fitz.Rect(x,y-size*font.ascender,x+length,y-size*font.descender)
                        for previous_id,previous in occupied:
                            if previous_id!=s["id"] and bounds.intersects(previous):
                                raise ValueError(f"{s['id']}: text collision with {previous_id}")
                        occupied.append((s["id"],bounds))
                        planned.append(((x,y),line,name,size,rgb))
                audit.append({"id":s["id"],"page":pi+1,"original":s["text"],"translated":t,"original_size":original,"rendered_size":round(size,3),"lines":len(lines)})
            for position,line,name,size,rgb in planned:
                page.insert_text(position,line,fontname=name,fontsize=size,color=rgb,overlay=True)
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
    if a.cmd=="request":
        inputs=[a.source]
        guard_outputs(inputs,[a.output])
        with stage_path(a.output) as tmp:
            write(tmp,format_request(extract(a.source),a.locale,a.audience,a.region))
            promote_staged(inputs,[(tmp,a.output)])
    else:
        inputs=[a.source,a.edition,a.regular,a.bold]
        guard_outputs(inputs,[a.output,a.audit])
        with stage_path(a.output) as pdf, stage_path(a.audit) as audit_file:
            audit=_render_candidate(a.source,json.loads(Path(a.edition).read_text(encoding="utf-8")),pdf,a.regular,a.bold)
            write(audit_file,audit)
            promote_staged(inputs,[(pdf,a.output),(audit_file,a.audit)])
if __name__=="__main__":main()
