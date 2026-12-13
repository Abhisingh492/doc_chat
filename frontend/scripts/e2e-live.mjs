// Live end-to-end UI check (Phase 3 acceptance): real Vercel Blob upload, real
// backend, real Groq + Pinecone. Nothing is intercepted.
//
//   terminal 1: cd backend && .venv/bin/uvicorn app.main:app --port 8000
//   terminal 2: cd frontend && npm run dev            (NEXT_PUBLIC_API_BASE_URL=http://localhost:8000)
//   terminal 3: cd frontend && node scripts/e2e-live.mjs
//
// Env: E2E_APP_URL (default http://localhost:3000), E2E_DOCS_DIR (default ../evals/sample_docs/files),
// E2E_OUT_DIR for screenshots, E2E_TYPES to limit file types (e.g. "pdf,xlsx").
// Prints each answer's message id so feedback scores can be checked in Langfuse.

import { mkdirSync } from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

const APP = process.env.E2E_APP_URL ?? "http://localhost:3000";
const DOCS = process.env.E2E_DOCS_DIR ?? path.resolve("../evals/sample_docs/files");
const OUT = process.env.E2E_OUT_DIR ?? path.resolve("e2e-output/live");
const TYPES = (process.env.E2E_TYPES ?? "pdf,docx,xlsx,png,jpg").split(",");
mkdirSync(OUT, { recursive: true });

const CASES = [
  { type: "pdf", file: "helio_annual_report_2025.pdf", q: "By what percentage did revenue grow in 2025?", expect: /18\s*%|18\s*percent/i, label: /Page \d/ },
  { type: "docx", file: "remote_work_policy.docx", q: "How much is the home office stipend?", expect: /\$?400/, label: /Equipment/ },
  { type: "xlsx", file: "sales_2025.xlsx", q: "What is the total revenue across all orders?", expect: /92,?785/, label: /Calculated from sheet/ },
  { type: "png", file: "invoice_inv1042.png", q: "What is the total amount due on the invoice?", expect: /1,?825\.20/, label: /Uploaded image/, image: true },
  { type: "jpg", file: "launch_whiteboard.jpg", q: "When is the battery launch date?", expect: /12\s+May\s+2026|May\s+12,?\s+2026/i, label: /Uploaded image/, image: true },
];

const results = [];
const check = (name, ok, extra = "") => {
  results.push({ name, ok });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${extra ? `  (${extra})` : ""}`);
};

const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  for (const c of CASES.filter((x) => TYPES.includes(x.type))) {
    const page = await browser.newPage({ viewport: c.type === "png" ? { width: 390, height: 844 } : { width: 1280, height: 860 } });
    const started = Date.now();
    await page.goto(APP);
    await page.locator('input[type="file"]').setInputFiles(path.join(DOCS, c.file));
    const sawUpload = await page.getByText(/Uploading/).first().waitFor({ timeout: 15_000 }).then(() => true, () => false);
    const ready = await page.getByText("Ready. Ask anything").waitFor({ timeout: 280_000 }).then(() => true, () => false);
    if (!ready) {
      const alert = await page.getByRole("alert").allInnerTexts().catch(() => []);
      check(`${c.type}: upload + ingest`, false, alert.join(" | ").slice(0, 200));
      await page.screenshot({ path: path.join(OUT, `${c.type}-failed.png`) });
      await page.close();
      continue;
    }
    check(`${c.type}: upload (progress shown: ${sawUpload}) + ingest`, true, `${((Date.now() - started) / 1000).toFixed(0)}s`);

    await page.getByLabel("Ask a question about the document").fill(c.q);
    await page.keyboard.press("Enter");
    const sawStep = await page.getByLabel("Agent steps").waitFor({ timeout: 30_000 }).then(() => true, () => false);
    const done = await page.getByLabel("Good answer").first().waitFor({ timeout: 200_000 }).then(() => true, () => false);
    const article = page.locator("article").last();
    const answer = await article.innerText().catch(() => "");
    check(`${c.type}: streamed answer with live steps (${sawStep})`, done && c.expect.test(answer), answer.replace(/\s+/g, " ").slice(0, 120));

    const chip = article.getByRole("button", { name: /Open source S\d/ }).first();
    if (await chip.count()) {
      await chip.click();
      const drawer = page.getByRole("dialog");
      await drawer.waitFor();
      const text = await drawer.innerText();
      const imgOk = c.image ? (await drawer.locator("img").waitFor({ timeout: 15_000 }).then(() => true, () => false)) : true;
      check(`${c.type}: citation shows source ${c.image ? "and image" : "location"}`, c.label.test(text) && imgOk, text.split("\n").slice(0, 2).join(" | "));
      await page.screenshot({ path: path.join(OUT, `${c.type}-citation.png`) });
      await page.keyboard.press("Escape");
    } else {
      check(`${c.type}: citation shows source`, false, "no citation chip in the answer");
    }

    await article.getByLabel("Good answer").click();
    check(`${c.type}: feedback sent`, await page.getByText("Thanks for the feedback").isVisible());
    const messageId = await page.evaluate(() => {
      const raw = sessionStorage.getItem("docchat:v1");
      const msgs = raw ? JSON.parse(raw).messages : [];
      return msgs.filter((m) => m.role === "assistant").at(-1)?.id;
    });
    console.log(`      message_id=${messageId}`);
    await page.close();
  }
} finally {
  await browser.close();
}
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} live checks passed. Screenshots: ${OUT}`);
process.exit(failed.length ? 1 : 0);
