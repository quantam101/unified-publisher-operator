import assert from "node:assert/strict";
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { extname, join } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(new URL("../publisher/package.json", import.meta.url));
const { chromium } = require("playwright");
const out = fileURLToPath(new URL("../publisher/out/", import.meta.url));
const mime = {
  ".html": "text/html", ".js": "text/javascript", ".css": "text/css",
  ".json": "application/json", ".svg": "image/svg+xml",
  ".webmanifest": "application/manifest+json", ".woff2": "font/woff2"
};
const server = createServer(async (req, res) => {
  const path = new URL(req.url, "http://127.0.0.1").pathname;
  const file = join(out, path === "/" ? "index.html" : path.slice(1));
  try {
    const data = await readFile(file);
    res.writeHead(200, { "Content-Type": mime[extname(file)] || "application/octet-stream", "Cache-Control": "no-store" });
    res.end(data);
  } catch {
    res.writeHead(404).end();
  }
});
await new Promise((resolve, reject) => {
  server.once("error", reject);
  server.listen(0, "127.0.0.1", resolve);
});
const base = "http://127.0.0.1:" + server.address().port;

let browser;
try {
  const opts = process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {};
  browser = await chromium.launch(opts);
  for (const entry of ["/", "/index.html", "/?source=bookmark"]) {
    const context = await browser.newContext({ acceptDownloads: true });
    try {
      const page = await context.newPage();
      await page.goto(base + entry);
      await page.waitForFunction(() => !!navigator.serviceWorker.controller);
      await context.setOffline(true);
      await page.reload();
      const title = page.getByRole("textbox").nth(0);
      const body = page.getByRole("textbox").nth(1);
      await title.fill("Offline Publisher proof");
      await body.fill("First offline export from a fresh session.");
      const pdf = page.getByRole("button", { name: "Export PDF", exact: true });
      const [download] = await Promise.all([page.waitForEvent("download", { timeout: 10000 }), pdf.click()]);
      assert.equal(download.suggestedFilename(), "Offline Publisher proof.pdf");
      const bytes = await readFile(await download.path());
      assert.match(bytes.subarray(0, 8).toString(), /^%PDF-/);
      assert.match(bytes.toString("latin1"), /\/Subtype \/Image/);
      assert.ok(bytes.length > 2000);
      await page.getByRole("button", { name: "Save Local", exact: true }).click();
      await page.getByText("Local Docs: 1", { exact: true }).waitFor();
      await page.reload();
      await page.getByText("Local Docs: 1", { exact: true }).waitFor();
      const [markdown] = await Promise.all([
        page.waitForEvent("download", { timeout: 10000 }),
        page.getByRole("button", { name: "Export MD", exact: true }).click()
      ]);
      assert.match(await readFile(await markdown.path(), "utf8"), /^# Untitled/);
      console.log(entry + ": offline reload, first PDF export (" + bytes.length + " bytes), local save and Markdown export passed.");
    } finally {
      await context.close();
    }
  }
} finally {
  if (browser) await browser.close();
  await new Promise((resolve) => server.close(resolve));
}
