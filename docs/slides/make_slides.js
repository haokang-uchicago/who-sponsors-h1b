// Build the final presentation, docs/slides/who_sponsors_final.pptx, and the speakers' script, docs/slides/script.md.
// Each slide's speaker notes are its script, so the deck and the script never disagree.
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
const SCRIPT_OUT = path.join(__dirname, "script.md");
const FIG = path.join(ROOT, "docs", "figures");
const READMEFIG = path.join(ROOT, "docs", "readme");
const BATCHFIG = path.join(ROOT, "batch", "figures");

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
    { text: { text: "Who Sponsors? · Cloud-Native Data Engineering (ADSP 31011) · University of Chicago", options: FOOTER } },
  ],
  slideNumber: { x: 9.0, y: 5.2, w: 0.5, h: 0.3, fontSize: 9, color: C.accent6, align: "right" },
});

let section = "";
const SCRIPT = []; // one entry per slide: who says what, and for how long
function slide(master, title, speaker, secs, notes) {
  const s = pres.addSlide({ masterName: master, sectionTitle: section });
  s.addText(title, { placeholder: "title" });
  SCRIPT.push({ n: SCRIPT.length + 1, title, speaker, secs, notes });
  s.addNotes(`${speaker} · about ${secs} s\n\n${notes}`);
  if (master === "CONTENT") {
    s.addText(speaker, { x: 6.6, y: 5.2, w: 2.3, h: 0.3, fontSize: 9, color: C.accent6, align: "right", margin: 0, isTextBox: true, objectName: "speaker" });
  }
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

function pngSize(file) {
  const png = fs.readFileSync(file);
  return [png.readUInt32BE(16), png.readUInt32BE(20)]; // PNG header: width, height
}
// place a PNG inside a box, keeping its aspect ratio, centered
function picture(s, file, x, y, w, h, altText, name) {
  const [pw, ph] = pngSize(file);
  let iw = w, ih = (w * ph) / pw;
  if (ih > h) { ih = h; iw = (h * pw) / ph; }
  s.addImage({ path: file, x: x + (w - iw) / 2, y: y + (h - ih) / 2, w: iw, h: ih, altText, objectName: name });
}

const X = "Xinyao Huang", TW = "Tingting Wang", J = "Junyisun Cai", H = "Hao Kang";

// ------------------------------------------------------------------ 1. opening (Xinyao)

newSection("Opening");
{
  const s = slide("TITLE_DARK", "Who Sponsors?", X, 12,
    "Hi, we're Xinyao, Tingting, Junyisun and Hao. This is Who Sponsors?, our final project. I'll start with the problem, and then each of us shows the part we built.");
  s.addText([
    { text: "H-1B sponsorship intelligence for international job seekers", options: { breakLine: true, paraSpaceAfter: 18 } },
    { text: "Xinyao Huang · Tingting Wang · Junyisun Cai · Hao Kang", options: { fontSize: 15, color: C.background1, breakLine: true, paraSpaceAfter: 4 } },
    { text: "Cloud-Native Data Engineering (ADSP 31011) · University of Chicago · December 2026", options: { fontSize: 13, color: C.accent2 } },
  ], { placeholder: "body" });
}
{
  const s = slide("CONTENT", "Job postings rarely say who sponsors H-1B", X, 40,
    "Most international students who want to work here after school need an H-1B visa, so an employer has to sponsor them. But job postings almost never say if the company sponsors. And the lottery now depends on wage level: a Level IV wage gets four entries, a Level I wage gets one. So our question is on the right: which open jobs are at companies that really sponsored this kind of job, at what wage level, and how often were they approved?");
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
  const s = slide("CONTENT", "Four stages from raw filings to an answer", X, 45,
    "Here is the whole pipeline. On the left are our inputs: government files, and job boards we checked every 15 minutes. Then four stages, one person each. Stage 1 puts everything in Google Cloud Storage and turns the job boards into a stream. Stage 2 cleans the data and gives each company one id. Stage 3 builds the warehouse in Snowflake and checks it. Stage 4 serves it to an app and to Claude. We agreed on the data format first, so all four of us could work at the same time.");
  const srcs = [["DOL LCA", "1.15M rows, FY2025–26"], ["USCIS Data Hub", "154K rows, FY2021–23"], ["OFLC wages", "449K rows, 2025–26"], ["Job boards", "55 boards, every 15 min"]];
  srcs.forEach(([t, b], i) => card(s, 0.35, 1.2 + i * 0.92, 1.55, 0.8, t, b, `source ${i + 1}`, { titleSize: 11, bodySize: 9 }));
  arrow(s, 1.92, 2.95, 2.1, 2.95, "sources to stage 1");
  const stages = [
    ["1 Ingest + stream", "Xinyao", ["GCS raw → bronze", "Poller on GCE", "Structured Streaming → events"]],
    ["2 Clean + match", "Tingting", ["PySpark on Databricks", "Crosswalk: 200K names → 146K ids", "Cloud SQL, 8 tables"]],
    ["3 Warehouse + DQ", "Junyisun", ["Snowflake star schema", "3 serving views", "109 checks, DOL match"]],
    ["4 Serve", "Hao", ["One read-only query layer", "Streamlit app", "MCP server, 5 tools"]],
  ];
  const fills = [HEX.lt2, "DBE9FB", "B6D5F8", HEX.accent1];
  stages.forEach(([t, who, b], i) => {
    const x = 2.12 + i * 1.55;
    card(s, x, 1.2, 1.42, 3.55, t, [who, ...b], `stage ${i + 1}`, {
      titleSize: 11, bodySize: 9.5, fill: fills[i], titleColor: i === 3 ? C.background1 : C.text2, bodyColor: i === 3 ? C.background1 : C.text1,
    });
    if (i < 3) arrow(s, x + 1.43, 2.95, x + 1.54, 2.95, `stage arrow ${i + 1}`);
  });
  arrow(s, 8.21, 2.95, 8.4, 2.95, "stage 4 to answers");
  card(s, 8.42, 1.2, 1.25, 1.7, "Streamlit app", "5 pages, read-only", "answer app", { titleSize: 11, bodySize: 8.5 });
  card(s, 8.42, 3.05, 1.25, 1.7, "Claude", "through the MCP server", "answer claude", { titleSize: 11, bodySize: 8.5 });
  caption(s, "Stages hand off only through the schemas and paths in docs/data_contracts.md", 4.85);
}
{
  const s = slide("CONTENT", "Four public sources, one of them a stream", X, 40,
    "We use four public sources. Three come from the government: DOL's LCA files, which list every H-1B wage filing; USCIS approvals and denials; and prevailing wages. The government sites block scripts, so we download these files by hand and upload them with a script that checks every file. The fourth source is job postings from the Greenhouse and Lever APIs. They are free and need no key. This stream is our big data: 55 boards every 15 minutes, over 5,000 requests a day, processed with Spark Structured Streaming.");
  table(s, [
    ["Source", "What it gives us", "How we get it, and may we use it", "Volume"],
    ["DOL LCA disclosures", "Every H-1B wage filing: employer, job, worksite, wage, wage level", "Quarterly Excel, browser download; public domain", "1,150,411 rows, FY2025–26"],
    ["USCIS Employer Data Hub", "Approvals and denials per employer", "Annual CSV, browser download; public domain", "154,121 rows, FY2021–23"],
    ["OFLC prevailing wages", "Wage level thresholds per job and area", "Annual CSV; public domain", "449,440 rows, 2025–26"],
    ["Greenhouse + Lever boards", "Open postings at 55 employers", "Public APIs, no key; polled every 15 minutes", "18,714 events"],
  ], { x: 0.5, y: 1.25, w: 9.0, colW: [1.9, 2.9, 2.6, 1.6], fontSize: 11, name: "sources table" });
  caption(s, "Big data: a continuous stream (about 5,280 API requests a day) processed with Spark Structured Streaming on Databricks.", 4.55);
}

// ------------------------------------------------------------------ 2. stage 1 (Xinyao)

newSection("Stage 1: Ingestion and streaming");
{
  const s = slide("CONTENT", "Every source lands in one bucket", X, 40,
    "Everything lands in one bucket. Raw keeps each file exactly as we got it. Bronze turns it into parquet and keeps every column as text, so nothing is lost. For the job boards, a small VM saves each board every 15 minutes. A streaming job on Databricks compares each new copy with the last one and writes three kinds of events: opened, changed and closed. Running it twice never makes duplicates. The stream ran from December 6 to December 8, when Databricks Free Edition stopped our jobs, so the app shows that snapshot.");
  badge(s, 1);
  const steps = [
    ["raw/", ["DOL LCA, 8 quarterly files", "USCIS Hub, OFLC wages", "Job-board JSON, one file per poll"]],
    ["bronze/", ["Parquet, every column a string", "Nothing lost before cleaning", "Read by batch and by Snowflake"]],
    ["silver/", ["Structured Streaming diff per board", "OPENED / CHANGED / CLOSED events", "Deterministic ids: replay-safe"]],
  ];
  steps.forEach(([t, b], i) => {
    card(s, 0.5 + i * 3.1, 1.3, 2.7, 2.9, t, b, `layer ${t}`, { bullets: true, titleSize: 18 });
    if (i < 2) arrow(s, 3.22 + i * 3.1, 2.75, 3.58 + i * 3.1, 2.75, `arrow ${i + 1}`);
  });
  caption(s, "Poller: GCE e2-micro, cron every 15 minutes · Stream: scheduled Databricks job, 2026-12-06 to 2026-12-08, then a snapshot", 4.4);
}
{
  const s = slide("CONTENT", "What the postings looked like, and what it changed", X, 50,
    "Before building on the postings, I looked at the data, and four things changed our design. One: a third of the 12,601 open jobs are only outside the US, like London. H-1B doesn't apply there, so the app hides them. Two: 98% have no salary, so we take wages from the LCA filings instead. Three: about 29% of job titles don't match an occupation code, so those use the company's overall record. Four: three boards make most of the changed events, so we only use opened and closed to decide if a job is open. Now Tingting will show how we cleaned the government data.");
  badge(s, 1);
  table(s, [
    ["What we found in 12,601 open postings", "What it changed"],
    ["4,387 (35%) are only outside the US", "Location filter: US / outside / unclear; outside hidden by default"],
    ["98% have no salary range", "Never rank on posted pay; wages come from the LCA filings"],
    ["29% of titles map to no occupation (SOC)", "Fall back to the employer's overall H-1B record"],
    ["3 boards make 87% of CHANGED events", "Open or closed depends only on OPENED and CLOSED"],
    ["Top 10 of 55 boards hold 43% of postings", "Rank by H-1B record, never by board size"],
  ], { x: 0.5, y: 1.25, w: 9.0, colW: [4.0, 5.0], fontSize: 12, name: "posting eda" });
  caption(s, "Full profile: ingestion/EDA.md", 4.55);
}

// ------------------------------------------------------------------ 3. stage 2 (Tingting)

newSection("Stage 2: Batch and operational store");
{
  const s = slide("CONTENT", "Clean once, and one id per employer", TW, 45,
    "Thanks, Xinyao. My part cleans the data. PySpark turns every wage into a yearly amount and keeps one row per case. If counts or keys look wrong, the run stops instead of loading bad data. The hardest problem in the project was company names. The government files and the job boards have no shared id, and one company uses many names: Amazon alone has 55. So we built a crosswalk. Names are grouped by rules first, and then we checked the top sponsors by hand. Now every company has one id.");
  badge(s, 2);
  card(s, 0.5, 1.3, 3.6, 3.2, "PySpark cleaning", ["bronze → 7 silver tables", "Wages annualized (hour × 2080)", "One row per case, latest file wins", "Fails the run on bad counts or keys"], "cleaning", { bullets: true });
  table(s, [
    ["Raw names", "Our employer_id"],
    ["Amazon.com Services, AWS, … (55 names)", "amazon"],
    ["Stripe, Inc. + Stripe, LLC (same FEIN)", "stripe"],
    ["Instacart board + Maplebear Inc. filings", "instacart"],
    ["SoFi board + Social Finance, LLC filings", "sofi"],
  ], { x: 4.4, y: 1.3, w: 5.1, colW: [3.5, 1.6], fontSize: 12, name: "crosswalk examples" });
  caption(s, "200,373 raw names → 146,045 employer ids · crosswalk checked by hand for the top 100 sponsors", 4.55);
}
{
  const s = slide("CONTENT", "What the raw LCA files looked like", TW, 45,
    "This is what the raw LCA data looked like. The chart shows offered wages by level, on a log scale, and Level II is the most common. The files are mostly complete. The main gap is the wage level: 9.2% of cases don't have one, so we leave it empty and never guess. About 1,800 wages are over a million dollars. Most are typing mistakes, a yearly salary in an hourly box. We keep them, because they barely change the medians. And 13,233 cases show up in two files, so we keep the newest one.");
  badge(s, 2);
  picture(s, path.join(BATCHFIG, "eda_wage_by_level.png"), 0.4, 1.2, 5.6, 3.3,
    "Histogram of annualized offered wage by wage level on a log scale: Level I median $84K, II $110K, III $138K, IV $167K.", "wage by level chart");
  card(s, 6.2, 1.25, 3.3, 3.3, "Found → what the cleaning does", [
    "9.2% have no wage level → kept empty, never guessed",
    "1,792 offers above $1M, mostly unit errors → kept and flagged",
    "13,233 cases in two files → latest file wins",
    "A column renamed between files → both names accepted",
  ], "lca eda", { bullets: true, bodySize: 12, titleSize: 14 });
  caption(s, "Full profile: batch/EDA.md", 4.75);
}
{
  const s = slide("CONTENT", "Cloud SQL: a normalized operational store", TW, 40,
    "The clean data goes into Cloud SQL, our operational database. It has eight MySQL tables with primary and foreign keys, and it uses the same company id as the warehouse. Job postings sync in from the stream. Snowflake is built from the same files with the same rules, so the two match: 1,137,178 LCA cases in both, and the three companies we traced, Stripe, Databricks and Cognizant, match exactly. Next, Junyisun will show the warehouse.");
  badge(s, 2);
  picture(s, path.join(BATCHFIG, "cloudsql_er.png"), 0.4, 1.2, 6.2, 3.4,
    "Entity-relationship diagram of the 8 Cloud SQL tables with primary keys, foreign keys and row counts.", "cloud sql er diagram");
  stat(s, 6.8, 1.25, 2.7, 1.55, "1,137,178", "LCA cases, the same in Cloud SQL and Snowflake", "lca match", { bigSize: 22, bigH: 0.5, labelSize: 12 });
  stat(s, 6.8, 2.95, 2.7, 1.6, "619 · 1,051 · 18,203", "Stripe, Databricks, Cognizant: equal in both", "trace match", { bigSize: 16, bigH: 0.5, labelSize: 12 });
}

// ------------------------------------------------------------------ 4. stage 3 (Junyisun)

newSection("Stage 3: Warehouse and data quality");
{
  const s = slide("CONTENT", "Three layers: staging, a star schema, serving views", J, 35,
    "Thanks, Tingting. The warehouse has three layers. Staging loads every file as text and counts the rows. MART is a star schema: three fact tables, for LCA cases, USCIS results and posting events, and five dimensions, like employer, occupation and location. On top are three views. The app and Claude read only these views, with a read-only user. One command builds and checks everything.");
  badge(s, 3);
  const layers = [
    ["STAGING", ["Files loaded as strings", "LOAD_AUDIT: row count per file", "Posting events load incrementally"]],
    ["MART", ["3 facts: LCA case, USCIS outcome, posting event", "5 dimensions: employer, occupation, geography, date, wage level"]],
    ["Serving views", ["Employer sponsor profile", "Open roles with history and a signal", "DQ reconciliation with DOL"]],
  ];
  layers.forEach(([t, b], i) => {
    card(s, 0.5 + i * 3.1, 1.3, 2.7, 3.0, t, b, `layer ${t}`, { bullets: true, titleSize: 18 });
    if (i < 2) arrow(s, 3.22 + i * 3.1, 2.8, 3.58 + i * 3.1, 2.8, `layer arrow ${i + 1}`);
  });
  caption(s, "One command: python snowflake/warehouse.py all · the app and Claude read as a separate read-only user", 4.5);
}
{
  const s = slide("CONTENT", "FY2026 matches DOL exactly; 0 of 109 checks fail", J, 45,
    "To trust our numbers, we compare them with DOL's own published totals. At first we were off by thousands every quarter. The reason was a rule DOL doesn't write down: a case that was certified and later withdrawn only counts if both happened in the same fiscal year. With that rule, FY2026 matches DOL exactly, every quarter. FY2025 Q1 is off by less than 2%, so we flag it as a warning and don't change the data. Every build runs 109 checks: 105 pass, 4 are warnings, and none fail.");
  badge(s, 3);
  s.addShape(S.roundRect, { x: 0.5, y: 1.3, w: 3.7, h: 3.2, rectRadius: 0.08, fill: { color: C.text2 }, line: { type: "none" }, objectName: "rule card" });
  s.addText([
    { text: "The undocumented rule", options: { bold: true, fontSize: 15, color: C.accent2, breakLine: true, paraSpaceAfter: 8 } },
    { text: "\"Certified - Withdrawn\" counts as certified only if both happened in the same fiscal year", options: { fontSize: 14, color: C.background1, breakLine: true, paraSpaceAfter: 12 } },
    { text: "Before: off by thousands every quarter. After: FY2026 exact in every quarter.", options: { fontSize: 13, italic: true, color: C.accent2 } },
  ], { x: 0.75, y: 1.5, w: 3.2, h: 2.8, valign: "top", margin: 0, isTextBox: true, objectName: "rule text" });
  table(s, [
    ["Period", "Certified, DOL / ours", "Status"],
    ["FY2026, full year", "517,856 / 517,856", "Exact"],
    ["FY2025 Q2–Q4", "463,464 / 463,464", "Exact"],
    ["FY2025 Q1", "98,041 / 99,774", "+1.8%, warn"],
  ], { x: 4.5, y: 1.3, w: 5.0, colW: [1.6, 2.1, 1.3], fontSize: 12, name: "reconciliation" });
  stat(s, 4.5, 3.05, 5.0, 1.45, "105 pass · 4 warn · 0 fail", "109 data quality checks after every build", "dq result", { bigSize: 22, bigH: 0.5, labelSize: 12 });
}
{
  const s = slide("CONTENT", "Fast on the smallest warehouse, and repeatable", J, 45,
    "Everything runs on the smallest Snowflake warehouse, which turns off after 60 seconds idle. A full rebuild takes about five minutes, mostly loading files. Every app query finishes in under two and a half seconds. The main table is small enough that clustering wouldn't help. Rebuilds are repeatable: two builds give the same result, after we fixed a tie that renamed about 1,700 companies. For history, we keep every posting change as an event, which does the job of an SCD Type 2 table. Now Hao will show how people use it.");
  badge(s, 3);
  const cards = [
    ["~5 min", "full rebuild on X-Small (275–293 s); SQL under 1 minute"],
    ["< 2.5 s", "every serving query, result cache off"],
    ["8", "micro-partitions in FACT_LCA: no clustering key needed"],
    ["Identical", "hashes for two builds, after fixing a MODE() tie"],
  ];
  cards.forEach(([big, label], i) => stat(s, 0.5 + i * 2.3, 1.3, 2.1, 2.2, big, label, `perf ${i + 1}`, { bigSize: 24, bigH: 0.6, labelSize: 12 }));
  card(s, 0.5, 3.7, 9.0, 0.85, null, "History: every posting change is a row in FACT_JOB_POSTING_EVENT (what SCD Type 2 would give); DIM_EMPLOYER is Type 1, with old spellings kept in the alias bridge.", "history", { bodySize: 12 });
}

// ------------------------------------------------------------------ 5. stage 4 (Hao)

newSection("Stage 4: Analytics and serving");
{
  const s = slide("CONTENT", "The app: open roles ranked by sponsorship history", H, 55,
    "Thanks, Junyisun. My part turns the warehouse into answers. All our SQL is in one module, and both the app and Claude use it, so they always show the same numbers. On the left is our app's Open Roles page: 7,873 open roles at companies with a strong or some sponsorship record. Each job is ranked by how often this company sponsored this kind of job, with the median wage. You can search by title, state or employer. On the right is Stripe's profile in the app: 569 certified H-1B filings in two years, 2.86 lottery entries on average, and every first-time petition was approved from 2021 to 2023.");
  badge(s, 4);
  const flow = [
    ["Snowflake views", C.background2, C.text1],
    ["app/queries.py: one query layer", C.text2, C.background1],
    ["Streamlit app, 5 pages", C.background2, C.text1],
    ["MCP server, 5 tools", C.background2, C.text1],
  ];
  const fx = [0.5, 2.55, 5.25, 7.45], fw = [1.75, 2.4, 1.9, 2.05];
  flow.forEach(([t, fill, color], i) => {
    s.addShape(S.roundRect, { x: fx[i], y: 1.15, w: fw[i], h: 0.42, rectRadius: 0.06, fill: { color: fill }, line: { type: "none" }, objectName: `flow ${i + 1} box` });
    s.addText(t, { x: fx[i], y: 1.15, w: fw[i], h: 0.42, align: "center", valign: "middle", fontSize: 12, bold: i === 1, color, margin: 0, isTextBox: true, objectName: `flow ${i + 1} text` });
  });
  arrow(s, 2.27, 1.36, 2.53, 1.36, "views to queries");
  arrow(s, 4.97, 1.36, 5.23, 1.36, "queries to app");
  s.addText("+", { x: 7.15, y: 1.15, w: 0.3, h: 0.42, align: "center", valign: "middle", fontSize: 16, bold: true, color: C.accent6, margin: 0, isTextBox: true, objectName: "app and mcp" });
  picture(s, path.join(READMEFIG, "app-open-roles.png"), 0.4, 1.75, 5.2, 2.9,
    "Open Roles page: matching US roles, each with a sponsorship signal, the employer's certified LCAs for the same occupation and the median H-1B wage.", "open roles screenshot");
  s.addText("Employer Profile: Stripe", { x: 5.85, y: 1.75, w: 3.7, h: 0.3, fontSize: 13, bold: true, color: C.text2, fontFace: THEME.headFontFace, margin: 0, isTextBox: true, objectName: "stripe heading" });
  [["569", "certified H-1B LCAs, FY2025–FY2026"], ["2.86", "average lottery entries per filing"], ["100%", "USCIS initial approvals, FY2021–FY2023"]]
    .forEach(([big, label], i) => stat(s, 5.85, 2.1 + i * 0.86, 3.7, 0.78, big, label, `stripe stat ${i + 1}`, { bigH: 0.34, bigSize: 20, labelSize: 11 }));
  caption(s, "Left: the Open Roles page, roles at employers with a strong or some record · Right: numbers from Stripe's Employer Profile page", 4.75);
}
{
  const s = slide("CONTENT", "Claude answers from the warehouse, through MCP", H, 45,
    "Claude can use the same data through our MCP server. Here we asked: is Stripe a good bet for H-1B sponsorship for a backend engineer? Claude called three of our read-only tools: it found Stripe, read its record, and listed its open backend jobs. The answer uses real numbers from our warehouse: filings went up from 271 to 298 a year, most are at senior wage levels, and there are four open US backend jobs. It also says which years each number covers.");
  badge(s, 4);
  picture(s, path.join(READMEFIG, "answer-light.png"), 0.4, 1.2, 9.2, 2.2,
    "Claude calls find_employer, employer_profile and list_open_roles for the Stripe question; each runs one parameterized query on the Snowflake serving views.", "claude answer flow");
  const notes = [
    ["5 tools, read-only", "bounded queries, never free-form SQL"],
    ["Fiscal years on every number", "the server tells Claude an LCA is a filing, not a hire"],
    ["Same SQL as the app", "the app and Claude cannot disagree"],
  ];
  notes.forEach(([t, b], i) => card(s, 0.5 + i * 3.05, 3.6, 2.9, 0.95, t, b, `mcp point ${i + 1}`, { titleSize: 13, bodySize: 11 }));
}

// ------------------------------------------------------------------ 6. findings (Hao)

newSection("Findings");
{
  const sf = T3.find((r) => r.City.startsWith("San Francisco"));
  const irv = T3.find((r) => r.City.startsWith("Irving"));
  const pct = Math.round((num(sf["Median wage"]) / num(irv["Median wage"]) - 1) * 100);
  const share = (sig) => `${Math.round(parseFloat(T2.find((r) => r.Signal === sig).Share))}%`;
  const top = T1[0], low = T1[T1.length - 1];
  const s = slide("CONTENT", "The job, the employer and the city all matter", H, 55,
    `Now three findings. First: 99% of open US jobs are at companies that sponsor H-1B, but only ${share("STRONG")} are at companies with a strong record for that same job. A company that sponsors is not the same as a company that sponsors your job. Second: the company matters for the lottery. Among the 15 biggest sponsors, ${top.Employer} averages ${Number(top["Avg lottery entries"]).toFixed(1)} entries per filing and ${low.Employer} ${Number(low["Avg lottery entries"]).toFixed(1)}, because they pay at different levels. Third: for the same job, software developer, the median H-1B wage is ${pct}% higher in San Francisco than in Irving, Texas.`);
  const colX = [0.4, 3.5, 6.6], colW = 3.0;
  const heads = [
    ["99% vs " + share("STRONG"), "of US roles at H-1B filers, vs at employers with a strong record for that job"],
    [`${Number(top["Avg lottery entries"]).toFixed(1)} vs ${Number(low["Avg lottery entries"]).toFixed(1)}`, `average lottery entries per filing, ${top.Employer} vs ${low.Employer}`],
    [`+${pct}%`, "median Software Developer wage, San Francisco vs Irving, TX"],
  ];
  heads.forEach(([big, label], i) => stat(s, colX[i], 1.15, colW, 1.05, big, label, `finding ${i + 1}`, { bigH: 0.42, bigSize: 24, labelSize: 11 }));
  const small = { ...chartText(), catAxisLabelFontSize: 8, dataLabelFontSize: 8, valAxisHidden: true, valGridLine: { style: "none" }, showLegend: false, showTitle: false };
  const shortSig = { STRONG: "Strong", SOME: "Some", WEAK: "Weak", NONE: "None", SAYS_NO_SPONSORSHIP: "Says no" };
  s.addChart(pres.ChartType.bar, [{ name: "Open roles", labels: T2.map((r) => shortSig[r.Signal]), values: T2.map((r) => num(r["Open roles"])) }], {
    x: colX[0], y: 2.3, w: colW, h: 2.75, barDir: "bar", barGapWidthPct: 45, chartColors: [HEX.accent1, HEX.accent1, HEX.accent2, HEX.accent2, HEX.accent5],
    catAxisOrientation: "maxMin", showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "#,##0", ...small, catAxisLabelFontSize: 10, dataLabelFontSize: 10,
    objectName: "open roles chart", altText: "Open US roles by sponsorship signal: strong, some, weak, none, says no sponsorship.",
  });
  const shortName = (e) => e.replace("Tata Consultancy Services (TCS)", "TCS").replace("EY (Ernst & Young)", "EY");
  s.addChart(pres.ChartType.bar, [{ name: "Avg lottery entries", labels: T1.map((r) => shortName(r.Employer)), values: T1.map((r) => Number(r["Avg lottery entries"])) }], {
    x: colX[1], y: 2.3, w: colW, h: 2.75, barDir: "bar", barGapWidthPct: 35, chartColors: [HEX.accent1],
    catAxisOrientation: "maxMin", showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "0.00", valAxisMinVal: 0, ...small,
    objectName: "lottery entries chart", altText: "Average lottery entries per filing for the 15 largest H-1B sponsors, from NVIDIA highest to Amazon lowest.",
  });
  s.addChart(pres.ChartType.bar, [{ name: "Median wage", labels: T3.map((r) => r.City.replace(/, [A-Z]{2}$/, "")), values: T3.map((r) => num(r["Median wage"]) / 1000) }], {
    x: colX[2], y: 2.3, w: colW, h: 2.75, barDir: "bar", barGapWidthPct: 35, chartColors: T3.map((r) => (r === sf || r === irv ? HEX.accent3 : HEX.accent2)),
    catAxisOrientation: "maxMin", showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: '"$"#,##0"K"', valAxisMinVal: 0, ...small,
    objectName: "city wage chart", altText: "Median certified H-1B wage for Software Developers in 12 cities, San Francisco highest and Irving lowest.",
  });
}

// ------------------------------------------------------------------ 7. close (Hao)

newSection("Closing");
{
  const s = slide("CONTENT", "The same numbers at every stage, and the limits", H, 30,
    "We traced three companies from the raw files all the way to the app, and every difference between stages has a known reason. 57 tests run on every push. The main limits: only 9 of the top 100 sponsors use a public job board, and the job data stops on December 8. That's Who Sponsors? Thank you. The code, the report and all our analysis are in our GitHub repository.");
  table(s, [
    ["Employer", "Bronze rows", "Cloud SQL", "Snowflake", "App: certified H-1B", "Open postings"],
    ["Stripe", "624", "619", "619", "569", "742 (372 in the US)"],
    ["Databricks", "1,056", "1,051", "1,051", "1,028", "838 (430 in the US)"],
    ["Cognizant", "18,190", "18,203", "18,203", "18,113", "no polled board"],
  ], { x: 0.5, y: 1.15, w: 9.0, colW: [1.4, 1.2, 1.2, 1.2, 1.8, 2.2], fontSize: 11, name: "trace table" });
  card(s, 0.5, 2.6, 4.35, 1.55, "Checks", ["57 unit tests in CI on every push", "109 data quality checks, 0 fail", "Trace: docs/trace_3_employers.md"], "checks", { bullets: true, bodySize: 12, titleSize: 14 });
  card(s, 5.15, 2.6, 4.35, 1.55, "Limits", ["9 of the top 100 sponsors post on Greenhouse or Lever", "Postings: a snapshot from Dec 8; USCIS ends FY2023", "An LCA is a filing, not a hire"], "limits", { bullets: true, bodySize: 12, titleSize: 14 });
  s.addShape(S.roundRect, { x: 0.5, y: 4.3, w: 9.0, h: 0.6, rectRadius: 0.08, fill: { color: C.text2 }, line: { type: "none" }, objectName: "thank you band" });
  s.addText([
    { text: "Thank you   ", options: { bold: true, fontSize: 18, color: C.background1, fontFace: THEME.headFontFace } },
    { text: "github.com/haokang-uchicago/who-sponsors-h1b · report, slides, EDA and runbooks in the repository", options: { fontSize: 12, color: C.accent2 } },
  ], { x: 0.7, y: 4.3, w: 8.6, h: 0.6, valign: "middle", margin: 0, isTextBox: true, objectName: "thank you text" });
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

// ------------------------------------------------------------------ the speakers' script

function writeScript() {
  const mmss = (secs) => `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}`;
  const total = SCRIPT.reduce((a, x) => a + x.secs, 0);
  const speakers = [...new Set(SCRIPT.map((x) => x.speaker))];
  const out = [
    "# Presentation script",
    "",
    `Generated by \`docs/slides/make_slides.js\` together with the deck; edit the notes there, not here. ${SCRIPT.length} slides, about ${mmss(total)} in total (the recording may run up to 15:00).`,
    "Each speaker's part is below, with the slides it covers. Read it in your own words; the numbers are the ones on the slides.",
    "",
    "| Speaker | Slides | Time |",
    "|---|---|---|",
  ];
  for (const who of speakers) {
    const mine = SCRIPT.filter((x) => x.speaker === who);
    out.push(`| ${who} | ${mine[0].n}–${mine[mine.length - 1].n} | ${mmss(mine.reduce((a, x) => a + x.secs, 0))} |`);
  }
  let clock = 0;
  for (const who of speakers) {
    out.push("", `## ${who}`, "");
    for (const x of SCRIPT.filter((y) => y.speaker === who)) {
      clock = SCRIPT.filter((y) => y.n < x.n).reduce((a, y) => a + y.secs, 0);
      out.push(`**Slide ${x.n}: ${x.title}** (starts at ${mmss(clock)}, about ${x.secs} s)`, "", x.notes, "");
    }
  }
  fs.writeFileSync(SCRIPT_OUT, out.join("\n").replace(/\n{3,}/g, "\n\n").trimEnd() + "\n");
}

pres.writeFile({ fileName: OUT }).then(async () => {
  await applyTheme(OUT);
  writeScript();
  console.log(`Wrote ${OUT} and ${SCRIPT_OUT}`);
});
