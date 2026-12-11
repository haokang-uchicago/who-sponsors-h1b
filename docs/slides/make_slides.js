// Build the final presentation: docs/slides/who_sponsors_final.pptx
//
//   npm install pptxgenjs          (anywhere; then set NODE_PATH to that node_modules folder)
//   node docs/slides/make_slides.js
//
// Chart data are read from docs/figures/README.md, which app/make_insight_charts.py writes from Snowflake,
// so re-run that script first after a data refresh. Other numbers come from the stage write-ups in docs/.
const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");
const JSZip = require(require.resolve("jszip", { paths: [require.resolve("pptxgenjs")] }));

const ROOT = path.resolve(__dirname, "..", "..");
const OUT = path.join(__dirname, "who_sponsors_final.pptx");
const FIG = path.join(ROOT, "docs", "figures");

const THEME = {
  name: "Who Sponsors",
  headFontFace: "Cambria",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "1A1F2B", lt1: "FFFFFF", dk2: "14294A", lt2: "F1F4F8",
    accent1: "1B64BE", accent2: "84B9F3", accent3: "0E3D7E", accent4: "338CED",
    accent5: "B23A48", accent6: "667085", hlink: "1B64BE", folHlink: "0E3D7E",
  },
};
const HEX = THEME.colors;
const RAMP = ["84B9F3", "338CED", "1B64BE", "0E3D7E"]; // Level I..IV, same ramp as the PNG charts
const NOT_REPORTED = "D0D5DD";

// ------------------------------------------------------------------ data from docs/figures/README.md

function mdTable(md, heading) {
  const start = md.indexOf(heading);
  if (start < 0) throw new Error(`Heading not found in figures README: ${heading}`);
  const lines = md.slice(start).split("\n");
  const rows = [];
  let inTable = false;
  for (const line of lines.slice(1)) {
    if (line.startsWith("|")) {
      inTable = true;
      if (!/^\|[-| :]+\|$/.test(line)) rows.push(line.slice(1, -1).split("|").map((c) => c.trim()));
    } else if (inTable) break;
  }
  const [head, ...body] = rows;
  return body.map((r) => Object.fromEntries(head.map((h, i) => [h, r[i]])));
}
const num = (s) => Number(String(s).replace(/[$,%]/g, ""));
const README = fs.readFileSync(path.join(FIG, "README.md"), "utf8");
const T1 = mdTable(README, "## 1.");
const T2 = mdTable(README, "## 2.");
const T3 = mdTable(README, "## 3.");

// ------------------------------------------------------------------ deck setup

const pres = new pptxgen();
pres.layout = "LAYOUT_16x9"; // 10 x 5.625 in
pres.title = "Who Sponsors? Final presentation";
pres.author = "Xinyao Huang, Tingting Wang, Junyisun Cai, Hao Kang";
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
const C = pres.SchemeColor;
const S = pres.ShapeType;

const FOOTER = { x: 0.5, y: 5.2, w: 6, h: 0.3, fontSize: 9, color: C.accent6 };
pres.defineSlideMaster({
  title: "TITLE_DARK",
  background: { color: C.text2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 1.35, w: 8.8, h: 1.1, fontSize: 48, bold: true, color: C.background1, fontFace: THEME.headFontFace, valign: "bottom", align: "left", margin: 0 }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: 0.6, y: 2.6, w: 8.8, h: 1.9, fontSize: 18, color: C.accent2, valign: "top", align: "left", margin: 0 }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "SECTION",
  background: { color: C.text2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 2.1, y: 1.85, w: 7.4, h: 0.9, fontSize: 36, bold: true, color: C.background1, fontFace: THEME.headFontFace, valign: "bottom", align: "left", margin: 0 }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: 2.1, y: 2.85, w: 7.4, h: 1.0, fontSize: 18, color: C.accent2, valign: "top", align: "left", margin: 0 }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: C.background1 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.5, y: 0.35, w: 8.3, h: 0.7, fontSize: 24, bold: true, color: C.text2, fontFace: THEME.headFontFace, valign: "middle", align: "left", margin: 0 }, text: "" } },
    { text: { text: "Who Sponsors? · Data Engineering final project · University of Chicago", options: FOOTER } },
  ],
  slideNumber: { x: 9.0, y: 5.2, w: 0.5, h: 0.3, fontSize: 9, color: C.accent6, align: "right" },
});

let section = "";
function slide(master, title, notes) {
  const s = pres.addSlide({ masterName: master, sectionTitle: section });
  s.addText(title, { placeholder: "title" });
  if (notes) s.addNotes(notes);
  return s;
}
function newSection(title) {
  section = title;
  pres.addSection({ title });
}

// ------------------------------------------------------------------ building blocks

function badge(s, n, x = 9.0, y = 0.42, d = 0.52) {
  s.addShape(S.ellipse, { x, y, w: d, h: d, fill: { color: C.accent1 }, line: { type: "none" }, objectName: `stage badge ${n}` });
  s.addText(String(n), { x, y, w: d, h: d, align: "center", valign: "middle", fontSize: Math.round(d * 34), bold: true, color: C.background1, fontFace: THEME.headFontFace, margin: 0, isTextBox: true, objectName: `stage badge ${n} text` });
}

