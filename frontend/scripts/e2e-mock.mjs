// Browser smoke test of the full UI against the mock backend (no API keys).
//
// Prereqs (three terminals):
//   cd backend && .venv/bin/python -m scripts.mock_server                       # :8100
//   cd frontend && NEXT_PUBLIC_API_BASE_URL=http://localhost:8100 NEXT_PUBLIC_STREAM_IDLE_TIMEOUT_S=5 \
//     BLOB_READ_WRITE_TOKEN=vercel_blob_rw_mockstore_secretvalue npx next dev -p 3100
//   cd frontend && E2E_FILES_DIR=/path/with/sample/files node scripts/e2e-mock.mjs
//
// Uses playwright-core with the locally installed Google Chrome. The browser's
// direct upload to Vercel Blob is intercepted and forwarded to the mock
// backend's /__mock/blob route; everything else is the real app.
//
// Optional: E2E_API_REDIRECT="http://localhost:8100=http://localhost:8110" sends the app's API calls
// to another mock (useful when reusing a dev server built against a different API port).

import { mkdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

const APP = process.env.E2E_APP_URL ?? "http://localhost:3100";
const MOCK = process.env.E2E_MOCK_API ?? "http://localhost:8100";
const FILES = process.env.E2E_FILES_DIR;
const OUT = process.env.E2E_OUT_DIR ?? path.resolve("e2e-output");
if (!FILES) throw new Error("Set E2E_FILES_DIR to a folder with report.pdf, sales.xlsx, invoice.png, fake.pdf, notes.txt");
mkdirSync(OUT, { recursive: true });

const [REDIRECT_FROM, REDIRECT_TO] = (process.env.E2E_API_REDIRECT ?? "").split("=");
const CORS = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" };
const results = [];
const check = (name, ok, extra = "") => {
  results.push({ name, ok });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${extra ? `  (${extra})` : ""}`);
};

async function newPage(browser, viewport) {
  const context = await browser.newContext({ viewport });
  const page = await context.newPage();
  if (REDIRECT_FROM && REDIRECT_TO) {
    await page.route(`${REDIRECT_FROM}/**`, (route) => route.continue({ url: route.request().url().replace(REDIRECT_FROM, REDIRECT_TO) }));
  }
  await page.route("https://vercel.com/api/blob/**", async (route) => {
    const req = route.request();
    if (req.method() === "OPTIONS") return route.fulfill({ status: 204, headers: CORS });
    const pathname = new URL(req.url()).searchParams.get("pathname");
    // Chromium does not expose File-backed request bodies to interception, so
    // read the same file from disk (the test chose it, the name is preserved).
    const body = req.postDataBuffer() ?? readFileSync(path.join(FILES, path.basename(pathname)));
    const res = await fetch(`${MOCK}/__mock/blob?pathname=${encodeURIComponent(pathname)}`, {
      method: "POST",
      body,
      headers: { "x-content-type": req.headers()["x-content-type"] ?? "application/octet-stream" },
    });
    await route.fulfill({ status: 200, headers: { ...CORS, "content-type": "application/json" }, body: await res.text() });
  });
  return page;
}

async function uploadAndWait(page, file) {
  await page.goto(APP);
  await page.locator('input[type="file"]').setInputFiles(path.join(FILES, file));
  await page.getByText("Ready. Ask anything").waitFor({ timeout: 30_000 });
}

async function ask(page, question) {
  const before = await page.getByLabel("Good answer").count();
  await page.getByLabel("Ask a question about the document").fill(question);
  await page.keyboard.press("Enter");
  await page.getByLabel("Good answer").nth(before).waitFor({ timeout: 30_000 });
  return page.locator("article").last();
}

const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  // 1. PDF: upload with progress, streamed answer, citation drawer, feedback.
  {
    const page = await newPage(browser, { width: 1280, height: 860 });
    await page.goto(APP);
    check("empty state shows upload panel", await page.getByText("Drop a file here").isVisible());
    await page.locator('input[type="file"]').setInputFiles(path.join(FILES, "report.pdf"));
    const sawProgress = await page.getByRole("progressbar").waitFor({ timeout: 10_000 }).then(() => true, () => false);
    check("ingestion progress is shown", sawProgress);
    await page.getByText("Ready. Ask anything").waitFor({ timeout: 30_000 });
    check("document becomes ready", true);
    const answer = await ask(page, "How much did revenue grow in 2025?");
    const text = await answer.innerText();
    check("answer streamed and rendered", text.includes("Mock answer"), text.slice(0, 80));
    check("agent steps were reported", (await page.getByRole("button", { name: "Show steps" }).count()) > 0);
    const graph = page.getByRole("complementary", { name: "Agent orchestration" });
    check("orchestration graph is open beside the chat on desktop", await graph.isVisible());
    const nodeStatus = async (id) => graph.locator(`[data-node="${id}"]`).getAttribute("data-status");
    const searches = [await nodeStatus("dense"), await nodeStatus("bm25")];
    check("graph shows dense and BM25 searches done", searches.every((s) => s === "done"), searches.join(", "));
    const taken = await graph.locator('[data-edge][data-taken="true"]').evaluateAll((els) => els.map((e) => e.dataset.edge));
    check("graph highlights the path taken", taken.includes("grade-answer") && taken.includes("retrieve-bm25") && !taken.includes("grade-rewrite"), taken.join(" "));
    check("timeline shows the searches overlapping", await graph.getByText("the two searches ran in parallel").isVisible());
    await page.screenshot({ path: path.join(OUT, "pdf-orchestration.png") });
    await answer.getByRole("button", { name: /Open source S1/ }).first().click();
    const drawer = page.getByRole("dialog");
    await drawer.waitFor();
    const drawerText = await drawer.innerText();
    check("citation opens source passage with page", /Source S1/i.test(drawerText) && /Page \d/.test(drawerText), drawerText.split("\n").slice(0, 2).join(" | "));
    await page.screenshot({ path: path.join(OUT, "pdf-citation.png") });
    await page.keyboard.press("Escape");
    await answer.getByLabel("Good answer").click();
    check("feedback recorded in UI", await page.getByText("Thanks for the feedback").isVisible());
    await page.reload();
    await page.getByText("Mock answer").first().waitFor({ timeout: 10_000 }).catch(() => undefined);
    check("chat survives a reload", await page.getByText("Mock answer").first().isVisible());
    await page.close();
  }

  // 2. XLSX: spreadsheet route, calculated citation.
  {
    const page = await newPage(browser, { width: 1280, height: 860 });
    await uploadAndWait(page, "sales.xlsx");
    const answer = await ask(page, "What is the total revenue?");
    await answer.getByRole("button", { name: /Open source S1/ }).first().click();
    const drawerText = await page.getByRole("dialog").innerText();
    check("spreadsheet answer cites calculated result", /Calculated from sheet/.test(drawerText) && /sum_/.test(drawerText));
    await page.screenshot({ path: path.join(OUT, "xlsx-citation.png") });
    await page.close();
  }

  // 3. PNG on a phone-sized viewport: image shown in citation drawer.
  {
    const page = await newPage(browser, { width: 390, height: 844 });
    await uploadAndWait(page, "invoice.png");
    const answer = await ask(page, "What is the total due?");
    const graph = page.getByRole("complementary", { name: "Agent orchestration" });
    check("graph starts closed on a phone", !(await graph.isVisible()));
    await answer.getByRole("button", { name: "Show the orchestration graph for this answer" }).click();
    await graph.waitFor({ timeout: 5_000 }).catch(() => undefined);
    const graphOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    check("graph opens as a sheet on a phone without overflow", (await graph.isVisible()) && !graphOverflow);
    await page.screenshot({ path: path.join(OUT, "mobile-orchestration.png") });
    await page.keyboard.press("Escape");
    await answer.getByRole("button", { name: /Open source S1/ }).first().click();
    const img = page.getByRole("dialog").locator("img");
    await img.waitFor({ timeout: 10_000 }).catch(() => undefined);
    check("image citation shows the uploaded image", (await img.count()) === 1);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    check("no horizontal overflow on mobile", !overflow);
    await page.screenshot({ path: path.join(OUT, "mobile-image-citation.png") });
    await page.close();
  }

  // 4b. Quota exhausted and a stalled stream (needs NEXT_PUBLIC_STREAM_IDLE_TIMEOUT_S=5 on the dev server).
  {
    const page = await newPage(browser, { width: 1280, height: 860 });
    await uploadAndWait(page, "report.pdf");
    await page.getByLabel("Ask a question about the document").fill("QUOTA_TEST how much did revenue grow?");
    await page.keyboard.press("Enter");
    const quota = page.getByRole("alert").filter({ hasText: /quota/i });
    await quota.waitFor({ timeout: 20_000 }).catch(() => undefined);
    const quotaText = (await quota.innerText().catch(() => "")).replace(/\s+/g, " ");
    check("quota exhausted shows a clear message with retry time", /quota/i.test(quotaText) && /Try again in about 30 minutes/.test(quotaText), quotaText.slice(0, 120));

    // Simulate a request that never gets an answer (like the one-off production hang).
    await page.route("**/api/chat", async (route) => {
      if (route.request().method() === "OPTIONS") return route.fulfill({ status: 204, headers: CORS });
      await new Promise(() => {}); // never respond
    });
    const started = Date.now();
    await page.getByLabel("Ask a question about the document").fill("How much did revenue grow?");
    await page.keyboard.press("Enter");
    const stalled = page.getByRole("alert").filter({ hasText: /stopped responding/i });
    const sawStall = await stalled.waitFor({ timeout: 30_000 }).then(() => true, () => false);
    const retry = await page.getByRole("button", { name: "Retry" }).last().isVisible().catch(() => false);
    check("stalled stream fails clearly with Retry (no endless Thinking…)", sawStall && retry, `${((Date.now() - started) / 1000).toFixed(1)}s`);
    await page.screenshot({ path: path.join(OUT, "stalled-and-quota.png") });
    await page.close();
  }

  // 4. Error states.
  {
    const page = await newPage(browser, { width: 1280, height: 860 });
    await page.goto(APP);
    await page.locator('input[type="file"]').setInputFiles(path.join(FILES, "notes.txt"));
    check("unsupported type rejected before upload", await page.getByRole("alert").filter({ hasText: "Unsupported file type" }).isVisible());
    await page.locator('input[type="file"]').setInputFiles(path.join(FILES, "fake.pdf"));
    const alert = page.getByRole("alert").filter({ hasText: /content is PNG/ });
    await alert.waitFor({ timeout: 20_000 }).catch(() => undefined);
    check("content/extension mismatch shows server error", await alert.isVisible());
    await page.screenshot({ path: path.join(OUT, "error-state.png") });
    await page.close();
  }
} finally {
  await browser.close();
}

const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} checks passed. Screenshots: ${OUT}`);
process.exit(failed.length ? 1 : 0);
