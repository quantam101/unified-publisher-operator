# Unified Publisher + Operator Platform

> **One offline program. Three deployment options. Zero network dependency.**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

## 🚀 One-Command Build

```bash
git clone https://github.com/quantam101/unified-publisher-operator.git
cd unified-publisher-operator
chmod +x tools/build_one_offline_program.sh
./tools/build_one_offline_program.sh --zip
```

**That's it.** Creates:
- ✅ Unified Publisher + Operator shell
- ✅ Offline LCC side-panel (pattern-based assistant)
- ✅ PWA (installable web app with service worker)
- ✅ Tauri scaffold (desktop wrapper)

---

## Philosophy

**Aligned with SOC Operator Training Platform principles**:
- ✅ **Offline-first** - No runtime network calls
- ✅ **Privacy-focused** - No telemetry, all data local
- ✅ **Deterministic** - Rule-based LCC engine, not opaque ML
- ✅ **One program** - Publisher + Operator unified, not separate apps

---

## Deployment Options

### 1. Web (Next.js)
```bash
cd publisher && npm ci && npm run dev
# Visit http://localhost:3000
```

### 2. PWA (Installable)
```bash
./tools/build_one_offline_program.sh --zip
python3 -m http.server 4173 --bind 127.0.0.1 --directory publisher/out
```
Open http://localhost:4173 online once and let the service worker finish installing
before disconnecting. The production worker preloads the app and its PDF export
files; there is no need to export a PDF online first. The development server on port 3000 does
not register the offline worker. Serve the **entire** `publisher/out` folder on
localhost or HTTPS, including the generated `sw.js` and `_next/static`.

To verify locally, run `cd publisher && npx playwright install chromium` once,
then `npm run test:offline`. Install Poppler utilities (`pdftotext`, `pdfinfo`, `pdffonts`) for the independent PDF checks. The test uses fresh browser sessions at three entry URLs and desktop/mobile widths, verifies first-use offline exports of 1-, 6-, and 30-page books and wrapped paragraphs, exact Unicode text extraction, page bounds and numbering, local save and Markdown export. Set `CHROMIUM_PATH` to use an existing Chromium executable.