function card(s, x, y, w, h, title, body, name, opts = {}) {
  s.addShape(S.roundRect, { x, y, w, h, rectRadius: 0.08, fill: { color: opts.fill || C.background2 }, line: { type: "none" }, objectName: `${name} card` });
  const runs = [];
  if (title) runs.push({ text: title, options: { bold: true, fontSize: opts.titleSize || 16, color: opts.titleColor || C.text2, fontFace: THEME.headFontFace, breakLine: true, paraSpaceAfter: 6 } });
  const items = Array.isArray(body) ? body : [body];
  items.forEach((t, i) => runs.push({ text: t, options: { fontSize: opts.bodySize || 14, color: opts.bodyColor || C.text1, bullet: opts.bullets ? { indent: 12 } : false, breakLine: i < items.length - 1, paraSpaceAfter: 4 } }));
  s.addText(runs, { x: x + 0.15, y: y + 0.12, w: w - 0.3, h: h - 0.24, valign: "top", margin: 0, isTextBox: true, objectName: `${name} text` });
}

function stat(s, x, y, w, h, big, label, name, opts = {}) {
  s.addShape(S.roundRect, { x, y, w, h, rectRadius: 0.08, fill: { color: opts.fill || C.background2 }, line: { type: "none" }, objectName: `${name} card` });
  s.addText(big, { x: x + 0.15, y: y + 0.12, w: w - 0.3, h: opts.bigH || 0.7, fontSize: opts.bigSize || 30, bold: true, color: opts.bigColor || C.accent1, fontFace: THEME.headFontFace, valign: "bottom", margin: 0, isTextBox: true, objectName: `${name} number` });
  s.addText(label, { x: x + 0.15, y: y + 0.17 + (opts.bigH || 0.7), w: w - 0.3, h: h - 0.27 - (opts.bigH || 0.7), fontSize: opts.labelSize || 14, color: C.text1, valign: "top", margin: 0, isTextBox: true, objectName: `${name} label` });
}

function arrow(s, x1, y1, x2, y2, name) {
  s.addShape(S.line, { x: x1, y: y1, w: x2 - x1, h: y2 - y1, line: { color: HEX.accent6, width: 1.75, endArrowType: "triangle" }, objectName: name });
}

function caption(s, text, y = 4.75, name = "caption") {
  s.addText(text, { x: 0.5, y, w: 9, h: 0.35, fontSize: 11, color: C.accent6, italic: true, valign: "top", margin: 0, isTextBox: true, objectName: name });
}

function table(s, rows, opts) {
  const head = rows[0].map((t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text2 } } }));
  const body = rows.slice(1).map((r, i) => r.map((t) => ({ text: t, options: { fill: { color: i % 2 ? C.background1 : C.background2 }, color: C.text1 } })));
  s.addTable([head, ...body], {
    fontSize: 12, fontFace: THEME.bodyFontFace, valign: "middle", margin: [3, 6, 3, 6],
    border: { type: "solid", pt: 0.5, color: "D0D5DD" }, objectName: opts.name, ...opts,
  });
}

function chartText() {
  return {
    catAxisLabelFontFace: "+mn-lt", valAxisLabelFontFace: "+mn-lt", dataLabelFontFace: "+mn-lt", legendFontFace: "+mn-lt",
    catAxisLabelFontSize: 11, valAxisLabelFontSize: 10, dataLabelFontSize: 11, legendFontSize: 11,
    catAxisLabelColor: HEX.dk1, valAxisLabelColor: HEX.accent6, dataLabelColor: HEX.dk1, legendColor: HEX.dk1,
    valGridLine: { color: "E7E7E7", size: 0.75 }, catGridLine: { style: "none" },
    catAxisLineShow: false, valAxisLineShow: false,
  };
}

// ------------------------------------------------------------------ 1. opening

