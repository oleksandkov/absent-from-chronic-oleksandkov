# Project Profile: Absent from Chronic

> Edit this file freely to add or update author bios, GitHub links, contact details,
> or other RG-FIDES projects. The RAG assistant always reads this profile and also
> indexes it alongside the website pages.

## Project Overview

- **Title:** Absent from Chronic — Work Absenteeism and Chronic Health Conditions in Canada
- **Website (VPS):** https://absent-from-chronic.fidesaa.ca/content/index.html
- **GitHub Repository:** https://github.com/RG-FIDES/absent-from-chronic
- **Organization:** RG-FIDES (Research Group FIDES)
- **Research Goal:** Investigate how chronic health conditions, socio-demographic factors, health system access/behaviours, and perceived health/functional limitations relate to workplace absenteeism (days lost from work in the past 3 months) among employed Canadians aged 15–75.
- **Data Source:** Pooled Canadian Community Health Survey (CCHS) Public Use Microdata Files (PUMF), cycles 2010–2011 and 2013–2014 (final analytical sample: N = 63,843 employed non-proxy respondents with complete LOP outcome data).
- **Conceptual Framework:** Andersen Behavioral Model (Exposure: 17 chronic conditions; Predisposing: socio-demographics; Facilitating: health system & behaviours; Needs: perceived health & ADL limitations).
- **Data Privacy Note:** Raw CCHS `.sav` microdata live locally in `data-private/` and are never published on the website or accessible to this assistant. The assistant only reads public aggregated reports, documentation, and pipeline code.

## Authors & Team

*(Fill in or update GitHub handles, short bios, and public contact info below as desired.)*

1. **Marc-André Blanchette**
   - **Role:** Principal Investigator (PI) / Research Lead
   - **GitHub:** *(add link if public)*
   - **Contact / Profile:** *(add public email, institutional page, or ORCID if desired)*

2. **Andriy Koval**
   - **Role:** Methodologist / Analytics & Publishing Architecture
   - **GitHub:** https://github.com/andkov
   - **Contact / Profile:** *(add public contact or website if desired)*

3. **Oleksandr Koval**
   - **Role:** Research Software Engineer / Data Pipeline, Web Publishing & Infrastructure
   - **GitHub:** https://github.com/oleksandkov
   - **Contact / Profile:** *(add public email or website if desired)*

## Organization & Related Work

- **GitHub Organization:** https://github.com/RG-FIDES
- **Other Projects / Notes:** *(Optional: add links or short descriptions of other RG-FIDES initiatives here.)*

## How to Navigate the Repository (R Pipeline & Reproducibility)

- `manipulation/1-ferry.R` — Imports raw CCHS 2010 and 2014 `.sav` files into SQLite (`cchs-1.sqlite`) and Parquet backups.
- `manipulation/2-ellis.R` — Harmonizes cross-cycle variable aliases, applies sample exclusion criteria (age 15–75, employed in past 3 months, non-proxy, complete LOP outcome), constructs `days_absent_total` and `days_absent_chronic`, recodes Andersen-domain predictors, and writes `cchs_analytic.parquet`.
- `analysis/` — Self-contained `.R` + `.qmd` analytical report pairs:
  - `data-primer-1/` (univariate distributions & variable inclusion)
  - `eda-5/`, `eda-71/`, `eda-72/` (outcome decomposition, distribution shapes, rescaling)
  - `eda-61/` .. `eda-65/` (exposure, predisposing, facilitating, needs, missingness/Little's MCAR)
  - `model-00/`, `model-0/`, `model-1/`, `model-2/`, `model-3/` (bivariate NB models, LASSO rehearsal, full LASSO + NB selection, 17 condition-specific models, sex-stratified models)
  - `eda-81/`, `eda-82/` (interpretation and cross-frame synthesis stories)
- `_frontend-1/` — Quarto website project assembling native documentation pages and standalone analytical HTML reports.
