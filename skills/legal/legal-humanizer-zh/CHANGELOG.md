# Changelog

## v2.0.1 (2026)

- Renamed skill slug from `prc-legal-deai` to `legal-humanizer-zh` (`skills/legal/legal-humanizer-zh/`) for clearer discovery and CLI installation.

## v2.0.0 (2026)

- Initial public release in `agent-skills-hub` under `skills/legal/prc-legal-deai/` (now `skills/legal/legal-humanizer-zh/`).
- Pure language-and-style layer de-AI workflow tailored for Mainland China civil & commercial practice (modeled on Red Circle transactional/regulatory teams and top commercial litigation teams).
- Added 8-category / 28-item PRC legal AI-slop catalog, 16 doctrinal term-pair semantic drift guardrails, Client Email & tabular pleading rules, and 5 synthetic Red Circle benchmark voice samples.
- Added `scripts/verify_fact_law_lock.py` supporting `.txt`/`.md`/`.docx` hard locks (statutes, clauses, case numbers, dates, Arabic & uppercase RMB, percentages, evidence IDs, PRC full entity names, defined short terms, glossary rules, cross-document consistency, and structural isomorphism warnings).
- Added `scripts/docx_track_changes.py` for native OOXML Word Track Changes (`<w:ins>` / `<w:del>`) output with automatic hard-lock gate protection.