newSection("Opening");
{
  const s = slide("TITLE_DARK", "Who Sponsors?",
    "Hi, we are Xinyao, Tingting, Junyisun and Hao. Each of us built and will present one stage of the pipeline.");
  s.addText([
    { text: "H-1B sponsorship intelligence for international job seekers", options: { breakLine: true, paraSpaceAfter: 18 } },
    { text: "Xinyao Huang · Tingting Wang · Junyisun Cai · Hao Kang", options: { fontSize: 15, color: C.background1, breakLine: true, paraSpaceAfter: 4 } },
    { text: "Data Engineering final project · University of Chicago · December 2026", options: { fontSize: 13, color: C.accent2 } },
  ], { placeholder: "body" });
}
{
  const s = slide("CONTENT", "Job postings rarely say who sponsors H-1B",
    "The problem: most international students who want to stay need an H-1B sponsor, the lottery now rewards higher wage levels, and job postings rarely say whether the employer sponsors. Our question is in the box on the right.");
  stat(s, 0.5, 1.25, 4.1, 1.1, "1.18M", "international students in the US in 2024/25, about 300,000 on OPT", "students", { bigH: 0.42, bigSize: 24, labelSize: 13 });
  stat(s, 0.5, 2.45, 4.1, 1.1, "4 vs 1", "lottery entries for a Level IV wage vs Level I, since the FY2027 lottery", "lottery", { bigH: 0.42, bigSize: 24, labelSize: 13 });
  stat(s, 0.5, 3.65, 4.1, 1.1, "$100K", "fee on certain new petitions, while litigation continues", "fee", { bigH: 0.42, bigSize: 24, labelSize: 13 });
  s.addShape(S.roundRect, { x: 4.9, y: 1.25, w: 4.6, h: 3.5, rectRadius: 0.08, fill: { color: C.text2 }, line: { type: "none" }, objectName: "question card" });
  s.addText([
    { text: "Our question", options: { bold: true, fontSize: 14, color: C.accent2, breakLine: true, paraSpaceAfter: 10 } },
    { text: "Which open roles, right now, are at employers that have actually sponsored H-1B for this kind of job, at what wage level, and with what approval record?", options: { fontSize: 20, italic: true, color: C.background1, fontFace: THEME.headFontFace } },
  ], { x: 5.2, y: 1.5, w: 4.0, h: 3.05, valign: "top", margin: 0, isTextBox: true, objectName: "question text" });
}
{
  const s = slide("CONTENT", "Four stages from raw filings to an answer",
    "Two kinds of input: government files in batch, and job boards every 15 minutes. Four stages, one owner each. They hand off only through the schemas and paths in docs/data_contracts.md, so we built all four in parallel from day one.");
  const png = fs.readFileSync(path.join(FIG, "architecture.png"));
  const w = 8.8, h = (w * png.readUInt32BE(20)) / png.readUInt32BE(16); // PNG header: width, height
  s.addImage({ path: path.join(FIG, "architecture.png"), x: (10 - w) / 2, y: 1.15, w, h, altText: "Pipeline: government data and job boards feed stage 1 ingestion and streaming on GCS and Databricks, then stage 2 batch cleaning and Cloud SQL, stage 3 Snowflake warehouse and data quality, and stage 4 the Streamlit app and MCP server.", objectName: "architecture diagram" });
}
{
  const s = slide("CONTENT", "What the warehouse holds today",
    "Headline volumes. The key point is the last card: every build runs 109 checks and none fail, and FY2026 matches DOL's own published statistics exactly.");
  const cards = [
    ["1,137,178", "LCA cases, FY2025–FY2026 (1,085,171 certified H-1B)"],
    ["146,045", "employers, each resolved to one id across DOL, USCIS and job boards"],
    ["18,714", "posting events from 55 job boards, polled every 15 minutes"],
    ["109", "automated data quality checks: 105 pass, 4 warn, 0 fail"],
  ];
  cards.forEach(([big, label], i) => stat(s, 0.5 + i * 2.3, 1.4, 2.1, 2.2, big, label, `volume ${i + 1}`, { bigSize: 26, bigH: 0.6 }));
  card(s, 0.5, 3.9, 9.0, 0.75, null, "Our FY2026 counts match DOL's published LCA statistics exactly, in every quarter.", "dol match", { bodySize: 15, fill: C.background2 });
}

// ------------------------------------------------------------------ 2. stage 1

newSection("Stage 1: Ingestion and streaming");
{
  const s = slide("SECTION", "Ingestion and streaming", "Xinyao presents stage 1.");
  s.addText("Xinyao Huang · GCS, job-board poller, Spark Structured Streaming", { placeholder: "body" });
  badge(s, 1, 0.6, 1.95, 1.2);
}
{
  const s = slide("CONTENT", "Every source lands in one bucket",
    "Raw keeps files exactly as published. Bronze converts to parquet with every column as a string, so nothing is lost before cleaning. The streaming job compares each poll with the last state of the same board.");
  badge(s, 1);
  const steps = [
    ["raw/", ["DOL LCA, 8 quarters", "USCIS Hub FY2021–23", "OFLC wages 2025–26", "Job-board JSON, one file per poll"]],
    ["bronze/", ["Parquet, every column a string", "Nothing lost before cleaning", "Read by batch and Snowflake"]],
    ["silver/", ["Structured Streaming diff per board", "OPENED / CLOSED / CHANGED events", "State table of open postings"]],
  ];
  steps.forEach(([t, b], i) => {
    card(s, 0.5 + i * 3.1, 1.3, 2.7, 3.0, t, b, `layer ${t}`, { bullets: true, titleSize: 18 });
    if (i < 2) arrow(s, 3.22 + i * 3.1, 2.8, 3.58 + i * 3.1, 2.8, `arrow ${i + 1}`);
  });
  caption(s, "Poller: GCE e2-micro cron · Streaming: Databricks serverless job, about 1 minute per run · Contract: docs/data_contracts.md", 4.5);
}
{
  const s = slide("CONTENT", "What was hard, and how it was solved",
    "Pick one or two rows to talk about. The coverage finding matters most for the story: big sponsors mostly do not use Greenhouse or Lever.");
  badge(s, 1);
  table(s, [
    ["Problem", "Fix"],
    ["dol.gov and uscis.gov return 403 to scripts", "Download in a browser, upload with a script that validates names and paths"],
    ["Only 9 of the top 100 sponsors have a Greenhouse or Lever board", "Measured it (3.6% of their filings), added hand-picked boards, removed 7 wrong-company matches"],
    ["False CHANGED events between identical polls", "Pure-Python diff with unit tests; fixed NaN vs None inside pandas"],
    ["Databricks serverless limits (no cache or RDD, memory)", "Explicit schema, one poll round per batch, probe-then-fallback on the first run"],
    ["FY2025 Q1 file has 97 columns, the others 98", "Loads align columns by name, not position"],
  ], { x: 0.5, y: 1.3, w: 9.0, colW: [3.7, 5.3], name: "stage 1 problems" });
}
{
  const s = slide("CONTENT", "All sources landed; the stream runs unattended",
    "Volumes from docs/ingestion_log.md. Event ids are deterministic, so the job can be replayed from its checkpoint without duplicates.");
  badge(s, 1);
  const cards = [
    ["1,150,411", "LCA rows landed, matching DOL's quarterly totals"],
    ["55", "job boards polled every 15 minutes"],
    ["18,714", "events by Dec 8 (12,629 OPENED in the first run)"],
    ["9 of 100", "top sponsors have a public board: a coverage finding"],
  ];
  cards.forEach(([big, label], i) => stat(s, 0.5 + i * 2.3, 1.4, 2.1, 2.2, big, label, `stage 1 result ${i + 1}`, { bigSize: 26, bigH: 0.6 }));
  caption(s, "Replay-safe: snapshots are immutable and event ids are sha1(source, job_id, event_type, polled_at). 9 unit tests pass.", 4.0);
}

