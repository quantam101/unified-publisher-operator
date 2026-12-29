# Offline book PDF verification

Implementation uses the existing pinned jsPDF 4.2.1 dependency. The maintained source is `tools/publisher-book/book-pdf.ts`; the scaffold copies it and the bundled font into the publisher feature. The production precache includes all compiled assets and the font license. No external font/image API or user data is involved.

## Local evidence (2026-12-29)
- Exact PR #2 predecessor: 4dfaf9d6ef3cfd5b552298fca2cdf56ad21bde60; all 19 tracked source blobs verified against GitHub.
- Locked npm install and Next.js static build including type checks successful (Node 24.24.0); candidate 29 cached assets. No new runtime package or subscription.
- Chromium 158 fresh independent contexts, offline before first PDF export, desktop 1440px and mobile 390/360px. Poppler independently extracted all text and verified order, per-page bounds, embedded Unicode font, title/creator, branding and page numbering.
- 1 page (3 lines), 6 pages (220 lines), 30 pages (1,200 lines), and 3 pages (24 wrapped paragraphs and 720-character token). No omitted characters or image-only manuscript. All preserved local save and Markdown; explicit unsupported-character errors; no external requests.
- All synthetic PDF pages rendered and visually sampled; not a production book or customer record. Existing editor does not yet reopen saved documents; browser eviction, Tauri, device-specific Android and screen-reader behavior were not verified.

## Scope
W3C PDF7 recommends actual text rather than images of text. Selectable text with Unicode mapping and reading order is independently tested here. Full tagged PDF, headings/bookmarks, language tagging, PDF/UA compliance and screen-reader usability require separate verification. The subset does not cover every script/emoji; a validation error advises Markdown rather than corrupting content. Normalization converts CRLF, expands tabs and composes NFC; exports preserve manuscript content, not arbitrary rich-text styling. No automatic publishing or external uploads.
