# On-demand multilingual publishing

A local, source-versioned localization workflow for text-selectable designed PDFs. The request is language-agnostic; translation and cultural adaptation are editorial tasks, not silently simulated. No private API key or paid service is required to use the extractor/validator/renderer.

## Workflow
1. Preserve the canonical authorized source PDF, including its revision. Run:
   ```sh
   python tools/localization/localize_pdf.py request source.pdf request.json --locale es-419 --audience "children aged 7–10 and families" --region "Latin America / US Spanish"
   ```
2. Research locale-specific vocabulary, age/reading level, cultural references, regional regulations and units if applicable. Obtain a complete translated edition JSON from an authorized translator, including a source hash, locale, title and exactly one ordered `{"id":"…","text":"…"}` object per segment in `translations`. Never use machine translation alone as native or specialist approval. Preserve proper names, instructions, numbers, diagram relationships, warnings and facts; separately approve substantive changes.
3. Use fonts with actual glyph support, and render:
   ```sh
   python tools/localization/localize_pdf.py render source.pdf edition.json localized.pdf --regular /path/to/regular.ttf --bold /path/to/bold.ttf --audit localization-audit.json
   ```
   The engine checks the source digest, IDs/order, signed numeric tokens (decimal loss, signs and token-boundary changes fail; ambiguous grouping requires editorial review), placeholders, required glyphs, page count, recovered output text and fitting. Ordinary Spanish/Portuguese “todo” is not an untranslated marker; explicit TODO markers still fail. It rejects intersecting replacement line bounds between separate segments. Output paths may not alias the canonical source, edition JSON, font files or one another (canonical paths and existing hardlinks are checked; output symlinks are rejected). PDF and audit are both staged beside their destinations before promotion; each rename is atomic and a handled promotion failure restores the prior artifacts. Multi-file crash atomicity is not claimed. A rejected candidate preserves the prior PDF, including on text recovery failure. Signed numeric tokens also preserve percentages, per-mille signs and fraction/ratio delimiters; unsupported or ambiguous notation requires review. Text replacements are transparent; source artwork is retained. For non-centered or unusually shaped layouts, a qualified layout editor may specify `max_width`, `center_x`, `baseline_shift` and intentional line breaks per row. Review every page; shrinking below 80% of original type size rejects the edition.
4. Native/qualified reviewer compares every segment with the canonical source and reviews fluency, cultural appropriateness, audience fit, terminology, completeness, numbers, and actionable instructions. For medical/legal/financial/safety content, require a relevant specialist review. Inspect the final cover, illustration labels, right-to-left flow where relevant, page breaks, accessibility, font embedding and mobile/print output. Approve only when both linguistic and visual checks pass. Keep source hash, edition JSON, review evidence, release number and final PDF hashes.
5. Offer an on-demand edition in the reader's requested locale; retain approved translations in a versioned catalog so repeat requests can reuse the exact verified edition. Re-review if source content changes. Never describe a draft as an approved translation.

## Limits and privacy
The current direct PDF renderer is validated for the Spanish pilot and simple left-to-right text with covered fonts. It explicitly rejects known complex shaping scripts instead of shipping unreadable Hindi, Arabic, etc. A separate shaped-text renderer must pass extraction and visual quality before complex-script editions can be approved; accepting a locale request is not proof of export support. Non-centered PDF layouts require explicit per-segment geometry. Scan/image-only PDFs require OCR and human verification before use. No network requests, automatic translation service, public intake, delivery or publishing are performed by this tool. Translation quality cannot be measured solely by segment counts. The engine outputs EDITORIAL_REVIEW_REQUIRED rather than asserting native fluency. Retain publisher approval and source rights. Do not include private manuscripts in a public repository.

## Tests
Python 3.12, PyMuPDF 1.26.6, DejaVu fonts (Ubuntu package fonts-dejavu-core).
```sh
python -m pip install -r tools/localization/requirements.txt
cd tools/localization
python -m unittest -v test_localize_pdf.py
```