// ------------------------------------------------------------------ 3. stage 2

newSection("Stage 2: Batch and operational store");
{
  const s = slide("SECTION", "Batch processing and operational store", "Tingting presents stage 2.");
  s.addText("Tingting Wang · PySpark cleaning, employer crosswalk, Cloud SQL", { placeholder: "body" });
  badge(s, 2, 0.6, 1.95, 1.2);
}
{
  const s = slide("CONTENT", "Clean once, store it, one id per employer",
    "The cleaning rules mirror the Snowflake build, so Cloud SQL and the warehouse reconcile. The run fails on bad counts or keys instead of loading bad data.");
  badge(s, 2);
  card(s, 0.5, 1.3, 2.9, 3.2, "PySpark cleaning", ["bronze → 7 silver tables", "Wages annualized (hour ×2080)", "One row per case, latest file wins", "Fails the run on bad counts or keys"], "cleaning", { bullets: true });
  card(s, 3.55, 1.3, 2.9, 3.2, "Employer crosswalk", ["744 hand-checked spellings → 613 rows", "Brand level: 16 Amazon entities → amazon", "Boards → legal filing names"], "crosswalk", { bullets: true });
  card(s, 6.6, 1.3, 2.9, 3.2, "Cloud SQL (MySQL 8.0)", ["8 tables on the same employer_id as Snowflake", "job_posting table synced from the stream", "Safe reloads in one transaction per table"], "cloud sql", { bullets: true });
}
{
  const s = slide("CONTENT", "The crosswalk was the hardest part of the project",
    "DOL, USCIS and the job boards share no key. Spellings are grouped automatically by normalized name or FEIN, then every group is checked by hand.");
  badge(s, 2);
  table(s, [
    ["Raw names", "Our employer_id"],
    ["Amazon.com Services, AWS, … (16 entities)", "amazon"],
    ["Stripe, Inc. + Stripe, LLC (same FEIN)", "stripe"],
    ["Instacart board + Maplebear Inc. filings", "instacart"],
    ["SoFi board + Social Finance, LLC filings", "sofi"],
  ], { x: 0.5, y: 1.3, w: 4.7, colW: [3.0, 1.7], name: "crosswalk examples" });
  card(s, 5.5, 1.3, 4.0, 3.2, "Also hard", [
    "Databricks Free Edition can't read GCS → run on a Volume copy; identical output locally",
    "ANSI mode fails on bad casts → guarded casts, bad values become null",
    "Reload without breaking current postings → upsert parent tables, refill the rest per transaction",
  ], "stage 2 also hard", { bullets: true });
}
{
  const s = slide("CONTENT", "Cloud SQL tables match the warehouse",
    "Full run on 2026-12-08, Databricks Free Edition and locally, identical row for row. The trace counts equal Snowflake.");
  badge(s, 2);
  const cards = [
    ["1,137,178", "LCA cases, the same as Snowflake"],
    ["146,041", "employers and 182,061 name aliases"],
    ["449,440", "prevailing wages, annualized"],
    ["12 of 13", "boards filed under a legal name now matched"],
  ];
  cards.forEach(([big, label], i) => stat(s, 0.5 + i * 2.3, 1.4, 2.1, 2.2, big, label, `stage 2 result ${i + 1}`, { bigSize: 26, bigH: 0.6 }));
  caption(s, "Trace in Cloud SQL: Stripe 619, Databricks 1,051, Cognizant 18,203 LCA cases, equal to Snowflake.", 4.0);
}

// ------------------------------------------------------------------ 4. stage 3

