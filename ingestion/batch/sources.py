"""Source catalog: where each raw file lives and where it lands in GCS.

URLs follow the publishers' usual patterns but DO MOVE from year to year. If a download 404s,
open the publisher page, copy the real link, and pass it with --url (or edit it here):
  DOL LCA     https://www.dol.gov/agencies/eta/foreign-labor/performance
  USCIS Hub   https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub
  OFLC wages  https://flag.dol.gov/wage-data/wage-data-downloads
"""

# (source, fy, quarter-or-None) -> (url, raw GCS key)
_LCA = "https://www.dol.gov/sites/dolgov/files/ETA/oflc/pdfs/LCA_Disclosure_Data_FY{fy}_Q{q}.xlsx"
_USCIS = "https://www.uscis.gov/sites/default/files/document/data/h1b_datahubexport-{fy}.csv"
_OFLC = "https://flag.dol.gov/sites/default/files/wage-data/ALC_Export_{year}.zip"  # verify!

# FY2025 Q1 - FY2026 Q4: two full fiscal years. FY2024 is a stretch goal (not available yet).
MVP_LCA = [(2025, 1), (2025, 2), (2025, 3), (2025, 4),
           (2026, 1), (2026, 2), (2026, 3), (2026, 4)]
MVP_USCIS = [2021, 2022, 2023]  # latest years the USCIS page publishes (checked 2026-12-06); FY2024+ not listed


def catalog():
    items = []
    for fy, q in MVP_LCA:
        items.append({"source": "dol_lca", "fy": fy, "q": q,
                      "url": _LCA.format(fy=fy, q=q),
                      "raw_key": f"raw/dol_lca/fy={fy}/q={q}/LCA_Disclosure_Data_FY{fy}_Q{q}.xlsx"})
    for fy in MVP_USCIS:
        items.append({"source": "uscis_hub", "fy": fy, "q": None,
                      "url": _USCIS.format(fy=fy),
                      "raw_key": f"raw/uscis_hub/fy={fy}/Employer_Information.csv"})
    items.append({"source": "oflc_wage", "fy": 2026, "q": None,
                  "url": _OFLC.format(year=2026),
                  "raw_key": "raw/oflc_wage/year=2026/ALC_Export.csv"})
    return items
