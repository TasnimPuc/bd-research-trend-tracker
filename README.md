# bd-research-trend-tracker

![repo health](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/TasnimPuc/bd-rooftop-solar-calculator/main/.github/health/badge.json)

A dashboard of research trends for Bangladeshi universities, built from **OpenAlex** (CC0 open scholarly data). A GitHub Actions job refreshes the data every week. The site is static (GitHub Pages) and its UI is in Bengali.

**Live:** `https://<user>.github.io/bd-research-trend-tracker/`

## What it shows
| Panel | How it is computed (all server-side `group_by`, so it is cheap) |
|---|---|
| Publications per year since 2000 | `works?filter=institutions.country_code:bd&group_by=publication_year` |
| Open-access share | Same, with `is_oa:true` |
| Fields over the last 10 years | `group_by=primary_topic.field.id`, one call per year |
| 🚀 Rising subfields | `primary_topic.subfield.id`, last 3 complete years vs. the 3 before (minimum 40 works) |
| 🤝 Partner countries | `group_by=authorships.countries`, last 5 complete years |
| University table | `institutions?filter=country_code:bd,type:education`: works, citations, h-index, i10, 2-year mean citedness, works per year |
| University field mix | `works?filter=authorships.institutions.lineage:<id>&group_by=primary_topic.field.id` (top 40 universities) |
| 👤 Author tracker | `/authors/<id or orcid>` plus the 8 most recent works, for IDs listed in `config.toml` |

A full run makes about 70 list calls (≈ $0.007), well inside OpenAlex's free daily allowance for a key.

## Setup
1. Get a free API key at <https://openalex.org/settings/api>. Since Feb 2026 every request needs one.
2. Add it as a repo secret: **Settings → Secrets and variables → Actions → New repository secret**, name `OPENALEX_API_KEY`.
3. Move `update.yml` and `ci.yml` into `.github/workflows/`.
4. **Settings → Actions → General → Workflow permissions:** select *Read and write*.
5. **Actions → update → Run workflow.** This takes about 2–3 minutes and commits `docs/data/*.json`.
6. **Settings → Pages:** deploy from branch `main`, folder `/docs`.
7. Optional: add OpenAlex author IDs or ORCID iDs to `[authors].ids` in `config.toml`. They appear in the author tracker after the next run.

The job then runs every Monday. A keep-alive step stops GitHub from disabling the cron.

Local run:
```bash
pip install -r requirements.txt pytest
export OPENALEX_API_KEY=...            # never commit it
python -m src.pipeline                 # or: --only universities authors
python -m pytest -q                    # OpenAlex fully mocked
cd docs && python -m http.server 8000
```

## Caveats
- A paper is counted once per country or institution, even if it has several BD co-authors. University totals overlap.
- The current year is partial, because OpenAlex indexing lags. It is greyed out and excluded from trend lines.
- Institution matching and field classification are OpenAlex's own. Report errors to OpenAlex.

## Licence
Code is MIT. Data comes from [OpenAlex](https://openalex.org) (CC0); please cite: Priem, J., Piwowar, H., & Orr, R. (2022). *OpenAlex: A fully-open index of scholarly works, authors, venues, institutions, and concepts.* arXiv:2205.01833.