newSection("Stage 3: Warehouse and data quality");
{
  const s = slide("SECTION", "Warehouse and data quality", "Junyisun presents stage 3.");
  s.addText("Junyisun Cai · Snowflake star schema, serving views, 109 checks", { placeholder: "body" });
  badge(s, 3, 0.6, 1.95, 1.2);
}
{
  const s = slide("CONTENT", "Three layers: STAGING, a star schema, serving views",
    "Three layers. STAGING keeps everything as strings with a row-count audit per file. MART is the star schema. The views are what the app and Claude read. One command builds and checks it all.");
  badge(s, 3);
  const layers = [
    ["STAGING", ["Files loaded as strings", "LOAD_AUDIT: row count per file", "Posting events load incrementally"]],
    ["MART", ["3 facts: LCA case, USCIS outcome, posting event", "5 dimensions: employer, occupation, geography, date, wage level"]],
    ["Serving views", ["Employer sponsor profile", "Open roles with history and a sponsorship signal", "DQ reconciliation with DOL"]],
  ];
  layers.forEach(([t, b], i) => {
    card(s, 0.5 + i * 3.1, 1.3, 2.7, 3.0, t, b, `layer ${t}`, { bullets: true, titleSize: 18 });
    if (i < 2) arrow(s, 3.22 + i * 3.1, 2.8, 3.58 + i * 3.1, 2.8, `layer arrow ${i + 1}`);
  });
  caption(s, "One command: python snowflake/warehouse.py all · the app reads as a separate read-only user with key-pair auth", 4.5);
}
{
  const s = slide("CONTENT", "Matching DOL took an undocumented rule",
    "Our first reconciliation was off by thousands every quarter: certified too high, withdrawn too low by the same amount. The rule is not in DOL's documentation; it was found in the data.");
  badge(s, 3);
  s.addShape(S.roundRect, { x: 0.5, y: 1.3, w: 4.4, h: 3.2, rectRadius: 0.08, fill: { color: C.text2 }, line: { type: "none" }, objectName: "rule card" });
  s.addText([
    { text: "A \"Certified - Withdrawn\" case counts as…", options: { bold: true, fontSize: 15, color: C.accent2, breakLine: true, paraSpaceAfter: 8 } },
    { text: "certified, if certified in the same fiscal year it was withdrawn", options: { fontSize: 15, color: C.background1, bullet: { indent: 12 }, breakLine: true, paraSpaceAfter: 4 } },
    { text: "withdrawn, if it was certified in an earlier year", options: { fontSize: 15, color: C.background1, bullet: { indent: 12 }, breakLine: true, paraSpaceAfter: 12 } },
    { text: "Before: off by thousands every quarter. After: FY2026 exact in every quarter.", options: { fontSize: 14, italic: true, color: C.accent2 } },
  ], { x: 0.75, y: 1.5, w: 3.9, h: 2.8, valign: "top", margin: 0, isTextBox: true, objectName: "rule text" });
  card(s, 5.2, 1.3, 4.3, 3.2, "Identity and mapping", [
    "39,972 employer ids have 2+ spellings → one bridge table",
    "Lucid Motors vs Lucid Holdings share a name → tax-ID override",
    "Postings have no SOC → whole-word title rules, 71% mapped",
    "13,233 cases in two files → keep the latest row",
  ], "stage 3 identity", { bullets: true });
}
{
  const s = slide("CONTENT", "FY2026 matches DOL exactly; 0 checks fail",
    "The only gap is FY2025 Q1: the file has 1,733 more certified cases than DOL's report, all decided inside the quarter, most likely a DOL timing issue. It stays a warning; we do not adjust the data.");
  badge(s, 3);
  table(s, [
    ["Period", "Determinations, DOL / ours", "Certified, DOL / ours", "Status"],
    ["FY2026, full year", "553,859 / 553,859", "517,856 / 517,856", "Exact"],
    ["FY2025 Q2–Q4", "489,138 / 489,138", "463,464 / 463,464", "Exact"],
    ["FY2025 Q1", "105,681 / 107,414", "98,041 / 99,774", "+1.6%, warn"],
  ], { x: 0.5, y: 1.3, w: 6.2, colW: [1.5, 1.85, 1.75, 1.1], name: "reconciliation" });
  stat(s, 7.0, 1.3, 2.5, 1.5, "105 / 4 / 0", "checks pass / warn / fail after every build", "dq result", { bigSize: 24, bigH: 0.55 });
  stat(s, 7.0, 3.0, 2.5, 1.5, "18,253", "Apple FY2026 positions: equal to DOL's employer table", "apple check", { bigSize: 24, bigH: 0.55 });
}

// ------------------------------------------------------------------ 5. stage 4