**Book-quality PDF:** Export PDF creates selectable, searchable text with 12-point body typography, A4 pages, 48-point side margins, Already Here LLC headers, website footer and page totals. No canvas screenshots or online font requests. The bundled AH Book Sans font is a renamed subset of Noto Sans under SIL OFL 1.1 (license: `tools/publisher-book/FONT-LICENSE.txt`). It supports the included Latin, Greek, Cyrillic and common punctuation/currency characters; unsupported characters are reported rather than silently lost. Up to 250,000 characters and a 500-character title; Markdown remains available for larger or unsupported manuscripts. Plain-text formatting and line breaks, not full semantic book typesetting. Actual-text extraction follows [W3C PDF7](https://www.w3.org/WAI/WCAG22/Techniques/pdf/PDF7); this does not claim tagged PDF, PDF/UA or comprehensive accessibility conformance.

If you previously previewed the PWA on port 3000, open that origin’s DevTools →
Application → Service Workers, unregister the Publisher worker, and close old
tabs for that origin. Do not clear site data if you want to keep local drafts.

### 3. Desktop (Tauri)
```bash
# One-time: Install Rust + Tauri CLI
cargo install tauri-cli

# Run desktop app
cd apps/tauri && npm run dev
```

---

## Build Options

### Scaffold Only
```bash
./tools/build_one_offline_program.sh
```

Creates all components but doesn't install dependencies or build.

### Scaffold + Tooling
```bash
./tools/build_one_offline_program.sh --tooling
```

Adds ESLint, Prettier, Husky, lint-staged with pre-commit hooks.

### Scaffold + Build + Package
```bash
./tools/build_one_offline_program.sh --zip
```

Builds and creates `dist/publisher_operator_offline.zip`.

### Everything
```bash
./tools/build_one_offline_program.sh --tooling --zip
```

---

## Architecture

### Unified Shell
Single Next.js app with tab navigation:
- **Publisher** - Main content surface
- **Operator** - Embedded operator assistance
- **Changelog** - File-backed changelog viewer

### LCC Side-Panel
Always-visible offline assistant:
- Pattern-based responses (not LLM)
- Extensible rule system
- Local-only computation

### Components
```
publisher/
├── src/
│   ├── app/
│   │   ├── layout.tsx          # PWA integration
│   │   ├── page.tsx            # Unified shell entry
│   │   └── globals.css
│   └── features/
│       ├── publisher/ui/       # Publisher surface
│       ├── operator/ui/        # Operator surface
│       └── lcc/
│           ├── shell/          # Unified shell
│           ├── local/          # LCC engine
│           ├── ui/             # LCC side-panel
│           └── pwa/            # SW registration
└── public/
    ├── manifest.webmanifest
    ├── icon.svg
    ├── maskable-icon.svg
    ├── sw.js                   # Service worker
    └── changelog.json          # File-backed changelog

apps/tauri/                     # Desktop wrapper
├── package.json
└── src-tauri/
    ├── tauri.conf.json
    ├── Cargo.toml
    ├── build.rs
    └── src/main.rs
```

---

## LCC Engine

**Pattern-based offline assistant** in `features/lcc/local/lccEngine.ts`:

```typescript
const rules: Rule[] = [
  { match: /bug|error|fail/i, handler: debuggingFlow },
  { match: /checklist/i, handler: releaseChecklist },
  { match: /optimize|performance/i, handler: performanceReview },
  { match: /security|audit/i, handler: securityAudit }
];
```

**Extend** by adding rules:
```typescript
{
  match: /accessibility|a11y/i,
  handler: () => "Accessibility Checklist:\n- Semantic HTML\n- ARIA labels\n- Keyboard navigation\n- Color contrast\n- Screen reader testing"
}
```

---

## PWA Features

- ✅ **Installable** - Add to home screen
- ✅ **Offline** - Service worker precaches the production app and PDF assets
- ✅ **Real icons** - SVG with maskable variant
- ✅ **Auto-registration** - Client component in layout
- ✅ **Cache-first** - Fast offline access

**Service Worker Strategy**:
1. Install: Cache the versioned production asset manifest
2. Fetch: Cache-first for static, network fallback
3. Offline: Serve cached app shell

---

## Tauri Desktop

**Minimal Rust wrapper** for Publisher Next.js app:

```toml
[dependencies]
tauri = { version = "2", features = [] }
```

**Auto-launch**: Opens main window on app start (no splash, no manual trigger).

**Dev**: Points to localhost:3000 (Next dev server)  
**Build**: Uses `.next` static export

---

## Tooling (Optional)

Run with `--tooling` flag to add:
- **ESLint** - Next.js config
- **Prettier** - Format on save
- **Husky** - Git hooks
- **lint-staged** - Pre-commit formatting

**Auto-configured**:
- `npm run lint` - ESLint check
- `npm run format` - Prettier write
- `npm run format:check` - Prettier verify
- Pre-commit hook runs lint-staged

---

## Verification

### Check Structure
```bash
ls -la publisher/src/features/
# Should show: publisher/ operator/ lcc/

ls -la publisher/public/
# Should show: manifest.webmanifest icon.svg sw.js changelog.json

ls -la apps/tauri/src-tauri/
# Should show: Cargo.toml tauri.conf.json src/main.rs
```

### Test PWA
Use the production preview on port 4173 described above. Open DevTools →
Application → Service Workers and verify `sw.js` has taken control.

### Test Tauri
```bash
cd apps/tauri && npm run dev
# Desktop app should open automatically
```

---

## Privacy & Offline Guarantees

- ✅ **No network calls** during execution
- ✅ **No telemetry** or analytics
- ✅ **No API keys** required
- ✅ **All data local** (localStorage + file system)
- ✅ **Service worker** caches everything
- ✅ **Deterministic** LCC engine (rules, not ML)

---

## Extending the Platform

### Add New Operator Flow
1. Create component in `features/operator/ui/`
2. Wire into `OperatorRoot.tsx`
3. Add navigation if needed

### Add LCC Pattern
```typescript
// In features/lcc/local/lccEngine.ts
{
  match: /deploy|release|ship/i,
  handler: () =>
    "Deployment Checklist:\n" +
    "- Version bump\n" +
    "- Changelog updated\n" +
    "- Tests passing\n" +
    "- Build verified\n" +
    "- Smoke test complete\n" +
    "- Tag created\n" +
    "- Artifacts uploaded"
}
```

### Add Changelog Entry
```json
// In public/changelog.json
{
  "ts": "2026-01-05",
  "title": "New feature added",
  "detail": "Description of what changed"
}
```

---

## Companion Project

This platform complements the **[SOC Operator Training Platform](https://github.com/quantam101/soc-operator-training-platform)**:

| Platform | Purpose | Philosophy |
|----------|---------|-----------|
| **SOC Training** | Non-scoring operator development | Judgment under ambiguity |
| **Publisher/Operator** | Content + decision support | Offline-first assistance |

**Both**:
- Offline-first
- Privacy-focused
- Deterministic
- No telemetry
- One-command setup

---

## Contributing

Contributions welcome! Focus areas:
- New LCC patterns
- Operator workflow templates
- Publisher features
- Documentation improvements

---

## License

MIT License

---

**Zero network dependency. Complete privacy. Single offline program.**
