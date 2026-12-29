import assert from "node:assert/strict";
import { createServer } from "node:http";
import { readFile, mkdir, copyFile, mkdtemp, rm } from "node:fs/promises";
import { spawnSync } from "node:child_process";
import { createRequire } from "node:module";
import { extname, join } from "node:path";
import { tmpdir } from "node:os";
import { fileURLToPath } from "node:url";

const require = createRequire(new URL("../publisher/package.json", import.meta.url));
const { chromium } = require("playwright");
const out = fileURLToPath(new URL("../publisher/out/", import.meta.url));
const mime = {
  ".html": "text/html", ".js": "text/javascript", ".css": "text/css",
  ".json": "application/json", ".svg": "image/svg+xml",
  ".webmanifest": "application/manifest+json", ".woff2": "font/woff2",
  ".txt": "text/plain"
};
const server = createServer(async (req, res) => {
  const path = new URL(req.url, "http://127.0.0.1").pathname;
  if (path.split("/").includes("..")) { res.writeHead(400).end(); return; }
  const file = join(out, path === "/" ? "index.html" : path.slice(1));
  try {
    const data = await readFile(file);
    res.writeHead(200, { "Content-Type": mime[extname(file)] || "application/octet-stream", "Cache-Control": "no-store" });
    res.end(data);
  } catch {
    res.writeHead(404).end();
  }
});
await new Promise((resolve, reject) => { server.once("error", reject); server.listen(0, "127.0.0.1", resolve); });
const base = "http://127.0.0.1:" + server.address().port;
const output = process.env.PDF_TEST_OUTPUT;
if (output) await mkdir(output, { recursive: true });
const temp = await mkdtemp(join(tmpdir(), "ah-book-test-"));