newSection("Stage 4: Analytics and serving");
{
  const s = slide("SECTION", "Analytics and serving", "Hao presents stage 4.");
  s.addText("Hao Kang · Streamlit app, MCP server for Claude, insight charts", { placeholder: "body" });
  badge(s, 4, 0.6, 1.95, 1.2);
}
{
  const s = slide("CONTENT", "One query layer serves both the app and Claude",
    "All SQL is in app/queries.py. The app and the MCP server import it, so a number in the app and a number Claude quotes come from the same query. Read-only user, key-pair auth, 15-minute cache.");
  badge(s, 4);
  card(s, 0.5, 2.0, 2.3, 1.6, "Snowflake MART", ["3 serving views + facts", "read-only role"], "mart", { bullets: false, bodySize: 13 });
  card(s, 3.3, 2.0, 2.4, 1.6, "app/queries.py", ["one shared query layer", "location + SOC matching"], "queries", { fill: C.text2, titleColor: C.background1, bodyColor: C.accent2 });
  card(s, 6.2, 1.3, 3.3, 1.5, "Streamlit app, 4 pages", ["Employer profile · Open roles", "Who sponsors this role · Data quality"], "app", { bodySize: 13 });
  card(s, 6.2, 3.0, 3.3, 1.5, "MCP server, 5 tools", ["find_employer · employer_profile", "list_open_roles · who_sponsors_role · data_status"], "mcp", { bodySize: 12 });
  arrow(s, 2.82, 2.8, 3.28, 2.8, "mart to queries");
  arrow(s, 5.72, 2.6, 6.18, 2.05, "queries to app");
  arrow(s, 5.72, 3.0, 6.18, 3.75, "queries to mcp");
  caption(s, "Also from the same queries: 3 insight charts (app/make_insight_charts.py).", 4.75);
}
{
  const s = slide("CONTENT", "A third of the open roles were not in the US",
    "This only showed up when we read real answers: Stripe backend roles in Dublin and São Paulo. The boards are global, and H-1B applies only to US jobs. The view's state column was filled for few postings and misread some foreign ones.");
  badge(s, 4);
  stat(s, 0.5, 1.3, 3.6, 3.2, "4,387 of 12,601", "open postings list only places outside the US: London, Bengaluru, Toronto… and \"Pune, IN\" had been read as Indiana", "outside us", { bigSize: 26, bigH: 0.9, labelSize: 14 });
  card(s, 4.4, 1.3, 5.1, 3.2, "Fix: classify the location text", [
    "1. US city, state or country names → US",
    "2. Foreign place names → outside the US",
    "3. Bare state codes (\", CA\") → US",
    "Outside-US hidden by default in app and MCP",
    "State parsed for 6,319 US postings, up from 3,349",
  ], "location fix", { bodySize: 14 });
}
{
  const s = slide("CONTENT", "Claude answers with numbers from the warehouse",
    "Two real answers from Claude Desktop with our MCP server. Left: the Chicago data-scientist question. Right: for Stripe, Claude chains three tools: find the employer, read its profile, list its open roles. Every number on screen matches the app and Snowflake.");
  badge(s, 4);
  const shots = [
    ["mcp_demo_1.png", 1530, 1398, "Claude Desktop answering which employers sponsor data scientists in Chicago: 1,656 certified LCAs from 635 employers, median wage $119,558, and a table of top sponsors led by TheMathCompany, PayPal and Deloitte."],
    ["mcp_demo_2.png", 1530, 1285, "Claude Desktop answering whether Stripe is a good bet for a backend engineer, after calling find_employer, employer_profile and list_open_roles: 569 certified LCAs, 349 for Software Developers, 96 initial petitions approved and 0 denied."],
  ];
  const h = 3.35, gap = 0.3;
  const widths = shots.map(([, w, hh]) => h * w / hh);
  let x = (10 - widths.reduce((a, b) => a + b, 0) - gap) / 2;
  shots.forEach(([file, , , alt], i) => {
    s.addImage({ path: path.join(FIG, file), x, y: 1.25, w: widths[i], h, altText: alt, objectName: `mcp screenshot ${i + 1}` });
    x += widths[i] + gap;
  });
  caption(s, "Claude Desktop with the who-sponsors MCP server, December 9, 2026. Numbers match the app and Snowflake.", 4.75);
}
{
  const s = slide("CONTENT", "Demo: from a question to an answer",
    "Open the app 5 minutes early: the first Snowflake login can take up to 2 minutes. If anything fails, play the backup video.");
  badge(s, 4);
  const steps = [
    ["1", "Open Roles", "Title \"data scientist\", signal Strong, US only → ranked open postings"],
    ["2", "Employer Profile: Stripe", "569 certified H-1B LCAs, 2.86 average lottery entries, 372 open US roles"],
    ["3", "Ask Claude (MCP)", "\"Which employers sponsor data scientists in Chicago, and what do they pay?\" → 1,656 LCAs, median $119,558"],
  ];
  steps.forEach(([n, t, b], i) => {
    const y = 1.3 + i * 1.1;
    s.addShape(S.ellipse, { x: 0.5, y: y + 0.12, w: 0.6, h: 0.6, fill: { color: C.accent1 }, line: { type: "none" }, objectName: `demo step ${n} circle` });
    s.addText(n, { x: 0.5, y: y + 0.12, w: 0.6, h: 0.6, align: "center", valign: "middle", fontSize: 20, bold: true, color: C.background1, fontFace: THEME.headFontFace, margin: 0, isTextBox: true, objectName: `demo step ${n} number` });
    s.addText([
      { text: t, options: { bold: true, fontSize: 16, color: C.text2, fontFace: THEME.headFontFace, breakLine: true } },
      { text: b, options: { fontSize: 14, color: C.text1 } },
    ], { x: 1.35, y, w: 8.15, h: 0.9, valign: "middle", margin: 0, isTextBox: true, objectName: `demo step ${n} text` });
  });
  caption(s, "Backup: recorded demo video. Expected answers for every prompt: mcp_server/README.md.", 4.75);
}

