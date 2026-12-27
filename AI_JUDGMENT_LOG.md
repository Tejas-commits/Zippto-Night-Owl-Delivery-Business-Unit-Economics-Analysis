# AI Judgment Log — Zippto Night Owl (M7)

This log documents honestly how AI tools were used across the Zippto Night Owl analysis, how every quantitative output was independently verified, and concrete places where AI suggestions were wrong or needed human override.

---

## (a) Where AI Helped
- **Rapid read-only data profiling:** Wrote one-shot Python reconnaissance scripts to inspect all 6 CSVs (`340,249` raw rows), `cost_sheet.json`, raw city spellings, timestamp regex patterns, and refund linkage ratios before designing the pipeline.
- **SQL & pipeline scaffolding:** Drafted modular DuckDB SQL scripts (`01_staging_and_clean.sql` through `05_did_and_forecast_base.sql`) covering explicit `CROSS JOIN` store-night spines, customer × period DiD panels, and tagged Q1–Q12 queries.
- **Statistical & visualization boilerplate:** Accelerated implementation of Welch t-tests with exact Welch-Satterthwaite CIs, two-proportion z-tests, customer-clustered OLS DiD (`statsmodels`), Holt-Winters / SARIMAX holdout backtesting, Plotly figures, and ReportLab PDF layouts.
- **Guardrail engineering:** Built the pure `validate_and_limit_sql` validator and 16 parameterized SQL-injection test cases for the Gemini Text-to-DuckDB SQL chat tab.

---

## (b) How We Verified Outputs
- **Dual-engine parity (DuckDB SQL vs. independent Pandas):** Every cleaned table (M1) and every single business question Q1–Q12 (M3) was re-implemented independently in Pandas and asserted against DuckDB SQL inside `pytest` (`tests/test_cleaning.py`, `tests/test_unit_economics.py`, `tests/test_questions.py`).
- **Automated unit & reconciliation tests (43 total checks across 5 test files):**
  - Exact raw/UTC/duplicate/status row counts (`340,249` raw, `102,224` UTC, `3,702` dups, `316,981` delivered, `10,005` refunds, `8,661` cancelled).
  - Exact fixed-cost reconciliation: `store_night_spine` (`16 × 56 = 896` rows, `₹2,060,800.00`) equals the sum of order-level `night_store_cost_allocated`.
  - Arithmetic waterfall identities (`net_revenue - rider - packaging - fixed == contribution_margin`).
  - Experiment panel integrity (`42,000` users, `29,343` night orders, 100% delivery-fee compliance, all SMDs `< 0.05`, valid 95% CIs).
  - DiD panel balance (`84,000` rows, 0 nulls) and forecast non-leakage (`train_end < test_start < forecast_start`, ordered prediction intervals, exact city sum reconciliation).
  - SQL chat security (`16` unsafe SQL patterns blocked; safe `SELECT`/`WITH` enforced with `LIMIT 500`).
- **End-to-end dashboard & PDF checks:** Verified `app/streamlit_app.py` via `streamlit.testing.v1.AppTest` (0 runtime exceptions, exact KPI parity with Phase 2 SQL), verified `report/cfo_memo.pdf` is **strictly 1 page**, and registered a Unicode TTF font (`Segoe UI`) for clean `₹` rendering.

---

## (c) Concrete Places AI Was Wrong or Needed Correction

| # | Phase | Issue / Prompt Context | AI Error or Default Suggestion | What We Caught & Verified | Override / Fix Applied | Impact |
|---:|---|---|---|---|---|---|
| 1 | Recon | City spelling standardization | Initial quick mapping dict missed `BLR` and `Hyd` | Profiling reported `19,076` unmapped delivered rows (`BLR`, `Hyd`) | Added `'blr': 'Bengaluru'` and `'hyd': 'Hyderabad'`; re-verified **0** unmapped rows and **0** store/rider/customer mismatches | Exact city-level GMV & margin |
| 2 | Recon | Duplicate row removal (Q10) | Naive `df.drop_duplicates()` removes only `1,133` exact rows | `order_id` uniqueness check caught **`3,702`** duplicate pairs (`2,569` near-duplicates differing only in city spelling or UTC/IST timestamp format; `17` test dup pairs) | Deduplicate on `order_id` *after* city & IST normalization; report `3,702` total with explicit footnote (`3,685` non-test + `17` test) | Prevents silent double-counting |
| 3 | Recon | Refund day/night attribution (Q9) | Naive attribution classifies refunds using the refund row's own `created_at` | All `1,357` night-order refunds carry **DAY** timestamps; `2,946` day-order refunds carry **NIGHT** timestamps | Link `-R` refunds to parent `DELIVERED` order via `base_order_id` and inherit `orig_ts_ist` & `orig_is_night` | Correct Q9 refund rates (`2.72%` night, `1.81%` day) |
| 4 | Phase 1 | DuckDB `read_csv_auto` timezone inference | Assumed `read_csv_auto` kept `created_at` as a raw string | DuckDB 2.0 auto-cast ISO `Z` strings to host OS `TIMESTAMPTZ` (`+05:30` on Windows, which would silently shift on UTC Linux cloud!) and broke `strptime` | Pinned `types={'created_at': 'VARCHAR'}` in `01_staging_and_clean.sql` and parsed deterministically to IST | Portable across Windows & Linux cloud |
| 5 | Phase 2 | DuckDB `DECIMAL` vs `DOUBLE` typing | Wrote bare `2300.0` literal in SQL spine CTE | DuckDB inferred `DECIMAL(5,1)`, causing `TypeError: Decimal - float` in Python/Parquet assertions | Cast `CAST(2300.0 AS DOUBLE)` in `02_unit_economics.sql` and regenerated `store_night_spine.parquet` | Clean `float64` schema for Python & Streamlit |
| 6 | Phase 0 | PDF library selection on Windows | Initial plan offered `weasyprint` or `reportlab` | `weasyprint` commonly hits GTK/Pango DLL failures on Windows | Locked `reportlab` + `kaleido` PNG exports + Unicode TTF (`Segoe UI`) registration | Reliable, glyph-safe PDF generation |
| 7 | Phase 3 | Reading the headline `+14.85%` experiment lift | Stopping at the overall ITT lift looks like a clear win | Weekly novelty curve revealed lift collapsed `-4.26%/wk` (`p = 0.0022`) from `+36.57%` (W9) to **`-0.03%` (W16, `p = 0.994`)**, while variable margin/user fell `-30.96%` | Recommended **ending** blanket free night delivery despite the statistically significant pooled `+14.85%` lift | Saves margin & avoids chasing a decaying promo |
| 8 | Phase 4 | Observational "daytime halo" claim | Naive adopter comparison confuses pre-existing loyalty with causality | Night adopters had `+0.055` higher pre-launch daytime orders and actually *fell* `-0.015` post-launch | Built customer-clustered DiD + parallel-trends event study (`p = 0.121`) showing modest `+₹7.18`/user daytime VM lift that still fails to offset `-₹12.48` night loss | Honest causal verdict instead of inflated halo |
