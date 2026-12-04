# Legal Humanizer ZH

**中国大陆民商事法律文书去AI味与红圈所文风润色**

| Field / 字段 | Value / 内容 |
| --- | --- |
| Category / 分类 | Legal · 法律工作流 |
| Status / 状态 | Active · 当前有效 |
| Path / 路径 | `skills/legal/legal-humanizer-zh/` |
| Main instruction / 主指令 | [`SKILL.md`](./SKILL.md) |
| Layer / 作用层级 | Language & Style Layer Only · 纯语言与文书呈现层 |
| Version / 版本 | `v2.0.0` |

---

## English

### TL;DR

A **language-layer-only** polishing skill for Mainland China civil and commercial legal documents. It removes AI writing tells ("去AI味")—empty macro framing, moralizing adjectives, internet buzzwords, mechanical 3×3 headings, translationese long modifiers, and Markdown bullet clutter—and calibrates prose to restrained **PRC Red Circle & top commercial dispute resolution** standards, while enforcing a **deterministic code lock** so case facts, party names, dates, amounts, and statutory/case citations remain untouched.

### What it does

- Calibrates register across **work product × audience**: Legal Memos, Legal Opinions, DD Reports, Client Emails, Pleadings (including tabular/element-based complaints), Litigation/Arbitration Submissions (`代理词`), Lawyer Letters, and Contract Markup Notes
- Strips 28 cataloged PRC legal AI-slop patterns without over-colloquializing legitimate PRC legal terminology (`系`, `鉴于`, `据此`, `综上`, `截至……之日`, `存在合规瑕疵`)
- Prevents silent doctrinal or epistemic drift across 16 high-risk legal term pairs (`应当/可以`, `无效/可撤销`, `解除/终止`, `连带/补充`, `定金/订金`, etc.)
- Provides `scripts/verify_fact_law_lock.py` (Python 3 stdlib, supports `.txt`/`.md`/`.docx`) to verify zero unintended diffs in statutes, clauses, case numbers, dates, Arabic & uppercase RMB amounts, evidence IDs, PRC entity full names, defined short terms, glossaries, and cross-document consistency
- Provides `scripts/docx_track_changes.py` to output native Word OOXML **Track Changes (`<w:ins>` / `<w:del>`)** `.docx` files for partner/client review, gated by automatic lock verification

### Recommended inputs

Draft Chinese civil/commercial legal text (`.md`, `.txt`, `.docx`, or pasted text), optional target firm/practice sub-style (e.g., transactional PE memo vs. appellate commercial brief), optional `glossary.json` or related project/case files, and optional desensitized personal writing samples.

### Guardrails

Strictly **language and style layer only**—not licensed legal advice, statutory research, or factual investigation. Never fabricates, deletes, or silently "fixes" statutes, case numbers, dates, amounts, or party names; suspected substantive defects in the source draft are left unchanged in the body and listed separately under `【待律师核查提示（正文未改动）】`.

### Privacy

Runs locally on user-supplied drafts. Published examples contain **only synthetic desensitized text** and zero client data or private host paths.

---

## 中文

### 一句话介绍

在**绝对不改动案件事实、主体全称、日期金额、证据编号及法律条文/案号**的前提下，去除中文民商事法律文书中的“AI 味”，将其润色为中国大陆**红圈所与一线商事争议解决律师**克制、精准、结论前置的执业文风，并支持代码级硬锁核验与 Word 原生修订留痕（Track Changes）输出。

### 适用场景

- 商事诉讼/仲裁文书去 AI 味：民事起诉状、要素式诉状/答辩状、二审与再审代理词、仲裁意见书  
- 非诉与常法交付物润色：法律备忘录（Legal Memo）、法律意见书、法律尽职调查报告（DD Report）、致客户法总正式法律邮件（Client Email）、律师函、合同修订批注  
- 同一案件或并购项目下多份关联文书的简称与口径一致性核查  
- 将润色前后的文书导出为带 Word 原生红蓝修订留痕（Track Changes）的 `.docx` 供合伙人审阅  

### 建议输入

待润色的法律文书初稿（粘贴文本或本地 `.txt` / `.md` / `.docx`）；可选指定目标微风格（如金杜合规风、君合学院实务风、方达高效 PE 风、中伦务实商事风、天同商事诉讼风）、项目简称词表 `glossary.json` 或个人脱敏标杆样本。

### 风险边界

- **纯语言与呈现层工具**：不提供执业律师法律意见，不替代现行法检索、类案核验或事实调查  
- **事实与法条零篡改**：严禁增删、推断或静默修改主体工商全称、大小写金额、日期、计算公式、证据号、法条条号及案号；发现原稿疑似引用废止法条或前后矛盾时，正文保持原样，仅在正文外单独提示 `[待律师核查]`  
- **防意思漂移**：严禁静默互换 `应当/可以`、`无效/可撤销`、`解除/终止`、`连带责任/补充责任`、`定金/订金` 等不同法律效果概念，严禁删去执业前提限定语  
- 请勿将真实客户涉密材料提交至公开代码仓库  

### 使用示例

```text
请加载 skills/legal/legal-humanizer-zh/SKILL.md，按红圈所商事诉讼代理词风格帮我将这份代理词初稿去AI味：
严禁改动任何案件事实、主体全称、金额日期、证据编号与法条案号；完成后运行 verify_fact_law_lock.py 核验，并导出带 Word 修订留痕的 .docx。
```

---

## Files / 文件

| File | Role / 作用 |
| --- | --- |
| [`SKILL.md`](./SKILL.md) | Main agent instruction / 主指令与四步工作流 |
| [`references/red-circle-style-guide.md`](./references/red-circle-style-guide.md) | Work-product × audience register matrix & formatting / 红圈所语域矩阵与排版规范 |
| [`references/special-formats-and-multidoc.md`](./references/special-formats-and-multidoc.md) | Client emails, tabular pleadings & multi-doc consistency / 对客邮件、要素式诉状与多文书一致性 |
| [`references/ai-slop-catalog.md`](./references/ai-slop-catalog.md) | 28 PRC legal AI-slop patterns & boundaries / 8大类28项AI味破绽与保留边界 |
| [`references/fact-statute-lock-redlines.md`](./references/fact-statute-lock-redlines.md) | Immutable locks & 16 doctrinal term pairs / 绝对锁定表与16组高危易错术语红线 |
| [`examples/red-circle-voice-samples.md`](./examples/red-circle-voice-samples.md) | 5 synthetic Red Circle voice benchmarks / 5类高频文书脱敏标杆样本 |
| [`scripts/verify_fact_law_lock.py`](./scripts/verify_fact_law_lock.py) | Stdlib fact/statute/entity/structure lock verifier / 零依赖事实法条主体与同构度核验脚本 |
| [`scripts/docx_track_changes.py`](./scripts/docx_track_changes.py) | Native OOXML Word Track Changes generator / Word 原生修订留痕生成脚本 |
| [`agents/openai.yaml`](./agents/openai.yaml) | Optional OpenAI/Codex UI metadata / 可选宿主界面元数据 |
| [`CHANGELOG.md`](./CHANGELOG.md) | Version notes / 变更记录 |

## License / 许可

Released under this repository’s [MIT License](../../../LICENSE).  
遵循本仓库 [MIT 许可证](../../../LICENSE)。
