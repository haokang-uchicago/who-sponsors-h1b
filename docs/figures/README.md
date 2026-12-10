# Insight charts (issue #25)

Made by `python app/make_insight_charts.py` on 2026-12-09 from the Snowflake serving layer, the same
queries the app uses. Re-run it after a data refresh. The tables below are the data behind each chart.

## 1. Wage-level mix of the 15 largest sponsors

![Wage levels](insight_1_wage_levels.png)

| Employer | Certified LCAs | Level I | Level II | Level III | Level IV | Not reported | Avg lottery entries | Median offered wage |
|---|---|---|---|---|---|---|---|---|
| NVIDIA | 4,910 | 3% | 9% | 11% | 43% | 35% | 3.44 | $187,574 |
| JPMorgan Chase | 6,730 | 3% | 10% | 14% | 43% | 30% | 3.40 | $159,100 |
| Apple | 13,503 | 2% | 12% | 13% | 32% | 41% | 3.28 | $175,800 |
| Cognizant | 18,113 | 0% | 29% | 50% | 21% | 0% | 2.92 | $109,886 |
| Meta | 12,417 | 13% | 22% | 17% | 36% | 12% | 2.86 | $210,000 |
| Fidelity Investments | 4,979 | 4% | 37% | 8% | 19% | 32% | 2.60 | $125,119 |
| Microsoft | 15,259 | 7% | 38% | 39% | 12% | 4% | 2.60 | $173,131 |
| Walmart | 6,844 | 7% | 24% | 36% | 5% | 29% | 2.54 | $146,267 |
| Google | 17,570 | 1% | 44% | 17% | 12% | 26% | 2.54 | $188,000 |
| EY (Ernst & Young) | 16,385 | 11% | 45% | 27% | 17% | 2% | 2.50 | $150,000 |
| Tesla | 6,001 | 7% | 41% | 26% | 10% | 16% | 2.47 | $150,261 |
| Deloitte | 12,627 | 17% | 39% | 7% | 26% | 11% | 2.47 | $129,688 |
| Infosys | 11,182 | 0% | 70% | 23% | 7% | 0% | 2.37 | $92,581 |
| Tata Consultancy Services (TCS) | 11,835 | 0% | 84% | 12% | 3% | 0% | 2.19 | $89,003 |
| Amazon | 47,966 | 19% | 42% | 17% | 8% | 15% | 2.16 | $158,000 |

## 2. Open roles by sponsorship signal (postings as of 2026-12-08 00:45 UTC-0800)

![Open roles](insight_2_open_roles.png)

| Signal | Meaning | Open roles | Share |
|---|---|---|---|
| STRONG | Strong: 10+ certified LCAs for the same occupation | 3,208 | 39.1% |
| SOME | Some: any for the same occupation, or 10+ overall | 4,665 | 56.8% |
| WEAK | Weak: H-1B history, but not for this kind of role | 46 | 0.6% |
| NONE | None: no certified H-1B LCA in FY2025–FY2026 | 115 | 1.4% |
| SAYS_NO_SPONSORSHIP | Posting says it will not sponsor | 180 | 2.2% |

## 3. Wages by city: Software Developers

![Cities](insight_3_cities.png)

| City | Certified LCAs | Median wage | 25th pct | 75th pct | Level III–IV share |
|---|---|---|---|---|---|
| San Francisco, CA | 8,369 | $197,101 | $170,000 | $225,000 | 52% |
| Mountain View, CA | 6,813 | $195,000 | $172,931 | $224,196 | 24% |
| San Jose, CA | 7,414 | $188,000 | $161,142 | $223,599 | 21% |
| Sunnyvale, CA | 10,356 | $186,000 | $155,000 | $212,000 | 17% |
| Bellevue, WA | 7,242 | $175,150 | $149,240 | $205,900 | 36% |
| Redmond, WA | 7,828 | $174,000 | $156,596 | $194,000 | 47% |
| New York, NY | 13,124 | $173,000 | $141,900 | $200,000 | 46% |
| Seattle, WA | 15,484 | $164,300 | $137,259 | $188,216 | 26% |
| Austin, TX | 9,732 | $139,152 | $114,754 | $163,550 | 41% |
| Charlotte, NC | 6,401 | $128,232 | $112,986 | $143,000 | 39% |
| Plano, TX | 7,468 | $120,000 | $106,000 | $149,781 | 35% |
| Irving, TX | 7,317 | $114,754 | $105,997 | $140,000 | 31% |
