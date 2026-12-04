#!/usr/bin/env python3
"""Verify fact, statute, entity, and structural locks between original and de-AI'd PRC legal text.

v2.0 capabilities:
1. Direct .txt / .md / .docx reading (for .docx, reads post-revision visible text, skipping <w:del>).
2. HARD LOCKS (exit code 2 on diff):
   - Statute & document titles (《...》)
   - Article / paragraph / item & decimal contract clause references (第X条第X款第X项 / 第4.2.1条)
   - PRC court & arbitration case numbers (案号)
   - Dates (YYYY年M月D日 / YYYY-MM-DD / YYYY/MM/DD)
   - Monetary amounts (Arabic + units) AND formal Chinese uppercase currency (壹佰贰拾万元整)
   - Percentages & per-ten-thousand rates
   - Evidence / exhibit / attachment labels (证据X / 附件X)
   - PRC full entity names (company / partnership / court / arbitration / law firm full names)
   - Defined short names (以下简称“...”)
   - Optional Glossary enforcement (--glossary glossary.json)
3. SEMANTIC DRIFT WARNINGS (advisory):
   - Obligation & authorization modals (应当/必须/须/不得/禁止/可以/有权)
   - High-risk civil/commercial doctrinal terms (无效/可撤销/解除/终止/连带责任/定金等)
   - Uncertainty & scope qualifiers (可能/倾向于/原则上/截至/据称/存在...风险等)
   - Negation counts
4. STRUCTURAL TEXTURE & AI-SLOP RESIDUAL SCAN (on edited text):
   - Empty container headings, mechanical 3x3 section symmetry, paragraph-opening repetition,
     abnormally uniform paragraph lengths, plus 10 categories of PRC legal AI clichés.
5. MULTI-DOCUMENT CONSISTENCY CHECK (--related doc2.md ...):
   - Cross-checks defined-term mappings across related case/transaction documents.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def read_document_text(path_str: str) -> str:
    """Read UTF-8 text or extract post-revision visible text from a .docx file."""
    path = Path(path_str)
    if path.suffix.lower() != ".docx":
        return path.read_text(encoding="utf-8")

    with zipfile.ZipFile(path, "r") as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)

    paragraphs: list[str] = []
    for p in root.iter(f"{{{W_NS}}}p"):
        parts: list[str] = []
        for elem in p.iter():
            # Skip deleted runs inside <w:del>
            if elem.tag == f"{{{W_NS}}}del":
                continue
            if elem.tag == f"{{{W_NS}}}t" and elem.text:
                parts.append(elem.text)
        # Exclude any <w:t> that might sit inside <w:del> (Word normally uses <w:delText>, but guard anyway)
        del_texts = [t.text for d in p.iter(f"{{{W_NS}}}del") for t in d.iter(f"{{{W_NS}}}t") if t.text]
        line = "".join(parts)
        if del_texts:
            # Rebuild walking children recursively so <w:del> subtrees are cleanly excluded
            clean_parts: list[str] = []

            def _walk(node: ET.Element) -> None:
                if node.tag == f"{{{W_NS}}}del":
                    return
                if node.tag == f"{{{W_NS}}}t" and node.text:
                    clean_parts.append(node.text)
                for child in node:
                    _walk(child)

            _walk(p)
            line = "".join(clean_parts)
        if line.strip():
            paragraphs.append(line)
    return "\n".join(paragraphs)


# --- Regex locks ---

_CN_NUM = r"[一二三四五六七八九十百千零〇两0-9]+"
_CLAUSE_NUM = r"(?:\d+(?:\.\d+)+|[一二三四五六七八九十百千零〇两0-9]+)"

_BOOK_TITLE_RE = re.compile(r"《[^《》\n]{2,60}》")

_ARTICLE_RE = re.compile(
    rf"第\s*{_CLAUSE_NUM}\s*条(?:\s*之\s*{_CN_NUM})?(?:\s*第\s*{_CN_NUM}\s*款)?(?:\s*第\s*{_CN_NUM}\s*项)?"
)

_CASE_NO_RE = re.compile(
    r"[（(]\s*(?:19|20)\d{2}\s*[）)][^（）()\n]{1,24}?"
    r"(?:民初|民终|民申|民再|民辖终|民辖|民监|执异|执复|执监|执保|执|破申|破|清申|清|仲|裁|行初|行终|刑初|刑终|商初|商终)"
    r"[^（）()\n]{0,18}?号"
)

_DATE_RE = re.compile(
    r"(?:(?:19|20)\d{2}\s*年\s*\d{1,2}\s*月(?:\s*\d{1,2}\s*日)?)"
    r"|(?:(?:19|20)\d{2}[-/.]\d{1,2}[-/.]\d{1,2})"
)

_MONEY_RE = re.compile(
    r"(?:人民币|美元|港元|欧元|RMB|USD|HKD|EUR)?\s*"
    r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s*(?:万|亿|千|百)?\s*(?:元|万元|亿元|美元|港元|欧元)"
)

_CN_UPPER_MONEY_RE = re.compile(
    r"[壹贰叁肆伍陆柒捌玖拾佰仟万亿零〇]{2,}[圆元](?:整|正|[壹贰叁肆伍陆柒捌玖拾零〇角分整正]+)"
)

_PERCENT_RE = re.compile(
    r"(?:\d+(?:\.\d+)?\s*%|百分之[一二三四五六七八九十百千零〇点0-9]+|万分之[一二三四五六七八九十百千零〇点0-9]+)"
)

_EVIDENCE_RE = re.compile(
    rf"(?:证据|附件|附表|清单)\s*(?:{_CN_NUM}|[A-Za-z](?:-\d+)?)(?![\u4e00-\u9fff])"
)

# Anchored PRC full entity names (geographic/national prefix + core without '的' + formal org suffix)
_ADMIN_PREFIX = (
    r"(?:中华人民共和国|中国|最高人民法院|最高人民检察院|"
    r"北京市?|上海市?|天津市?|重庆市?|河北省?|山西省?|辽宁省?|吉林省?|黑龙江省?|"
    r"江苏省?|浙江省?|安徽省?|福建省?|江西省?|山东省?|河南省?|湖北省?|湖南省?|"
    r"广东省?|海南省?|四川省?|贵州省?|云南省?|陕西省?|甘肃省?|青海省?|台湾省?|"
    r"内蒙古(?:自治区)?|广西(?:壮族自治区)?|西藏(?:自治区)?|宁夏(?:回族自治区)?|新疆(?:维吾尔自治区)?|"
    r"香港|澳门|深圳市?|广州市?|杭州市?|南京市?|苏州市?|无锡市?|宁波市?|温州市?|"
    r"合肥市?|福州市?|厦门市?|济南市?|青岛市?|郑州市?|武汉市?|长沙市?|珠海市?|"
    r"佛山市?|东莞市?|成都市?|贵阳市?|昆明市?|西安市?|大连市?|沈阳市?|长春市?|"
    r"哈尔滨市?|石家庄市?|太原市?|南昌市?|南宁市?|海口市?|兰州市?|西宁市?|银川市?|乌鲁木齐市?)"
)
_ENTITY_SUFFIX = (
    r"(?:股份有限公司|有限责任公司|有限公司|合伙企业（有限合伙）|合伙企业\(有限合伙\)|"
    r"有限合伙企业|普通合伙企业|律师事务所（特殊普通合伙）|律师事务所|会计师事务所（特殊普通合伙）|"
    r"会计师事务所|中级人民法院|高级人民法院|人民法院|国际仲裁院|仲裁委员会|公证处)"
)
_ENTITY_FULL_RE = re.compile(
    rf"{_ADMIN_PREFIX}[\u4e00-\u9fffA-Za-z0-9·]{{1,24}}?{_ENTITY_SUFFIX}"
)

# Defined short terms: （以下简称“目标公司”） / (“目标公司”)
_DEFINED_TERM_RE = re.compile(
    r"(?:以下简称|下称|简称|定义为|合称)\s*[“\"「]([^”\"」\n]{1,24})[”\"」]"
)

# Entity -> short-name pair extractor for multi-doc consistency
_DEFINITION_PAIR_RE = re.compile(
    r"([\u4e00-\u9fffA-Za-z0-9《》·]{2,36})\s*[（(]\s*(?:以下简称|下称|简称)?\s*[“\"「]([^”\"」\n]{1,20})[”\"」]\s*[）)]"
)

_LIST_PREFIX_RE = re.compile(r"(?m)^[\t ]*(?:[-*]\s+)?(?:[（(]\d+[）)]|\d+(?:\.\d+)*[.、)）])\s+")
_ARABIC_NUM_RE = re.compile(r"(?<![A-Za-z0-9.])\d{1,3}(?:,\d{3})*(?:\.\d+)?(?![A-Za-z0-9.])")
_LONG_QUOTE_RE = re.compile(r"“([^“”\n]{10,})”")

# --- Semantic drift watchlists ---

_MODALS = ("应当", "必须", "须", "不得", "禁止", "可以", "有权")

_DOCTRINAL_TERMS = (
    "无效",
    "可撤销",
    "撤销",
    "效力待定",
    "不发生效力",
    "未生效",
    "解除",
    "终止",
    "连带责任",
    "补充责任",
    "按份责任",
    "连带责任保证",
    "一般保证",
    "定金",
    "订金",
    "预付款",
    "违约金",
    "赔偿损失",
    "违约",
    "侵权",
    "缔约过失",
    "恶意串通",
    "根本违约",
    "诉讼时效",
    "除斥期间",
    "管辖",
    "主管",
    "法定解除",
    "约定解除",
)

_EPISTEMIC_TERMS = (
    "可能",
    "倾向于",
    "原则上",
    "据称",
    "据陈述",
    "暂未",
    "尚未",
    "尚无",
    "未经核实",
    "待核实",
    "截至",
    "基于",
    "前提下",
    "假设",
    "风险",
    "瑕疵",
)

_NEGATION_RE = re.compile(r"不得|并非|未曾|尚未|没有|无权|不予|不能|不可|不构成|不存在|未|无")

# --- AI-slop patterns ---

_SLOP_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("时代背景起手", re.compile(r"随着[^，。\n]{2,20}(?:不断发展|蓬勃发展|日益深入|推进)|在当前[^，。\n]{2,18}背景下")),
    ("空洞升华/道德说教", re.compile(r"营商环境优化|社会诚信体系|经得起历史检验|还[^，。\n]{1,6}一个公道|契约精神的深刻|维护社会公平正义")),
    ("情绪化道德批判", re.compile(r"丧尽天良|令人发指|极其恶劣|毫无契约精神|公然践踏|耍赖|铁证如山")),
    ("虚高绝对副词", re.compile(r"毋庸置疑|显而易见|不言而喻|毫无悬念|百分之百")),
    ("大厂/咨询黑话", re.compile(r"赋能|抓手|闭环|底层逻辑|顶层设计|降维打击|组合拳|护城河|痛点|重塑|生态")),
    ("AI高频套话/预告", re.compile(r"值得注意的是|不难看出|不可否认的是|需要明确的是|深入剖析|深度剖析|多维透视|全面审视|综上所述")),
    ("客服腔/聊天残留", re.compile(r"希望[^，。\n]{0,12}(?:对您)?有所帮助|欢迎随时沟通|如有任何问题|好的[，,]以下为您|仅供参考[，,]具体请咨询")),
    ("常见法律用字笔误", re.compile(r"截止本(?:报告|意见书|备忘录|函)出具之日|代表和保证|管辖权法律")),
    ("Markdown粗体清单体", re.compile(r"(?m)^\s*[-*]\s+\*\*[^*\n]{2,16}\*\*\s*[：:]")),
    ("Emoji装饰符", re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")),
]

_CONTAINER_HEADING_RE = re.compile(
    r"(?m)^[\t ]*(?:#{1,4}\s+|[一二三四五六七八九十]+、|[（(][一二三四五六七八九十]+[）)]|\d+(?:\.\d+)*[.、\s])"
    r"[^\n]{2,36}?(?:维度分析|深度剖析|深入剖析|多维透视|全景审视|体系构建|路径探析|机制闭环|全景剖析)\s*$"
)
_L1_CN_RE = re.compile(r"(?m)^[\t ]*(?:#{1,2}\s*)?[一二三四五六七八九十]+、")
_L2_CN_RE = re.compile(r"(?m)^[\t ]*(?:#{2,3}\s*)?[（(][一二三四五六七八九十]+[）)]")


def _normalize_space(s: str) -> str:
    return re.sub(r"\s+", "", s)


def _normalize_date(s: str) -> str:
    s = _normalize_space(s)
    m = re.match(r"((?:19|20)\d{2})[-/.年](\d{1,2})(?:[-/.月](\d{1,2})日?)?", s)
    if not m:
        return s
    y, mo, d = m.group(1), int(m.group(2)), m.group(3)
    if d is not None:
        return f"{y}-{mo:02d}-{int(d):02d}"
    return f"{y}-{mo:02d}"


def _extract_entities(text: str) -> Counter[str]:
    found: list[str] = []
    for m in _ENTITY_FULL_RE.findall(text):
        norm = _normalize_space(m).replace("(", "（").replace(")", "）")
        if "的" not in norm:
            found.append(norm)
    return Counter(found)


def _extract_locks(text: str) -> dict[str, Counter[str]]:
    stripped = _LIST_PREFIX_RE.sub("", text)
    return {
        "book_titles": Counter(_normalize_space(m) for m in _BOOK_TITLE_RE.findall(text)),
        "articles": Counter(_normalize_space(m) for m in _ARTICLE_RE.findall(text)),
        "case_numbers": Counter(
            _normalize_space(m).replace("(", "（").replace(")", "）")
            for m in _CASE_NO_RE.findall(text)
        ),
        "dates": Counter(_normalize_date(m) for m in _DATE_RE.findall(text)),
        "money": Counter(_normalize_space(m) for m in _MONEY_RE.findall(text)),
        "cn_upper_money": Counter(_normalize_space(m) for m in _CN_UPPER_MONEY_RE.findall(text)),
        "percentages": Counter(_normalize_space(m) for m in _PERCENT_RE.findall(text)),
        "evidence_ids": Counter(_normalize_space(m) for m in _EVIDENCE_RE.findall(text)),
        "entity_names": _extract_entities(text),
        "defined_terms": Counter(_normalize_space(m) for m in _DEFINED_TERM_RE.findall(text)),
        "arabic_numbers": Counter(m.replace(",", "") for m in _ARABIC_NUM_RE.findall(stripped)),
        "long_quotes": Counter(m.strip() for m in _LONG_QUOTE_RE.findall(text)),
    }


def _diff_counters(src: Counter[str], dst: Counter[str]) -> dict[str, Any]:
    removed = dict((src - dst).items())
    added = dict((dst - src).items())
    return {"removed": removed, "added": added, "ok": not removed and not added}


def _diff_term_counts(src_text: str, dst_text: str, terms: tuple[str, ...]) -> list[dict[str, Any]]:
    diffs: list[dict[str, Any]] = []
    for t in terms:
        c_src = src_text.count(t)
        c_dst = dst_text.count(t)
        if c_src != c_dst:
            diffs.append({"term": t, "source": c_src, "edited": c_dst, "delta": c_dst - c_src})
    return diffs


def _scan_slop(text: str) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for label, pattern in _SLOP_PATTERNS:
        matches = [m.group(0) for m in pattern.finditer(text)]
        if matches:
            hits.append({"category": label, "count": len(matches), "samples": matches[:5]})
    return hits


def _audit_structural_texture(text: str) -> list[dict[str, Any]]:
    warnings: list[dict[str, Any]] = []

    # 1. Empty container headings
    bad_headings = [m.group(0).strip() for m in _CONTAINER_HEADING_RE.finditer(text)]
    if bad_headings:
        warnings.append({
            "type": "工程化空洞容器标题",
            "detail": f"命中 {len(bad_headings)} 处空洞标题，建议改为直指法律问题或核心判断的实务标题",
            "samples": bad_headings[:5],
        })

    # 2. Mechanical section symmetry (e.g., >=3 L1 sections each containing exact same >=3 L2 subsections)
    l1_positions = [m.start() for m in _L1_CN_RE.finditer(text)]
    if len(l1_positions) >= 3:
        sub_counts: list[int] = []
        for idx, start in enumerate(l1_positions):
            end = l1_positions[idx + 1] if idx + 1 < len(l1_positions) else len(text)
            sub_counts.append(len(_L2_CN_RE.findall(text[start:end])))
        if len(set(sub_counts)) == 1 and sub_counts[0] >= 3:
            warnings.append({
                "type": "机械对称章节结构",
                "detail": f"连续 {len(sub_counts)} 个一级标题下均机械包含 {sub_counts[0]} 个二级标题，请确认是否存在凑数分节",
                "samples": sub_counts,
            })

    # 3. Paragraph-opening repetition & uniform paragraph length
    body_paras: list[str] = []
    for raw_line in text.splitlines():
        s = raw_line.strip()
        if not s:
            continue
        # Skip short headings
        if len(s) < 35 and (
            s.startswith("#")
            or re.match(r"^(?:[一二三四五六七八九十]+、|[（(][一二三四五六七八九十0-9]+[）)]|\d+(?:\.\d+)*[.、\s])", s)
        ):
            continue
        cleaned = _LIST_PREFIX_RE.sub("", s).strip()
        if len(cleaned) >= 25:
            body_paras.append(cleaned)

    if len(body_paras) >= 3:
        prefixes = [p[:3] for p in body_paras]
        streak = 1
        repeated_prefixes: list[str] = []
        for i in range(1, len(prefixes)):
            if prefixes[i] == prefixes[i - 1]:
                streak += 1
                if streak == 3:
                    repeated_prefixes.append(prefixes[i])
            else:
                streak = 1
        if repeated_prefixes:
            warnings.append({
                "type": "连续段首句式复读",
                "detail": f"连续 3 段以上以相同前缀起句：{repeated_prefixes}",
                "samples": repeated_prefixes,
            })

    long_paras = [len(p) for p in body_paras if len(p) >= 45]
    if len(long_paras) >= 5:
        mean_len = sum(long_paras) / len(long_paras)
        variance = sum((x - mean_len) ** 2 for x in long_paras) / len(long_paras)
        cv = math.sqrt(variance) / max(mean_len, 1.0)
        if cv < 0.13:
            warnings.append({
                "type": "段落长度高度均质",
                "detail": f"{len(long_paras)} 个正文长段字数变异系数仅 {cv:.3f} (<0.13)，存在典型 AI 等长方块段痕迹",
                "samples": long_paras[:8],
            })

    return warnings


def _check_glossary(edited_text: str, glossary: dict[str, Any]) -> list[dict[str, Any]]:
    violations: list[dict[str, Any]] = []
    entities_cfg = glossary.get("entities", {})
    for full_name, rules in entities_cfg.items():
        for bad in rules.get("forbidden_variants", []):
            cnt = edited_text.count(bad)
            if cnt > 0:
                violations.append({
                    "entity": full_name,
                    "issue": "forbidden_variant_used",
                    "variant": bad,
                    "count": cnt,
                    "approved_short": rules.get("approved_short", []),
                })
    return violations


def _check_multidoc_consistency(
    edited_label: str, edited_text: str, related_docs: list[tuple[str, str]]
) -> list[dict[str, Any]]:
    conflicts: list[dict[str, Any]] = []
    all_docs = [(edited_label, edited_text)] + related_docs

    # Map entity -> {short_term: [doc_labels]} and short_term -> {entity: [doc_labels]}
    entity_to_shorts: dict[str, dict[str, list[str]]] = {}
    short_to_entities: dict[str, dict[str, list[str]]] = {}

    for label, txt in all_docs:
        for ent_raw, short_raw in _DEFINITION_PAIR_RE.findall(txt):
            ent = _normalize_space(ent_raw)
            m_full = _ENTITY_FULL_RE.search(ent)
            if m_full:
                ent = m_full.group(0)
            else:
                ent = re.sub(
                    r"^(?:.*(?:与|向|由|委托|代表|诉|系|为|指)|(?:原告|被告|上诉人|被上诉人|申请人|被申请人|第三人|甲方|乙方|丙方|丁方)+)",
                    "",
                    ent,
                )
            short = _normalize_space(short_raw)
            if len(ent) < 3:
                continue
            entity_to_shorts.setdefault(ent, {}).setdefault(short, []).append(label)
            short_to_entities.setdefault(short, {}).setdefault(ent, []).append(label)

    for ent, shorts_map in entity_to_shorts.items():
        if len(shorts_map) > 1:
            conflicts.append({
                "type": "同一主体跨文书简称不一致",
                "entity": ent,
                "definitions": shorts_map,
            })
    for short, ents_map in short_to_entities.items():
        if len(ents_map) > 1:
            conflicts.append({
                "type": "同一简称跨文书指向不同主体",
                "short_term": short,
                "entities": ents_map,
            })
    return conflicts


def analyze(
    source_text: str,
    edited_text: str,
    glossary: dict[str, Any] | None = None,
    related_docs: list[tuple[str, str]] | None = None,
    edited_label: str = "edited",
) -> dict[str, Any]:
    src_locks = _extract_locks(source_text)
    dst_locks = _extract_locks(edited_text)

    hard_lock_keys = (
        "book_titles",
        "articles",
        "case_numbers",
        "dates",
        "money",
        "cn_upper_money",
        "percentages",
        "evidence_ids",
        "entity_names",
        "defined_terms",
    )
    hard_diffs = {k: _diff_counters(src_locks[k], dst_locks[k]) for k in hard_lock_keys}
    glossary_violations = _check_glossary(edited_text, glossary) if glossary else []
    multidoc_conflicts = (
        _check_multidoc_consistency(edited_label, edited_text, related_docs) if related_docs else []
    )

    hard_ok = (
        all(v["ok"] for v in hard_diffs.values())
        and not glossary_violations
        and not multidoc_conflicts
    )

    advisory_locks = {
        "arabic_numbers": _diff_counters(src_locks["arabic_numbers"], dst_locks["arabic_numbers"]),
        "long_quotes": _diff_counters(src_locks["long_quotes"], dst_locks["long_quotes"]),
    }

    modal_diffs = _diff_term_counts(source_text, edited_text, _MODALS)
    doctrinal_diffs = _diff_term_counts(source_text, edited_text, _DOCTRINAL_TERMS)
    epistemic_diffs = _diff_term_counts(source_text, edited_text, _EPISTEMIC_TERMS)

    src_neg = len(_NEGATION_RE.findall(source_text))
    dst_neg = len(_NEGATION_RE.findall(edited_text))

    slop_hits = _scan_slop(edited_text)
    structural_warnings = _audit_structural_texture(edited_text)

    return {
        "hard_lock_passed": hard_ok,
        "hard_locks": hard_diffs,
        "glossary_violations": glossary_violations,
        "multidoc_conflicts": multidoc_conflicts,
        "advisory_locks": advisory_locks,
        "semantic_drift_warnings": {
            "modals": modal_diffs,
            "doctrinal_terms": doctrinal_diffs,
            "epistemic_qualifiers": epistemic_diffs,
            "negation_count": {"source": src_neg, "edited": dst_neg, "delta": dst_neg - src_neg},
        },
        "ai_slop_residuals": slop_hits,
        "structural_texture_warnings": structural_warnings,
        "length_chars": {
            "source": len(source_text),
            "edited": len(edited_text),
            "ratio": round(len(edited_text) / max(len(source_text), 1), 3),
        },
    }


def format_report(result: dict[str, Any]) -> str:
    lines: list[str] = []
    status = "PASS" if result["hard_lock_passed"] else "FAIL (检测到事实/法条/主体/词表硬锁定差异)"
    lines.append(f"=== Legal Humanizer ZH v2.0 锁定核验报告 [{status}] ===")
    lc = result["length_chars"]
    lines.append(f"字数变化：{lc['source']} -> {lc['edited']} (比例 {lc['ratio']})")
    lines.append("")

    lines.append("[1] 硬锁定项（法条、条款、案号、日期、小写/大写金额、百分比、证据号、主体全称、定义简称）")
    any_hard_issue = False
    for key, diff in result["hard_locks"].items():
        if not diff["ok"]:
            any_hard_issue = True
            lines.append(f"  - [FAIL] {key}:")
            if diff["removed"]:
                lines.append(f"      缺失: {diff['removed']}")
            if diff["added"]:
                lines.append(f"      新增: {diff['added']}")
    for gv in result["glossary_violations"]:
        any_hard_issue = True
        lines.append(
            f"  - [FAIL] glossary 禁用简称命中: 主体 '{gv['entity']}' 出现了禁用称谓 '{gv['variant']}' ({gv['count']}次)，应统一为 {gv['approved_short']}"
        )
    for mc in result["multidoc_conflicts"]:
        any_hard_issue = True
        lines.append(f"  - [FAIL] 跨文书简称冲突: {mc}")
    if not any_hard_issue:
        lines.append("  - 全部硬锁定项一致。")

    lines.append("")
    lines.append("[2] 辅助锁定项（纯阿拉伯数字、直接长引语）")
    any_adv = False
    for key, diff in result["advisory_locks"].items():
        if not diff["ok"]:
            any_adv = True
            lines.append(f"  - [CHECK] {key}:")
            if diff["removed"]:
                lines.append(f"      减少: {diff['removed']}")
            if diff["added"]:
                lines.append(f"      增加: {diff['added']}")
    if not any_adv:
        lines.append("  - 全部辅助锁定项一致。")

    lines.append("")
    lines.append("[3] 语义漂移提示（情态词、核心法律概念、不确定限定词、否定词）")
    sd = result["semantic_drift_warnings"]
    any_drift = False
    for section in ("modals", "doctrinal_terms", "epistemic_qualifiers"):
        if sd[section]:
            any_drift = True
            lines.append(f"  - {section}:")
            for item in sd[section]:
                lines.append(
                    f"      {item['term']}: {item['source']} -> {item['edited']} ({item['delta']:+d})"
                )
    neg = sd["negation_count"]
    if neg["delta"] != 0:
        any_drift = True
        lines.append(f"  - 否定词总数: {neg['source']} -> {neg['edited']} ({neg['delta']:+d})")
    if not any_drift:
        lines.append("  - 未检测到关键法律情态/术语/限定词计数变动。")

    lines.append("")
    lines.append("[4] 改写稿 AI 味套话与结构同构度扫描")
    if not result["ai_slop_residuals"] and not result["structural_texture_warnings"]:
        lines.append("  - 未命中高频 AI 套话、Markdown 清单体残留或机械同构特征。")
    else:
        for hit in result["ai_slop_residuals"]:
            lines.append(f"  - [WARN] {hit['category']} ({hit['count']}处): {hit['samples']}")
        for sw in result["structural_texture_warnings"]:
            lines.append(f"  - [WARN] {sw['type']}: {sw['detail']}")

    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify PRC legal document fact, statute, entity & glossary locks (supports .txt/.md/.docx)."
    )
    parser.add_argument("--source", required=True, help="Path to original legal file (.txt/.md/.docx)")
    parser.add_argument("--edited", required=True, help="Path to de-AI'd legal file (.txt/.md/.docx)")
    parser.add_argument("--glossary", help="Optional path to glossary JSON locking approved/forbidden short names")
    parser.add_argument("--related", nargs="*", default=[], help="Optional related case/project files for cross-doc term consistency")
    parser.add_argument("--json", action="store_true", help="Output structured JSON")
    args = parser.parse_args()

    source_text = read_document_text(args.source)
    edited_text = read_document_text(args.edited)
    glossary = json.loads(Path(args.glossary).read_text(encoding="utf-8")) if args.glossary else None
    related_docs = [(Path(p).name, read_document_text(p)) for p in args.related]

    result = analyze(
        source_text,
        edited_text,
        glossary=glossary,
        related_docs=related_docs,
        edited_label=Path(args.edited).name,
    )

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(format_report(result))

    return 0 if result["hard_lock_passed"] else 2


if __name__ == "__main__":
    sys.exit(main())
