#!/usr/bin/env python3
"""Generate Word (.docx) documents with native OOXML Track Changes (<w:ins> / <w:del>).

Designed for PRC Red Circle partner/counsel review workflows:
1. In-place .docx Track Changes mode:
   Preserves 100% of original Word styles, fonts, automatic numbering, headers, footers,
   margins, and tables, replacing specified paragraphs with fine-grained <w:del> and <w:ins>
   revision runs and enabling <w:trackRevisions/> in word/settings.xml.
   Usage:
     python3 docx_track_changes.py --source-docx orig.docx --replacements edits.json --output revised_tracked.docx

   where edits.json is:
     [{"source": "原段落文本", "edited": "去AI味后的段落文本"}, ...]

2. Text/Markdown pair -> Red Circle .docx Track Changes mode:
   Builds a clean PRC legal standard .docx (宋体 / Times New Roman, 小四 12pt, 1.25x line spacing)
   from --source-text and --edited-text with paragraph-aligned native Word Track Changes.
   Usage:
     python3 docx_track_changes.py --source-text draft.md --edited-text polished.md --output tracked.docx

Safety Gate:
Automatically runs verify_fact_law_lock.analyze() before writing output. Refuses to output
(exit code 2) if any statute, case number, date, monetary amount, uppercase RMB, evidence ID,
or full PRC entity name was altered, unless --allow-lock-diff is explicitly passed.
"""

from __future__ import annotations

import argparse
import copy
import difflib
import json
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path

# Allow importing sibling verify_fact_law_lock.py
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import verify_fact_law_lock as lock_verifier  # noqa: E402


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
ET.register_namespace("w", W_NS)

# Tokenize into punctuation/numbers/English words/single Chinese chars for clean legal diffing
_DIFF_TOKEN_RE = re.compile(r"[A-Za-z0-9_.,%/-]+|[\u4e00-\u9fff]|[^\s\w]|\s+")


def _w(tag: str) -> str:
    return f"{{{W_NS}}}{tag}"


def _tokenize(text: str) -> list[str]:
    return _DIFF_TOKEN_RE.findall(text)


def _make_run(text: str, rpr_template: ET.Element | None, is_del: bool = False) -> ET.Element:
    r = ET.Element(_w("r"))
    if rpr_template is not None:
        r.append(copy.deepcopy(rpr_template))
    t_tag = _w("delText") if is_del else _w("t")
    t = ET.SubElement(r, t_tag)
    if text[:1].isspace() or text[-1:].isspace():
        t.set(XML_SPACE, "preserve")
    t.text = text
    return r


def _apply_tracked_diff_to_paragraph(
    p_elem: ET.Element,
    old_text: str,
    new_text: str,
    rev_id_counter: list[int],
    author: str,
    date_iso: str,
) -> None:
    """Replace runs of <w:p> with unchanged <w:r> plus <w:del>/<w:ins> diff runs, keeping <w:pPr>."""
    ppr = p_elem.find(_w("pPr"))
    ppr_copy = copy.deepcopy(ppr) if ppr is not None else None

    first_rpr: ET.Element | None = None
    for r in p_elem.findall(_w("r")):
        rpr = r.find(_w("rPr"))
        if rpr is not None:
            first_rpr = copy.deepcopy(rpr)
            break

    # Clear paragraph children and restore <w:pPr>
    for child in list(p_elem):
        p_elem.remove(child)
    if ppr_copy is not None:
        p_elem.append(ppr_copy)

    if old_text == new_text:
        if new_text:
            p_elem.append(_make_run(new_text, first_rpr, is_del=False))
        return

    old_tokens = _tokenize(old_text)
    new_tokens = _tokenize(new_text)
    matcher = difflib.SequenceMatcher(a=old_tokens, b=new_tokens, autojunk=False)

    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op == "equal":
            seg = "".join(old_tokens[i1:i2])
            if seg:
                p_elem.append(_make_run(seg, first_rpr, is_del=False))
        elif op in ("delete", "replace"):
            del_seg = "".join(old_tokens[i1:i2])
            if del_seg:
                rev_id_counter[0] += 1
                del_el = ET.SubElement(
                    p_elem,
                    _w("del"),
                    {_w("id"): str(rev_id_counter[0]), _w("author"): author, _w("date"): date_iso},
                )
                del_el.append(_make_run(del_seg, first_rpr, is_del=True))
            if op == "replace":
                ins_seg = "".join(new_tokens[j1:j2])
                if ins_seg:
                    rev_id_counter[0] += 1
                    ins_el = ET.SubElement(
                        p_elem,
                        _w("ins"),
                        {_w("id"): str(rev_id_counter[0]), _w("author"): author, _w("date"): date_iso},
                    )
                    ins_el.append(_make_run(ins_seg, first_rpr, is_del=False))
        elif op == "insert":
            ins_seg = "".join(new_tokens[j1:j2])
            if ins_seg:
                rev_id_counter[0] += 1
                ins_el = ET.SubElement(
                    p_elem,
                    _w("ins"),
                    {_w("id"): str(rev_id_counter[0]), _w("author"): author, _w("date"): date_iso},
                )
                ins_el.append(_make_run(ins_seg, first_rpr, is_del=False))


