import type { jsPDF as PdfDocument } from "jspdf";

const MARGIN = 48;
const CONTENT_TOP = 90;
const BODY_SIZE = 12;
const BODY_LEADING = 17;
const TITLE_SIZE = 25;
const TITLE_LEADING = 34;
const FONT = "AHBookSans";
const MAX_CHARS = 250_000;

function clean(text: string) {
  return text.normalize("NFC").replace(/\r\n?/g, "\n").replace(/\t/g, "    ");
}

export function pdfFilename(title: string) {
  const safe = title.replace(/[<>:"/\\|?*\u0000-\u001f]/g, "_").trim()
    .replace(/[. ]+$/g, "").slice(0, 120);
  return (safe || "Untitled") + ".pdf";
}

function validateText(title: string, body: string, ranges: readonly (readonly [number, number])[]) {
  if (title.length > 500 || title.length + body.length > MAX_CHARS) {
    throw new Error("Book exceeds the 250,000-character export limit or 500-character title limit. Split into volumes or export Markdown.");
  }
  for (const char of title + "\n" + body) {
    const cp = char.codePointAt(0)!;
    if (char === "\n") continue;
    if (!ranges.some(([start, end]) => start <= cp && cp <= end)) {
      throw new Error("PDF font does not support character U+" + cp.toString(16).toUpperCase() +
        ". Export Markdown to preserve the original text, or replace the character before PDF export.");
    }
  }
}

function linesFor(pdf: PdfDocument, text: string, width: number): string[] {
  if (!text) return [""];
  // jsPDF uses the embedded font's metrics; verify the resulting lines fit.
  const lines: string[] = pdf.splitTextToSize(text, width);
  const wrapped: string[] = [];
  for (const line of lines) {
    if (pdf.getTextWidth(line) <= width + 0.01) {
      wrapped.push(line);
      continue;
    }
    // A very long unbroken token must not escape the printable bounds.
    let part = "";
    for (const ch of line) {
      if (part && pdf.getTextWidth(part + ch) > width) {
        wrapped.push(part);
        part = ch;
      } else {
        part += ch;
      }
    }
    if (part) wrapped.push(part);
  }
  return wrapped;
}

/** Generates actual selectable text, not a screenshot of the preview. */
export async function createBookPdf(input: { title: string; body: string }) {
  const title = clean(input.title.trim() || "Untitled").replace(/\n/g, " ");
  const body = clean(input.body);
  const [{ jsPDF }, { FONT_BASE64, FONT_RANGES }] = await Promise.all([
    import("jspdf"), import("./book-font")
  ]);
  validateText(title, body, FONT_RANGES);
  const pdf = new jsPDF({ unit: "pt", format: "a4", compress: true, putOnlyUsedFonts: true });
  pdf.addFileToVFS("AHBookSans-Regular.ttf", FONT_BASE64);
  pdf.addFont("AHBookSans-Regular.ttf", FONT, "normal");
  pdf.setFont(FONT, "normal");
  pdf.setProperties({ title, creator: "Already Here LLC | Unified Publisher", subject: "Offline publisher book" });
  pdf.setDisplayMode("fullwidth", "continuous");
  const pageW = pdf.internal.pageSize.getWidth();
  const pageH = pdf.internal.pageSize.getHeight();
  const contentWidth = pageW - 2 * MARGIN;
  const contentBottom = pageH - 67;
  let y = CONTENT_TOP;

  function ink(size: number, color: [number, number, number]) {
    pdf.setFont(FONT, "normal");
    pdf.setFontSize(size);
    pdf.setTextColor(...color);
  }
  function header() {
    ink(11, [22, 55, 76]);
    pdf.text("ALREADY HERE LLC", MARGIN, MARGIN);
    ink(9, [53, 77, 91]);
    pdf.text("PUBLISHING", pageW - MARGIN, MARGIN, { align: "right" });
    pdf.setDrawColor(30, 99, 117);
    pdf.setLineWidth(1.2);
    pdf.line(MARGIN, MARGIN + 12, pageW - MARGIN, MARGIN + 12);
  }
  function nextPage() {
    pdf.addPage();
    header();
    y = CONTENT_TOP;
  }
  function writeLine(line: string, size: number, leading: number, color: [number, number, number]) {
    if (y + 4 > contentBottom) nextPage();
    ink(size, color);
    if (line) pdf.text(line, MARGIN, y);
    y += leading;
  }

  header();
  ink(TITLE_SIZE, [17, 44, 61]);
  const titleLines = linesFor(pdf, title, contentWidth);
  for (const line of titleLines) writeLine(line, TITLE_SIZE, TITLE_LEADING, [17, 44, 61]);
  y += 15;
  for (const paragraph of body.split("\n")) {
    ink(BODY_SIZE, [24, 29, 35]);
    for (const line of linesFor(pdf, paragraph, contentWidth)) {
      writeLine(line, BODY_SIZE, BODY_LEADING, [24, 29, 35]);
    }
  }

  const pages = pdf.getNumberOfPages();
  for (let page = 1; page <= pages; page++) {
    pdf.setPage(page);
    pdf.setLineWidth(0.6);
    pdf.setDrawColor(183, 198, 204);
    pdf.line(MARGIN, pageH - 53, pageW - MARGIN, pageH - 53);
    ink(9, [53, 77, 91]);
    pdf.text("alreadyherellc.com", MARGIN, pageH - 37);
    pdf.text("Page " + page + " of " + pages, pageW - MARGIN, pageH - 37, { align: "right" });
  }
  return pdf;
}

export async function exportBookPdf(title: string, body: string) {
  const pdf = await createBookPdf({ title, body });
  pdf.save(pdfFilename(title));
}
