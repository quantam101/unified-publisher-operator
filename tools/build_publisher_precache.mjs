import { createHash } from "node:crypto";
import { readdir, readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

const out = fileURLToPath(new URL("../publisher/out/", import.meta.url));
const core = ["/", "/manifest.webmanifest", "/icon.svg", "/maskable-icon.svg", "/changelog.json", "/book-font-license.txt"];

async function assets(relative) {
  const entries = await readdir(join(out, relative), { withFileTypes: true });
  const groups = await Promise.all(entries.map(async (entry) => {
    const path = relative + "/" + entry.name;
    if (entry.isDirectory()) return assets(path);
    return entry.isFile() && !entry.name.endsWith(".map") ? ["/" + path] : [];
  }));
  return groups.flat();
}

const staticFiles = (await assets("_next/static")).sort();
if (!staticFiles.some((file) => file.endsWith(".js"))) {
  throw new Error("Offline release is missing its compiled JavaScript.");
}
const files = core.concat(staticFiles);
const worker = await readFile(join(out, "sw.js"), "utf8");
const placeholder = "/* OFFLINE_MANIFEST */ null";
if (worker.split(placeholder).length !== 2) throw new Error("Missing offline worker manifest marker.");

const hash = createHash("sha256").update(worker);
for (const file of files) {
  const content = await readFile(join(out, file === "/" ? "index.html" : file.slice(1)));
  hash.update(file).update("\0").update(String(content.length)).update("\0").update(content);
}
const cacheName = "publisher-precache-" + hash.digest("hex").slice(0, 24);
await writeFile(join(out, "sw.js"), worker.replace(placeholder, JSON.stringify({ cacheName, files })));
console.log("Offline app: " + files.length + " files in " + cacheName);
