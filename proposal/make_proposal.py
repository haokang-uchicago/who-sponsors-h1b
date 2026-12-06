from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.units import inch

OUT = "/sessions/dreamy-epic-dirac/mnt/outputs/H1B_Final_Project_Proposal.pdf"
MAROON = colors.HexColor("#800000"); GREY = colors.HexColor("#555555"); LIGHT = colors.HexColor("#F3EDED")
LINK = "#1a4fa0"

ss = getSampleStyleSheet()
base = ParagraphStyle("base", parent=ss["Normal"], fontName="Helvetica", fontSize=10, leading=13.6, spaceAfter=6)
small = ParagraphStyle("small", parent=base, fontSize=8.5, leading=11, spaceAfter=2)
cell = ParagraphStyle("cell", parent=base, fontSize=8.9, leading=11.3, spaceAfter=0)
cellb = ParagraphStyle("cellb", parent=cell, fontName="Helvetica-Bold")
title = ParagraphStyle("title", parent=base, fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=MAROON, spaceAfter=2)
subtitle = ParagraphStyle("subtitle", parent=base, fontSize=11, leading=14, textColor=GREY, spaceAfter=2)
meta = ParagraphStyle("meta", parent=base, fontSize=9, leading=12, textColor=GREY, spaceAfter=8)
h1 = ParagraphStyle("h1", parent=base, fontName="Helvetica-Bold", fontSize=13, leading=16, textColor=MAROON, spaceBefore=8, spaceAfter=4)
bullet = ParagraphStyle("bullet", parent=base, leftIndent=14, bulletIndent=3, spaceAfter=3)
callout = ParagraphStyle("callout", parent=base, fontName="Helvetica-Oblique", fontSize=10.5, leading=14.5,
                         leftIndent=10, rightIndent=10, spaceBefore=2, spaceAfter=8, textColor=colors.HexColor("#3a0000"))

def P(t, s=base): return Paragraph(t, s)
def B(t): return Paragraph(t, bullet, bulletText="•")
def A(url, text=None): return f'<a href="{url}" color="{LINK}"><u>{text or url}</u></a>'

def table(rows, widths):
    data = [[P(c, cellb if i == 0 else cell) for c in r] for i, r in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("VALIGN", (0,0), (-1,-1), "TOP"),
        ("GRID", (0,0), (-1,-1), 0.4, colors.HexColor("#BBBBBB")),
        ("BACKGROUND", (0,0), (-1,0), LIGHT),
        ("LEFTPADDING", (0,0), (-1,-1), 5), ("RIGHTPADDING", (0,0), (-1,-1), 5),
        ("TOPPADDING", (0,0), (-1,-1), 3.5), ("BOTTOMPADDING", (0,0), (-1,-1), 3.5)]))
    return t

W = 7.0*inch
s = []
s += [P("Who Sponsors?", title),
      P("Live H-1B sponsorship intelligence for international job seekers", subtitle),
      P("Final Project Proposal &nbsp;|&nbsp; Data Engineering &nbsp;|&nbsp; University of Chicago", meta)]

# 1
s.append(P("1. Who is on the team?", h1))
s.append(P("<b>Hao Kang, Xinyao Huang, Junyisun Cai, Tingting Wang.</b> Each member will own and present one pipeline stage: "
           "ingestion &amp; streaming, operational store &amp; batch processing, warehouse &amp; data quality, or analytics &amp; serving. "
           "Stage ownership will be finalized in week 6."))

# 2
s.append(P("2. What problem are we solving?", h1))
s.append(P("About 1.18 million international students studied in the U.S. in 2024/25, nearly 300,000 of them on OPT. "
           "Most who want to keep working here need an employer that will sponsor an H-1B, yet job postings rarely say so clearly. "
           "Students spend a limited OPT clock applying to employers that never sponsor."))
s.append(P("The rules also just changed. FY2027 was the first lottery under DHS's wage-weighted selection rule: "
           "a Level IV wage gets four entries, Level I only one. A $100,000 fee now applies to certain new petitions while litigation continues. "
           "Which employer, role, city and wage level a student targets now matters more than ever."))
s.append(P("“Which open roles, right now, are at employers that have actually sponsored H-1B for this kind of job, "
           "at what wage level, and with what approval record?”", callout))
s.append(P("<b>What a good answer changes:</b> a student's application list this week, and the evidence a university career office "
           "(e.g. UChicago Career Advancement) can give every international student, instead of word of mouth."))

# 3
s.append(P("3. How do we plan to solve it?", h1))
s.append(P("We combine <b>history</b> with a <b>live signal</b>. History is seven years of Department of Labor H-1B filings (who sponsored "
           "which job, where, at what wage level) plus USCIS approval and denial counts by employer. The live signal is today's open jobs, "
           "polled every 15 minutes from the public job-board APIs of top sponsoring employers. Raw data lands in Cloud Storage, a normalized "
           "copy lives in Cloud SQL, Spark on Databricks processes the history and the job-posting stream, and a Snowflake star schema serves "
           "a Streamlit app and an MCP server for Claude."))