// ------------------------------------------------------------------ 6. findings

newSection("Findings");
{
  const s = slide("SECTION", "What we found", "Three findings, each from the same queries the app uses.");
  s.addText("Three charts from the warehouse, data as of December 8, 2026", { placeholder: "body" });
}
{
  const s = slide("CONTENT", "Top sponsors' lottery weight: 2.2 to 3.4 entries",
    "Wage-level mix of certified H-1B LCAs for the 15 largest sponsors, sorted by average lottery entries. Under wage-weighted selection, Level I gets 1 entry and Level IV gets 4. Average over LCAs with a reported level.");
  const levels = ["Level I", "Level II", "Level III", "Level IV", "Not reported"];
  const labels = T1.map((r) => `${r.Employer.replace("Tata Consultancy Services (TCS)", "TCS").replace("EY (Ernst & Young)", "EY")}  ${Number(r["Avg lottery entries"]).toFixed(2)}`);
  s.addChart(pres.ChartType.bar, levels.map((l) => ({ name: l, labels, values: T1.map((r) => num(r[l])) })), {
    x: 0.4, y: 1.15, w: 6.4, h: 3.95, barDir: "bar", barGrouping: "percentStacked", barGapWidthPct: 45,
    chartColors: [...RAMP, NOT_REPORTED], catAxisOrientation: "maxMin", valAxisLabelFormatCode: "0%",
    showLegend: true, legendPos: "t", ...chartText(), catAxisLabelFontSize: 10, objectName: "wage level chart",
    showTitle: false, altText: "100% stacked bars of Level I to IV and not reported shares for the 15 largest H-1B sponsors.",
  });
  const top = T1[0], low = T1[T1.length - 1];
  card(s, 7.0, 1.3, 2.5, 3.4, "Takeaways", [
    `${top.Employer} ${top["Avg lottery entries"]}: mostly Level III–IV`,
    "Infosys and TCS: 70–84% at Level II",
    `${low.Employer} ${low["Avg lottery entries"]}: most Level I (${low["Level I"]})`,
    "Number after each name = average entries",
  ], "chart 1 takeaways", { bullets: true, bodySize: 13 });
}
{
  const s = slide("CONTENT", "99% of US roles at sponsors, 39% for that job",
    "8,214 open postings in the US or with no stated place. 99% are at employers with certified H-1B LCAs, partly because many boards came from a list of top sponsors. Only 39% are at employers with 10+ certified LCAs for that occupation.");
  const short = { STRONG: "Strong: 10+ LCAs, same job", SOME: "Some: same job, or 10+ overall", WEAK: "Weak: other jobs only", NONE: "None in FY2025–26", SAYS_NO_SPONSORSHIP: "Says it won't sponsor" };
  s.addChart(pres.ChartType.bar, [{ name: "Open roles", labels: T2.map((r) => short[r.Signal]), values: T2.map((r) => num(r["Open roles"])) }], {
    x: 0.4, y: 1.15, w: 6.4, h: 3.95, barDir: "bar", barGapWidthPct: 50, chartColors: [HEX.accent1, HEX.accent1, HEX.accent2, HEX.accent2, HEX.accent5],
    catAxisOrientation: "maxMin", showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "#,##0",
    showLegend: false, showTitle: false, ...chartText(), valAxisHidden: true, valGridLine: { style: "none" }, objectName: "open roles chart",
    altText: "Open US roles by sponsorship signal: strong, some, weak, none, says no sponsorship.",
  });
  const total = T2.reduce((a, r) => a + num(r["Open roles"]), 0);
  const share = (sig) => T2.find((r) => r.Signal === sig).Share;
  card(s, 7.0, 1.3, 2.5, 3.4, "Takeaways", [
    `${total.toLocaleString("en-US")} US postings; outside-US ones left out`,
    `Strong ${share("STRONG")}, some ${share("SOME")}`,
    `${T2.find((r) => r.Signal === "SAYS_NO_SPONSORSHIP")["Open roles"]} say they won't sponsor`,
    "Half of Stripe's postings are abroad",
  ], "chart 2 takeaways", { bullets: true, bodySize: 13 });
}
{
  const sf = T3.find((r) => r.City.startsWith("San Francisco"));
  const irv = T3.find((r) => r.City.startsWith("Irving"));
  const pct = Math.round((num(sf["Median wage"]) / num(irv["Median wage"]) - 1) * 100);
  const s = slide("CONTENT", `San Francisco pays ${pct}% more than Irving, same job`,
    "Software Developers, SOC 15-1252, the occupation with the most H-1B filings. Median certified H-1B wage in the 12 worksite cities with the most filings.");
  const colors = T3.map((r) => (r === sf || r === irv ? HEX.accent3 : HEX.accent2));
  s.addChart(pres.ChartType.bar, [{ name: "Median wage", labels: T3.map((r) => r.City), values: T3.map((r) => num(r["Median wage"])) }], {
    x: 0.4, y: 1.15, w: 6.4, h: 3.95, barDir: "bar", barGapWidthPct: 40, chartColors: colors,
    catAxisOrientation: "maxMin", showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "$#,##0",
    valAxisMinVal: 0, showLegend: false, showTitle: false, ...chartText(), valAxisHidden: true, valGridLine: { style: "none" }, objectName: "city wage chart",
    altText: "Median certified H-1B wage for Software Developers in 12 cities, San Francisco highest and Irving lowest.",
  });
  card(s, 7.0, 1.3, 2.5, 3.4, "Takeaways", [
    `${sf.City} ${sf["Median wage"]}`,
    `${irv.City} ${irv["Median wage"]}`,
    "Wage levels are set against local prevailing wages",
    "So one offer can earn more lottery entries in a lower-wage area",
  ], "chart 3 takeaways", { bullets: true, bodySize: 13 });
}