def _enable_track_revisions(settings_xml: bytes) -> bytes:
    root = ET.fromstring(settings_xml)
    if root.find(_w("trackRevisions")) is None:
        ET.SubElement(root, _w("trackRevisions"))
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _paragraph_visible_text(p_elem: ET.Element) -> str:
    parts: list[str] = []

    def _walk(node: ET.Element) -> None:
        if node.tag == _w("del"):
            return
        if node.tag == _w("t") and node.text:
            parts.append(node.text)
        for ch in node:
            _walk(ch)

    _walk(p_elem)
    return "".join(parts)


def apply_replacements_to_docx(
    source_docx: Path,
    replacements: list[dict[str, str]],
    output_docx: Path,
    author: str,
    allow_lock_diff: bool = False,
) -> tuple[int, dict]:
    """Apply paragraph replacements into an existing .docx with native Track Changes."""
    with zipfile.ZipFile(source_docx, "r") as zf:
        doc_xml = zf.read("word/document.xml")
        settings_xml = zf.read("word/settings.xml") if "word/settings.xml" in zf.namelist() else None
        all_entries = {name: zf.read(name) for name in zf.namelist()}

    root = ET.fromstring(doc_xml)
    paragraphs = list(root.iter(_w("p")))
    before_lines = [_paragraph_visible_text(p) for p in paragraphs if _paragraph_visible_text(p).strip()]

    date_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rev_counter = [100]
    applied_count = 0

    # Queue replacements by exact stripped paragraph text match
    pending = [(item["source"].strip(), item["edited"].strip()) for item in replacements]

    for p in paragraphs:
        p_txt = _paragraph_visible_text(p).strip()
        if not p_txt:
            continue
        for idx, (src_t, dst_t) in enumerate(pending):
            if p_txt == src_t:
                _apply_tracked_diff_to_paragraph(p, p_txt, dst_t, rev_counter, author, date_iso)
                pending.pop(idx)
                applied_count += 1
                break

    after_lines = [_paragraph_visible_text(p) for p in paragraphs if _paragraph_visible_text(p).strip()]
    lock_report = lock_verifier.analyze("\n".join(before_lines), "\n".join(after_lines))

    if not lock_report["hard_lock_passed"] and not allow_lock_diff:
        return applied_count, lock_report

    all_entries["word/document.xml"] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    if settings_xml is not None:
        all_entries["word/settings.xml"] = _enable_track_revisions(settings_xml)

    output_docx.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_docx, "w", zipfile.ZIP_DEFLATED) as out_zf:
        for name, data in all_entries.items():
            out_zf.writestr(name, data)

    return applied_count, lock_report


def _strip_md_heading(line: str) -> tuple[int, str]:
    m = re.match(r"^(#{1,4})\s+(.*)$", line.strip())
    if m:
        return len(m.group(1)), m.group(2).strip()
    return 0, line.strip()


