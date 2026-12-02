/**
 * Downloads pinned SIL OFL 1.1 webfont assets into widget/public/fonts/ for same-origin hosting.
 * Zero external dependencies; uses Node 22 built-in fetch/fs/path.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FONTS_DIR = path.resolve(__dirname, "..", "public", "fonts");

const CDNS = [
  "https://cdn.jsdelivr.net/npm",
  "https://unpkg.com",
];

async function fetchWithRetry(url, asBinary = false, attempts = 3) {
  let lastErr;
  for (let i = 0; i < attempts; i++) {
    try {
      const resp = await fetch(url);
      if (!resp.ok) throw new Error(`HTTP ${resp.status} for ${url}`);
      return asBinary ? Buffer.from(await resp.arrayBuffer()) : await resp.text();
    } catch (err) {
      lastErr = err;
      if (i + 1 < attempts) await new Promise((r) => setTimeout(r, 350 * (i + 1)));
    }
  }
  throw lastErr;
}

async function fetchPackageFile(pkgSpec, relPath, asBinary = false) {
  let lastErr;
  for (const base of CDNS) {
    try {
      return await fetchWithRetry(`${base}/${pkgSpec}/${relPath}`, asBinary, 3);
    } catch (err) {
      lastErr = err;
    }
  }
  throw lastErr;
}

function parseFontFaceBlocks(cssText) {
  const blocks = cssText.match(/@font-face\s*\{[^}]*\}/g) || [];
  return blocks;
}

function extractWoff2Urls(block) {
  const urls = [];
  const re = /url\(\s*['"]?([^'")\s]+\.woff2)['"]?\s*\)/g;
  let m;
  while ((m = re.exec(block)) !== null) urls.push(m[1]);
  return urls;
}

function stripNonWoff2Src(block, subdir) {
  return block.replace(/src\s*:[^;]+;/g, (srcLine) => {
    const urls = extractWoff2Urls(srcLine);
    if (!urls.length) return srcLine;
    const fmt = srcLine.includes("woff2-variations") ? "woff2-variations" : "woff2";
    const items = urls.map((u) => {
      const clean = u.replace(/^\.\//, "");
      const file = path.posix.basename(clean);
      return `url('/fonts/${subdir}/${file}') format('${fmt}')`;
    });
    return `src: ${items.join(", ")};`;
  });
}

function resolvePkgRelative(cssRelPath, assetRef) {
  const cleanRef = assetRef.replace(/^['"]|['"]$/g, "");
  const cssDir = path.posix.dirname(cssRelPath);
  return path.posix.normalize(cssDir === "." ? cleanRef : `${cssDir}/${cleanRef}`);
}

async function downloadQueued(tasks, concurrency = 20) {
  let idx = 0;
  let downloaded = 0;
  let skipped = 0;
  async function worker() {
    while (idx < tasks.length) {
      const cur = tasks[idx++];
      if (fs.existsSync(cur.dest) && fs.statSync(cur.dest).size > 0) {
        skipped++;
        continue;
      }
      const data = await fetchPackageFile(cur.pkgSpec, cur.pkgPath, true);
      if (!data || data.length === 0) throw new Error(`Empty download: ${cur.pkgSpec}/${cur.pkgPath}`);
      fs.mkdirSync(path.dirname(cur.dest), { recursive: true });
      fs.writeFileSync(cur.dest, data);
      downloaded++;
    }
  }
  await Promise.all(Array.from({ length: Math.min(concurrency, Math.max(tasks.length, 1)) }, worker));
  return { downloaded, skipped };
}

async function main() {
  fs.mkdirSync(FONTS_DIR, { recursive: true });
  const downloadTasks = [];
  const seenDest = new Set();

  function queueAsset(pkgSpec, pkgPath, subdir, filename) {
    const dest = path.join(FONTS_DIR, subdir, filename);
    if (!seenDest.has(dest)) {
      seenDest.add(dest);
      downloadTasks.push({ pkgSpec, pkgPath, dest });
    }
  }

  // 1. Latin Display & Monospace Variable Fonts
  const latinConfigs = [
    {
      pkgSpec: "@fontsource-variable/newsreader@5.3.0",
      cssRel: "opsz.css",
      targetFile: "newsreader-latin-opsz-normal.woff2",
    },
    {
      pkgSpec: "@fontsource-variable/jetbrains-mono@5.3.0",
      cssRel: "wght.css",
      targetFile: "jetbrains-mono-latin-wght-normal.woff2",
    },
  ];
  const latinCssParts = [];
  for (const cfg of latinConfigs) {
    const css = await fetchPackageFile(cfg.pkgSpec, cfg.cssRel, false);
    const blocks = parseFontFaceBlocks(css).filter((b) => b.includes(cfg.targetFile));
    if (!blocks.length) {
      throw new Error(`Could not find @font-face block for ${cfg.targetFile} in ${cfg.pkgSpec}/${cfg.cssRel}`);
    }
    for (const b of blocks) {
      for (const u of extractWoff2Urls(b)) {
        queueAsset(cfg.pkgSpec, resolvePkgRelative(cfg.cssRel, u), "latin", path.posix.basename(u));
      }
      latinCssParts.push(stripNonWoff2Src(b, "latin"));
    }
  }
  fs.writeFileSync(path.join(FONTS_DIR, "latin.css"), latinCssParts.join("\n\n") + "\n", "utf8");

  // 2. Per-locale CJK unicode-range slices
  const cjkLocales = [
    {
      outCss: "zh-cn.css",
      subdir: "zh-cn",
      sources: [
        { pkgSpec: "lxgw-wenkai-webfont@1.7.0", cssRel: "lxgwwenkai-bold.css" },
        { pkgSpec: "lxgw-wenkai-screen-webfont@1.7.0", cssRel: "lxgwwenkaigbscreen.css" },
      ],
    },
    {
      outCss: "zh-tw.css",
      subdir: "zh-tw",
      sources: [
        { pkgSpec: "lxgw-wenkai-tc-webfont@1.2.0", cssRel: "lxgwwenkaitc-bold.css" },
        { pkgSpec: "lxgw-wenkai-tc-webfont@1.2.0", cssRel: "lxgwwenkaitc-regular.css" },
      ],
    },
    {
      outCss: "ja.css",
      subdir: "ja",
      sources: [
        { pkgSpec: "@fontsource/klee-one@5.3.1", cssRel: "600.css" },
        { pkgSpec: "@fontsource/klee-one@5.3.1", cssRel: "400.css" },
      ],
    },
  ];

  for (const loc of cjkLocales) {
    const parts = [];
    for (const src of loc.sources) {
      const css = await fetchPackageFile(src.pkgSpec, src.cssRel, false);
      const blocks = parseFontFaceBlocks(css);
      if (!blocks.length) throw new Error(`No @font-face blocks found in ${src.pkgSpec}/${src.cssRel}`);
      for (const b of blocks) {
        const woff2Urls = extractWoff2Urls(b);
        if (!woff2Urls.length) continue;
        for (const u of woff2Urls) {
          queueAsset(src.pkgSpec, resolvePkgRelative(src.cssRel, u), loc.subdir, path.posix.basename(u));
        }
        parts.push(stripNonWoff2Src(b, loc.subdir));
      }
    }
    fs.writeFileSync(path.join(FONTS_DIR, loc.outCss), parts.join("\n\n") + "\n", "utf8");
  }

  console.log(`Downloading/verifying ${downloadTasks.length} woff2 font slices...`);
  const { downloaded, skipped } = await downloadQueued(downloadTasks, 20);

  // Verify every asset referenced in generated CSS exists and compute totals
  let totalFiles = 0;
  let totalBytes = 0;
  for (const cssName of ["latin.css", "zh-cn.css", "zh-tw.css", "ja.css"]) {
    const p = path.join(FONTS_DIR, cssName);
    const txt = fs.readFileSync(p, "utf8");
    totalFiles++;
    totalBytes += Buffer.byteLength(txt, "utf8");
    const refs = extractWoff2Urls(txt);
    for (const r of refs) {
      const localPath = path.join(FONTS_DIR, r.replace(/^\/fonts\//, ""));
      if (!fs.existsSync(localPath) || fs.statSync(localPath).size === 0) {
        throw new Error(`Missing or empty font file referenced by ${cssName}: ${r}`);
      }
    }
  }
  for (const task of downloadTasks) {
    totalFiles++;
    totalBytes += fs.statSync(task.dest).size;
  }

  console.log(
    `Fonts ready: ${totalFiles} files (${(totalBytes / (1024 * 1024)).toFixed(2)} MiB total), ` +
    `${downloaded} downloaded, ${skipped} cached.`
  );
}

main().catch((err) => {
  console.error("prepare-fonts failed:", err);
  process.exit(1);
});