function command(exe, args) {
  const r = spawnSync(exe, args, { encoding: "utf8", maxBuffer: 40 * 1024 * 1024 });
  assert.equal(r.status, 0, exe + ": " + (r.stderr || r.error || "unknown error"));
  return r.stdout;
}
function verifyBook(file, title, lines, expectedMin, expectedMax, wrapped = false) {
  const text = command("pdftotext", ["-raw", file, "-"]);
  const pages = text.split("\f").filter(p => p.trim());
  assert.ok(pages.length >= expectedMin && pages.length <= expectedMax, "Unexpected page count: " + pages.length);
  let all = [];
  for (const [i, page] of pages.entries()) {
    const content = page.split("\n").map(x => x.trim()).filter(Boolean);
    assert.equal(content.shift(), "ALREADY HERE LLC PUBLISHING");
    assert.equal(content.pop(), "alreadyherellc.com Page " + (i + 1) + " of " + pages.length);
    all.push(...content);
  }
  assert.equal(all.shift(), title);
  if (wrapped) {
    const compact = parts => parts.join("").replace(/\s+/g, "");
    assert.equal(compact(all), compact(lines), "Wrapped paragraphs/tokens must extract without missing characters");
  } else {
    assert.deepEqual(all, lines, "Every manuscript line must extract in order without omissions");
  }
  const info = command("pdfinfo", [file]);
  assert.match(info, /^Title:\s+Offline Publisher /m);
  assert.match(info, /^Creator:\s+Already Here LLC \| Unified Publisher/m);
  const bbox = command("pdftotext", ["-bbox", file, "-"]);
  const words = [...bbox.matchAll(/<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)"/g)];
  assert.ok(words.length > lines.length);
  for (const item of words) {
    const [x1,y1,x2,y2] = item.slice(1).map(Number);
    assert.ok(x1 >= 47 && x2 <= 548 && y1 >= 30 && y2 <= 811,
      "Text outside print bounds: " + item[0]);
  }
  const fonts = command("pdffonts", [file]);
  assert.match(fonts, /yes\s+(?:yes|no)\s+yes/, "Expected embedded font with Unicode mapping");
  return pages.length;
}
const cases = [
  { entry: "/", name: "short", count: 3, min: 1, max: 1, viewport: { width: 1440, height: 900 } },
  { entry: "/index.html", name: "medium", count: 220, min: 5, max: 7, viewport: { width: 390, height: 844 } },
  { entry: "/?source=bookmark", name: "long", count: 1200, min: 28, max: 33, viewport: { width: 360, height: 800 } },
  { entry: "/", name: "wrapped", count: 24, min: 3, max: 8, wrapped: true, viewport: { width: 390, height: 844 } }
];
let browser;
try {
  const opts = process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH, args: ["--no-sandbox"] } : {};
  browser = await chromium.launch(opts);
  for (const c of cases) {
    const context = await browser.newContext({ acceptDownloads: true, viewport: c.viewport });
    try {
      const page = await context.newPage();
      const external = [];
      page.on("request", req => { if (!req.url().startsWith(base + "/") && !req.url().startsWith("blob:") && !req.url().startsWith("data:")) external.push(req.url()); });
      await page.goto(base + c.entry);
      await page.waitForFunction(() => !!navigator.serviceWorker.controller);
      await context.setOffline(true);
      await page.reload();
      const title = "Offline Publisher " + c.name;
      const lines = Array.from({ length: c.count }, (_, i) => {
        const label = "Entry " + String(i + 1).padStart(4, "0") + " — Café, naïve, €5; Ελληνικά; Привет.";
        return c.wrapped ? label + " Practical field operations and reliable documentation. ".repeat(4).trimEnd() : label;
      });
      if (c.wrapped) lines.push("UNBROKEN" + "abcdef0123456789".repeat(45) + "ENDTOKEN");
      await page.getByRole("textbox", { name: "Book title" }).fill(title);
      await page.getByRole("textbox", { name: "Book manuscript" }).fill(lines.join("\n"));
      const pdfButton = page.getByRole("button", { name: "Export PDF", exact: true });
      const [download] = await Promise.all([page.waitForEvent("download", { timeout: 60000 }), pdfButton.click()]);
      assert.equal(download.suggestedFilename(), title + ".pdf");
      const file = join(temp, c.name + ".pdf");
      await copyFile(await download.path(), file);
      const bytes = await readFile(file);
      assert.match(bytes.subarray(0, 8).toString(), /^%PDF-/);
      assert.doesNotMatch(bytes.toString("latin1"), /\/Subtype \/Image/, "Manuscript must not be a screenshot");
      const pages = verifyBook(file, title, lines, c.min, c.max, c.wrapped);
      if (output) await copyFile(file, join(output, c.name + ".pdf"));
      await page.getByRole("button", { name: "Save Local", exact: true }).click();
      await page.getByText("Local Docs: 1", { exact: true }).waitFor();
      await page.reload();
      await page.getByText("Local Docs: 1", { exact: true }).waitFor();
      const [markdown] = await Promise.all([
        page.waitForEvent("download", { timeout: 10000 }),
        page.getByRole("button", { name: "Export MD", exact: true }).click()
      ]);
      assert.match(await readFile(await markdown.path(), "utf8"), /^# Untitled/);
      await page.getByRole("textbox", { name: "Book manuscript" }).fill("Unsupported emoji 😀");
      await pdfButton.click();
      await page.getByRole("alert").filter({ hasText: "U+1F600" }).waitFor();
      assert.deepEqual(external, [], "No external requests allowed");
      console.log(c.name + " " + c.viewport.width + "px: " + pages + " pages, " + bytes.length +
        " bytes, all " + lines.length + " lines searchable in order, page geometry, metadata/font, offline save/Markdown and explicit unsupported-character rejection passed.");
    } finally { await context.close(); }
  }
} finally {
  if (browser) await browser.close();
  await new Promise(resolve => server.close(resolve));
  await rm(temp, { recursive: true, force: true });
}