def build_tracked_docx_from_text_pair(
    source_text: str,
    edited_text: str,
    output_docx: Path,
    author: str,
    allow_lock_diff: bool = False,
) -> dict:
    """Create a Red Circle formatted .docx with native Word Track Changes from two text/md files."""
    lock_report = lock_verifier.analyze(source_text, edited_text)
    if not lock_report["hard_lock_passed"] and not allow_lock_diff:
        return lock_report

    import docx
    from docx.oxml.ns import qn
    from docx.shared import Pt

    doc = docx.Document()
    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Times New Roman"
    normal_style.font.size = Pt(12)  # 小四
    normal_style._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    normal_style.paragraph_format.line_spacing = 1.25
    normal_style.paragraph_format.space_after = Pt(4)

    src_paras = [ln.strip() for ln in source_text.splitlines() if ln.strip()]
    dst_paras = [ln.strip() for ln in edited_text.splitlines() if ln.strip()]

    # Align paragraph blocks using SequenceMatcher over normalized prefixes/similarity
    seq = difflib.SequenceMatcher(a=src_paras, b=dst_paras, autojunk=False)
    aligned_ops: list[tuple[str, str]] = []

    for tag, i1, i2, j1, j2 in seq.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                aligned_ops.append((src_paras[i1 + k], dst_paras[j1 + k]))
        elif tag == "replace":
            common = min(i2 - i1, j2 - j1)
            for k in range(common):
                aligned_ops.append((src_paras[i1 + k], dst_paras[j1 + k]))
            for k in range(common, i2 - i1):
                aligned_ops.append((src_paras[i1 + k], ""))
            for k in range(common, j2 - j1):
                aligned_ops.append(("", dst_paras[j1 + k]))
        elif tag == "delete":
            for k in range(i1, i2):
                aligned_ops.append((src_paras[k], ""))
        elif tag == "insert":
            for k in range(j1, j2):
                aligned_ops.append(("", dst_paras[k]))

    # Write base paragraphs first so every paragraph gets clean Red Circle <w:rPr>
    pair_records: list[tuple[int, str, str]] = []
    for idx, (s_raw, d_raw) in enumerate(aligned_ops):
        _, s_clean = _strip_md_heading(s_raw) if s_raw else (0, "")
        h_level, d_clean = _strip_md_heading(d_raw) if d_raw else (0, "")
        p = doc.add_paragraph()
        run = p.add_run(d_clean or s_clean or " ")
        run.font.name = "Times New Roman"
        run._element.rPr.rFonts.set(qn("w:eastAsia"), "黑体" if h_level > 0 else "宋体")
        run.font.bold = h_level > 0
        run.font.size = Pt(14 if h_level == 1 else 12)
        pair_records.append((idx, s_clean, d_clean))

    with tempfile.TemporaryDirectory() as td:
        base_docx = Path(td) / "base.docx"
        doc.save(str(base_docx))

        with zipfile.ZipFile(base_docx, "r") as zf:
            doc_xml = zf.read("word/document.xml")
            settings_xml = zf.read("word/settings.xml")
            entries = {name: zf.read(name) for name in zf.namelist()}

        root = ET.fromstring(doc_xml)
        p_elems = list(root.iter(_w("p")))
        date_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        rev_counter = [100]

        for idx, s_clean, d_clean in pair_records:
            if idx < len(p_elems):
                _apply_tracked_diff_to_paragraph(p_elems[idx], s_clean, d_clean, rev_counter, author, date_iso)

        entries["word/document.xml"] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        entries["word/settings.xml"] = _enable_track_revisions(settings_xml)

        output_docx.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(output_docx, "w", zipfile.ZIP_DEFLATED) as out_zf:
            for name, data in entries.items():
                out_zf.writestr(name, data)

    return lock_report


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate Word (.docx) with native OOXML Track Changes and automatic PRC fact/statute lock verification."
    )
    parser.add_argument("--source-docx", help="Existing .docx to apply in-place Track Changes onto")
    parser.add_argument("--replacements", help="JSON file of [{'source': '...', 'edited': '...'}] for --source-docx")
    parser.add_argument("--source-text", help="Original .txt/.md file (for standalone .docx generation)")
    parser.add_argument("--edited-text", help="De-AI'd .txt/.md file (for standalone .docx generation)")
    parser.add_argument("--output", required=True, help="Output .docx path with Track Changes enabled")
    parser.add_argument("--author", default="Legal-Humanizer-ZH", help="Revision author shown in Word Track Changes")
    parser.add_argument(
        "--allow-lock-diff",
        action="store_true",
        help="Force output even if verify_fact_law_lock reports a hard-lock difference",
    )
    args = parser.parse_args()

    out_path = Path(args.output)

    if args.source_docx and args.replacements:
        repl_data = json.loads(Path(args.replacements).read_text(encoding="utf-8"))
        applied, report = apply_replacements_to_docx(
            Path(args.source_docx), repl_data, out_path, args.author, args.allow_lock_diff
        )
        print(lock_verifier.format_report(report))
        if not report["hard_lock_passed"] and not args.allow_lock_diff:
            print("\n[ABORTED] 检测到事实/法条硬锁定差异，已拒绝生成 .docx（如需强制导出请加 --allow-lock-diff）。")
            return 2
        print(f"\n[OK] 已在原样式基础上写入 {applied} 段修订留痕 -> {out_path}")
        return 0

    if args.source_text and args.edited_text:
        s_txt = lock_verifier.read_document_text(args.source_text)
        e_txt = lock_verifier.read_document_text(args.edited_text)
        report = build_tracked_docx_from_text_pair(s_txt, e_txt, out_path, args.author, args.allow_lock_diff)
        print(lock_verifier.format_report(report))
        if not report["hard_lock_passed"] and not args.allow_lock_diff:
            print("\n[ABORTED] 检测到事实/法条硬锁定差异，已拒绝生成 .docx（如需强制导出请加 --allow-lock-diff）。")
            return 2
        print(f"\n[OK] 已生成带原生 Word 修订留痕（Track Changes）文书 -> {out_path}")
        return 0

    parser.error("Provide either (--source-docx AND --replacements) OR (--source-text AND --edited-text).")
    return 1


if __name__ == "__main__":
    sys.exit(main())