s.append(P("<b>Class tools:</b> Python/Requests, Google Cloud Storage, Cloud SQL (MySQL), Databricks/PySpark (incl. Structured Streaming), "
           "Snowflake, Streamlit, MCP, Git."))

# 4
s.append(P("4. What data are we using?", h1))
s.append(table([
    ["Source", "What we use", "Size / velocity"],
    [f"<b>DOL OFLC Performance Data</b><br/>{A('https://www.dol.gov/agencies/eta/foreign-labor/performance', 'dol.gov [1]')}",
     "LCA Disclosure Data and LCA Worksites files, FY2020–FY2026 Q3: employer, job title, SOC code, worksite, offered wage, wage level, case status. "
     "Also the Selected Statistics tables, to reconcile our totals.",
     "Quarterly Excel releases; hundreds of thousands of filings per year, several GB in total"],
    [f"<b>USCIS H-1B Employer Data Hub</b><br/>{A('https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub', 'uscis.gov [2]')}",
     "Initial and continuing approvals and denials by employer, fiscal year, NAICS code, state and city.",
     "CSV by fiscal year, FY2009 to FY2026 Q3"],
    [f"<b>OFLC Wage Data</b><br/>{A('https://flag.dol.gov/wage-data/wage-data-downloads', 'flag.dol.gov [3]')}",
     "Prevailing wage Levels I–IV by occupation and area, to turn an offered wage into a lottery weight.",
     "Reference tables, updated every July"],
    [f"<b>Greenhouse Job Board API</b><br/>{A('https://docs.greenhouse.io/job-board.html', 'greenhouse.io [4]')}"
     f"<br/><b>Lever Postings API</b><br/>{A('https://github.com/lever/postings-api', 'github.com [5]')}",
     "Open jobs for each target employer: title, location, description, posted/updated time. Changes become “posting opened / closed / changed” events.",
     "Public JSON, polled every 15 minutes: a continuous stream"],
], [2.15*inch, 3.2*inch, W-5.35*inch]))
s.append(Spacer(1, 4))
for i, u in enumerate(["https://www.dol.gov/agencies/eta/foreign-labor/performance",
                       "https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub",
                       "https://flag.dol.gov/wage-data/wage-data-downloads",
                       "https://docs.greenhouse.io/job-board.html (endpoint: boards-api.greenhouse.io/v1/boards/{company}/jobs)",
                       "https://github.com/lever/postings-api (endpoint: api.lever.co/v0/postings/{company})"], 1):
    url = u.split(" ")[0]
    rest = u[len(url):]
    s.append(P(f"[{i}] " + A(url) + rest, small))
s.append(Spacer(1, 6))
s.append(B("<b>Big-data rule:</b> met through the streaming clause. Job-posting events arrive continuously and are processed with Spark Structured Streaming, joined to the history."))
s.append(B("<b>Right to use:</b> DOL and USCIS files are public federal disclosure data with employer, not worker, information. Greenhouse and Lever publish these endpoints for public reading; we poll at a modest rate and follow their terms."))
s.append(B("<b>What makes it hard:</b> matching one employer across three naming systems (“STRIPE, INC.” at DOL, a name plus tax ID at USCIS, “stripe” on Greenhouse); "
           "an LCA is a filing, not a visa, so we use USCIS data for outcomes; and many of the largest sponsors do not use Greenhouse or Lever, so we will measure coverage first."))

s.append(Spacer(1, 6))
s.append(P("<b>Background sources:</b> "
           f"{A('https://www.iie.org/news/open-doors-2025-press-release/', 'IIE Open Doors 2025')}; "
           f"{A('https://www.federalregister.gov/documents/2025/12/29/2025-23853/weighted-selection-process-for-registrants-and-petitioners-seeking-to-file-cap-subject-h-1b', 'DHS weighted selection final rule (Federal Register, Dec. 29, 2025)')}; "
           f"{A('https://www.vorys.com/publication-fy-2027-h-1b-visa-lottery-updates-wage-based-weighted-selection-process-and-100-000-fee', 'Vorys, FY2027 lottery and $100,000 fee (Sept. 2026)')}.", small))

def footer(c, d):
    c.saveState(); c.setFont("Helvetica", 8); c.setFillColor(GREY)
    c.drawString(0.75*inch, 0.5*inch, "Who Sponsors? — Final Project Proposal")
    c.drawRightString(letter[0]-0.75*inch, 0.5*inch, f"Page {d.page}")
    c.setStrokeColor(MAROON); c.setLineWidth(1.2)
    c.line(0.75*inch, letter[1]-0.55*inch, letter[0]-0.75*inch, letter[1]-0.55*inch)
    c.restoreState()

doc = SimpleDocTemplate(OUT, pagesize=letter, leftMargin=0.75*inch, rightMargin=0.75*inch, topMargin=0.75*inch, bottomMargin=0.75*inch,
                        title="Who Sponsors? - Final Project Proposal", author="Hao Kang, Xinyao Huang, Junyisun Cai, Tingting Wang")
doc.build(s, onFirstPage=footer, onLaterPages=footer)
print("ok")