// ------------------------------------------------------------------ 7. close

newSection("Closing");
{
  const s = slide("CONTENT", "The same numbers at every stage",
    "We traced three employers from raw files to the app. Each gap between columns has a rule: other legal entities caught by the name pattern, repeated cases across files, the crosswalk adding an entity, and the app counting certified H-1B only.");
  table(s, [
    ["Employer", "Bronze rows", "Cloud SQL", "Snowflake", "App: certified H-1B", "Open postings"],
    ["Stripe", "624", "619", "619", "569", "742 (372 in the US)"],
    ["Databricks", "1,056", "1,051", "1,051", "1,028", "838 (430 in the US)"],
    ["Cognizant", "18,190", "18,203", "18,203", "18,113", "no polled board"],
  ], { x: 0.5, y: 1.3, w: 9.0, colW: [1.4, 1.2, 1.2, 1.2, 1.8, 2.2], name: "trace table" });
  caption(s, "Team-wide: 12,601 open postings in Snowflake = 12,601 rows in Cloud SQL job_posting. Details: docs/trace_3_employers.md", 3.2);
  stat(s, 0.5, 3.65, 4.3, 1.0, "57", "unit tests run in CI on every push (ingestion, crosswalk, loaders, MCP)", "tests", { bigSize: 22, bigH: 0.4, labelSize: 12 });
  stat(s, 5.2, 3.65, 4.3, 1.0, "0 failed", "of 109 data quality checks on the last build", "dq", { bigSize: 22, bigH: 0.4, labelSize: 12 });
}
{
  const s = slide("CONTENT", "Limitations and next steps",
    "Be upfront: job-board coverage of big sponsors is the main limit, and it is a finding in itself.");
  card(s, 0.5, 1.3, 4.35, 3.4, "Limitations", [
    "9 of the top 100 sponsors post on Greenhouse or Lever",
    "USCIS data ends in FY2023",
    "Title → SOC rules cover 71% of postings",
    "An LCA is a filing, not a hire",
  ], "limitations", { bullets: true, bodySize: 14 });
  card(s, 5.15, 1.3, 4.35, 3.4, "Next steps", [
    "Lottery calculator: offered wage + SOC + area → wage level → entries",
    "Add Workday and company career sites",
    "FY2020–FY2024 LCA history",
    "Fuzzy matching beyond the top 100 employers",
  ], "next steps", { bullets: true, bodySize: 14 });
}
{
  const s = slide("TITLE_DARK", "Thank you", "Questions.");
  s.addText([
    { text: "Questions?", options: { fontSize: 24, color: C.background1, breakLine: true, paraSpaceAfter: 16 } },
    { text: "github.com/haokang-uchicago/who-sponsors-h1b", options: { fontSize: 15, color: C.accent2, breakLine: true, paraSpaceAfter: 4 } },
    { text: "Xinyao Huang · Tingting Wang · Junyisun Cai · Hao Kang", options: { fontSize: 15, color: C.accent2 } },
  ], { placeholder: "body" });
}

// ------------------------------------------------------------------ write, then put our colors in the theme

async function applyTheme(file) {
  const zip = await JSZip.loadAsync(fs.readFileSync(file));
  for (const name of Object.keys(zip.files).filter((n) => /^ppt\/theme\/theme\d+\.xml$/.test(n))) {
    let xml = await zip.file(name).async("string");
    for (const [slot, hex] of Object.entries(THEME.colors)) {
      xml = xml.replace(new RegExp(`<a:${slot}>[\\s\\S]*?</a:${slot}>`), `<a:${slot}><a:srgbClr val="${hex}"/></a:${slot}>`);
    }
    xml = xml.replace(/<a:clrScheme name="[^"]*">/, `<a:clrScheme name="${THEME.name}">`);
    zip.file(name, xml);
  }
  for (const name of Object.keys(zip.files).filter((n) => /^ppt\/charts\/chart\d+\.xml$/.test(n))) {
    const xml = await zip.file(name).async("string");
    zip.file(name, xml.replace(/<c:crossesAt val="autoZero"\/>/g, '<c:crosses val="autoZero"/>'));
  }
  const flat = new JSZip(); // files only: folder entries break opening through some cloud services
  for (const [name, f] of Object.entries(zip.files)) {
    if (!f.dir) flat.file(name, await f.async("nodebuffer"), { createFolders: false });
  }
  fs.writeFileSync(file, await flat.generateAsync({ type: "nodebuffer", compression: "DEFLATE" }));
}

pres.writeFile({ fileName: OUT }).then(async () => {
  await applyTheme(OUT);
  console.log(`Wrote ${OUT}`);
});
