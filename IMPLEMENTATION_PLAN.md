# Zippto Night Owl — Implementation Plan

> **Status:** Planning (awaiting approval before writing any application code)  
> **Dataset:** Zippto Night Owl v1.1 (`README.md`, `questions.md`, `cost_sheet.json`, 6 CSVs; note: `problem_statement.md` is not present in this workspace)  
> **Target Stack:** DuckDB + Python (`pandas`, `numpy`, `scipy`, `statsmodels`, `plotly`), `pytest`, Streamlit (Community Cloud), Gemini API (`google-genai`) for read-only Text-to-DuckDB SQL chat

---

## 1. Quick Data Reconnaissance Summary

Findings below are from read-only profiling of every file currently in the workspace (zero raw files modified).

### 1.1 File Inventory & Row Counts
| File | Rows | Cols | Exact Full-Row Dups | Nulls |
|---|---:|---:|---:|---|
| `orders.csv` | 340,249 | 15 | 1,133 | `promo_code`: 280,899; `delivered_minutes`: 18,921 (all `CANCELLED` + `REFUNDED` rows) |
| `customers.csv` | 42,000 | 3 | 0 | None |
| `stores.csv` | 28 | 3 | 0 | None |
| `riders.csv` | 240 | 2 | 0 | None |
| `experiment_assignment.csv` | 42,000 | 3 | 0 | None |
| `cost_rider_by_hour.csv` | 24 | 2 | 0 | None |
| `cost_sheet.json` | — | — | — | 3 cost parameters + formula notes |

### 1.2 Environment Package Status
- **Already installed:** `pandas 3.1.0`, `numpy 2.5.4`, `scipy 1.18.1`, `matplotlib 3.11.2`, `google-genai`, `python-dotenv`.
- **To install in Phase 0:** `duckdb`, `statsmodels`, `plotly`, `streamlit`, `pytest`, `pyarrow`, `kaleido`, and `reportlab` (avoiding `weasyprint` on Windows to prevent GTK/Pango DLL issues).

### 1.3 Data Quality Issues & Schema Quirks Observed
1. **City Spelling Variants (13 raw values → 4 canonical cities):**
   - `Bengaluru`: `'Bengaluru'` (80,300), `'bengaluru '` (11,624, trailing space), `'Bangalore'` (11,578), `'BLR'` (11,501)
   - `Mumbai`: `'Mumbai'` (72,839), `'Bombay'` (15,687), `'mumbai'` (15,577)
   - `Gurugram`: `'Gurugram'` (42,640), `'Gurgaon'` (9,228), `'gurugram'` (9,088)
   - `Hyderabad`: `'Hyderabad'` (42,111), `'hyderabad '` (9,041, trailing space), `'Hyd'` (9,035)
   - After trimming, lowercasing, and mapping all 9 variants (including `BLR` and `Hyd`), **0 unmapped values** remain and **0 city mismatches** exist against `stores.csv`, `riders.csv`, or `customers.csv`.

2. **Exact vs. Near-Duplicate `order_id`s (CRITICAL):**
   - **Exact full-row duplicates:** 1,133 rows.
   - **Duplicate `order_id` rows (`keep='first'`):** **3,702 rows** (7,404 participating rows; every duplicated `order_id` has multiplicity **2**).
   - **Why the gap (2,569 pairs)?** Near-duplicates of the same order ingested either:
     - across `source_system` (`app` IST vs `legacy_pos` UTC — e.g., `O0043043`: `2026-08-21 16:59:37` vs `2026-08-21T11:29:37Z`, exact 5h30m delta), or
     - with different raw city spellings (e.g., `O0232023`: `'Mumbai'` vs `'Bombay'`; `O0284371`: `'Bangalore'` vs `'Bengaluru'`).
   - Breakdown of duplicated rows by `status`: `DELIVERED` 6,954 (3,477 pairs), `REFUNDED` 246 (123 pairs), `CANCELLED` 204 (102 pairs).
   - Breakdown by `is_test`: 34 rows (17 pairs) are duplicated **test** rows (`is_test = True`).
   - **Rule:** Deduplicate on `order_id` (not raw full-row equality) **after** normalizing city spellings and converting timestamps to IST. Document both `3,702` (all duplicate `order_id` rows) and `3,685` (excluding the 17 duplicate test rows) transparently.

3. **Test Orders (`is_test = True`):**
   - **917 raw rows** / **900 unique `order_id`s** (all prefixed `T`, GMV = exactly `₹1.00`, 886 `DELIVERED`, 31 `CANCELLED`, 0 `REFUNDED`).
   - Date range: `2026-08-03 09:22:00` to `2026-11-22 21:41:53 IST`.

4. **Non-Delivered Statuses:**
   - `DELIVERED`: 321,328 raw (317,851 unique IDs; 316,981 after removing 870 unique test `DELIVERED` rows). All have non-null `delivered_minutes` (range `4.0`–`27.0`, median `9.0`), positive GMV (`₹53.51`–`₹4,088.40`, median `₹511.17`), and `discount <= gmv` (max `₹75.00`).
   - `CANCELLED`: 8,793 raw (8,691 unique IDs; 8,661 non-test unique). Excluded from delivered order KPIs, audited separately.
   - `REFUNDED`: 10,128 raw (10,005 unique IDs; 0 test). Kept in a separate linked refunds table.

5. **Timestamps & Timezone Behavior (`source_system`):**
   - **Perfect 1:1 mapping:**
     - `legacy_pos` = **102,224 raw rows** = 100% ISO-8601 UTC (`YYYY-MM-DDTHH:MM:SSZ`).
     - `app` = **238,025 raw rows** = 100% naive IST (`YYYY-MM-DD HH:MM:SS`).
   - **10,423 UTC rows cross a calendar date boundary** when converted `+05:30` to IST.
   - **10,206 UTC rows fall in Night (00:00–03:59 IST)** vs 7,504 whose raw UTC hour was 00–03 — naive timestamp handling severely corrupts day/night classification and daily aggregates.
   - **Date boundary quirk:** Raw max converted timestamp is `2026-11-23 05:03:47 IST` (`2026-11-22T23:33:47Z`); **all 36 rows after `2026-11-22 23:59:59 IST` are `REFUNDED` rows** timestamped after their original order.
   - **Delivered orders date range:** Exactly **112 calendar days** (16 full weeks, Mon–Sun):
     - Pre-launch (Weeks 1–8): `2026-08-03 06:00:31` to `2026-09-27 23:59:xx IST` — **56 days**, 143,255 delivered orders (0 night orders).
     - Post-launch (Weeks 9–16): `2026-09-28 00:00:xx` to `2026-11-22 23:59:33 IST` — **56 days**, 173,726 delivered orders (29,343 night orders, 144,383 day orders).
   - **Operating hours:** 0 orders in hours `04:00–05:59 IST` (no boundary ambiguity at exact `04:00:00 IST`).

6. **Refund Linkage Pattern (MAJOR ANALYTICS TRAP):**
   - All **10,005 unique `REFUNDED` rows** end in `-R` (e.g., `O0306630-R`).
   - Stripping `-R` produces a **100% exact match** to a `DELIVERED` `order_id` (0 orphans, 0 duplicate refunds per base order).
   - `discount = 0` and `delivery_fee = 0` on all refund rows.
   - **9,939 are partial refunds** (20.0%–99.9% of original GMV, median 60.0%) and **66 are full refunds** (100% of GMV). None exceed original GMV.
   - **CRITICAL:** Refund rows carry a *later* `created_at` than the original order (3,845 on a later calendar date; **all 1,357 refunds of night orders are timestamped in DAY hours**, while **2,946 day orders have refunds timestamped in NIGHT hours**). Refunds **must** be attributed to day/night, city, and week via the **original order's** `ts_ist` joined on `base_order_id`, NOT the refund row's own timestamp.

7. **On-Time SLA Boundary:**
   - **33,825 delivered orders** have `delivered_minutes == promised_minutes` exactly (`promised_minutes` is `10` for day, `15` for night).
   - Using `delivered_minutes <= promised_minutes` ("within the promised minutes") gives 214,986 on-time orders across all 16 weeks vs 181,161 for strict `<`.

8. **Store × Date Spine & Night Costs:**
   - 28 stores total (7 per city: 4 `night_enabled=True`, 3 `False`) → **16 night-enabled stores**.
   - Post-launch period = **56 dates** → **896 store-nights** total.
   - In this dataset, all 896 store-nights have ≥10 orders (min 10, median 31, max 66; 0 zero-order store-nights) and 0 night orders come from non-night-enabled stores. We will **still** build the explicit `stores × dates` `CROSS JOIN` spine so zero-order store-nights are structurally handled and totals match under any scenario.
   - Fixed night store cost post-launch: `16 × 56 × ₹2,300 = ₹2,060,800`.

9. **Cost Model & Promo Codes:**
   - `gross_margin_on_goods`: `0.22`
   - `packaging_cost_per_order`: `₹7.00`
   - `night_store_cost_per_store_per_night_inr`: `₹2,300.00`
   - `Net revenue = 0.22 * (GMV - discount) + delivery_fee`
   - `rider_cost_per_order` by IST hour: `00–03 → ₹58`, `04–05 & 22–23 → ₹42`, `06–21 → ₹34`
   - `delivery_fee` values in delivered orders: `₹0` (15,754 — all `free_delivery` night orders), `₹15` (287,638 — day orders), `₹25` (13,589 — `control` night orders).
   - `promo_code`: `SAVE15` (53,726 raw rows), `NIGHT15` (5,624 raw rows — exclusively post-launch night orders).

10. **Experiment Assignment & Compliance:**
    - 42,000 customers matched 1:1 with `experiment_assignment.csv` (`assigned_at = 2026-09-28` for all).
    - `free_delivery`: **21,098** (50.23%); `control`: **20,902** (49.77%).
    - **100% treatment compliance** on night `delivery_fee` (`₹0` for `free_delivery`, `₹25` for `control`).
    - Initial raw check (pre-statistical testing): night orders/assigned user = `0.74671` vs `0.65013` (~+14.86% lift).

---

## 2. Proposed Repository Directory Tree

```text
zippto-night-owl/
├── .gitignore                        # Ignores .env, __pycache__, .pytest_cache, local DB locks, tmp
├── .env.example                      # Template: GEMINI_API_KEY=your_key_here
├── requirements.txt                  # Pinned dependencies for pipeline, tests, dashboard, PDF
├── README.md                         # Project overview, setup, live link, reproducibility guide
├── questions.md                      # Original 12 business questions (unchanged)
├── IMPLEMENTATION_PLAN.md            # This phased execution plan
├── AI_JUDGMENT_LOG.md                # Honest log of AI-assisted work, catches & overrides (M7)
│
├── *.csv / cost_sheet.json           # Original raw data kept untouched in repo root (read-only)
├── data/
│   └── processed/                    # Generated Parquet files (committed for fast cloud deploy) + zippto.duckdb + audit CSVs
│       ├── orders_delivered_clean.parquet
│       ├── orders_refunds_clean.parquet
│       ├── orders_cancelled_clean.parquet
│       ├── store_night_spine.parquet
│       ├── cleaning_audit.csv
│       └── zippto.duckdb
│
├── sql/
│   ├── 01_staging_and_clean.sql      # City normalization, UTC->IST, dedup, test/status split
│   ├── 02_unit_economics.sql         # Store×date spine, rider/packaging/store costs, margin waterfall
│   ├── 03_questions_q1_q12.sql       # Single reproducible SQL script producing Q1–Q12 answer table
│   ├── 04_experiment_base.sql        # Customer-level ITT panel (pre/post, night/day, weekly)
│   └── 05_did_and_forecast_base.sql  # DiD panel & daily night-demand series for Phase 4
│
├── src/
│   ├── __init__.py
│   ├── config.py                     # Paths, constants (launch date, night hours, cost params)
│   ├── pipeline.py                   # Orchestrates raw -> DuckDB -> cleaned Parquet + audit table
│   ├── unit_economics.py             # Margin waterfall aggregations by city, hour band, week
│   ├── questions.py                  # Exports Q1–Q12 answer table (CSV + Markdown + SQL text)
│   ├── experiment.py                 # SRM, balance, ITT tests, CIs, novelty curve, power/SUTVA
│   ├── bonus_did.py                  # Causal DiD (HC3/clustered SEs) + observational halo comparison
│   ├── bonus_forecast.py             # 4-week night demand forecast (backtest + 80%/95% PIs)
│   ├── charts.py                     # Shared Plotly figure builders (dashboard + static report PNGs)
│   └── report_builder.py             # Builds Markdown + PDF report + standalone 1-page CFO memo
│
├── tests/
│   ├── test_cleaning.py              # M1 assertions + Pandas vs DuckDB parity
│   ├── test_unit_economics.py        # M2 margin waterfall, spine, cost reconciliation
│   ├── test_questions.py             # M3 Pandas vs DuckDB cross-check for every Q1–Q12
│   ├── test_experiment.py            # M4 SRM, ITT sums, CI sanity, compliance checks
│   ├── test_bonus.py                 # DiD panel integrity & forecast backtest non-leakage
│   └── test_sql_chat_guard.py        # Read-only SQL AST/regex guardrail unit tests
│
├── app/
│   ├── streamlit_app.py              # M5 multi-page/tabbed Streamlit dashboard
│   ├── components/
│   │   ├── kpi_cards.py              # KPI header matching Phase 2 SQL outputs
│   │   ├── filters.py                # Sidebar: city, hour band, week, experiment group
│   │   ├── store_drilldown.py        # Store-level table & utilization/margin scatter
│   │   └── sql_chat.py               # Bonus read-only Gemini Text-to-DuckDB SQL chat tab
│   └── .streamlit/
│       └── config.toml               # Clean theme configuration
│
└── report/
    ├── figures/                      # High-DPI PNG exports from src/charts.py
    ├── q1_q12_answer_table.csv       # Machine-readable answers + SQL
    ├── q1_q12_answer_table.md        # Formatted Markdown Q1–Q12 table
    ├── cfo_memo.md                   # Standalone 1-page executive CFO memo
    ├── cfo_memo.pdf                  # Standalone 1-page CFO memo PDF
    ├── zippto_night_owl_report.md    # Full analytical report
    └── zippto_night_owl_report.pdf   # Full PDF report with embedded charts & tables
```

*(Locked decision: original CSVs and `cost_sheet.json` stay untouched in the repo root, referenced read-only by `src/config.py`. Compact Parquet files in `data/processed/` are committed for fast Streamlit Community Cloud deploys.)*

---

## 3. Phased Execution Roadmap

### Phase 0: Repo & Environment Setup
- [x] Confirm raw data location convention (keep original CSVs & `cost_sheet.json` untouched in repo root, referenced read-only by `src/config.py`; commit compact Parquet files in `data/processed/`).
- [x] Create directory skeleton (`data/processed/`, `sql/`, `src/`, `tests/`, `app/components/`, `report/figures/`).
- [x] Install missing Python dependencies (`duckdb`, `statsmodels`, `plotly`, `streamlit`, `pytest`, `pyarrow`, `kaleido`, `reportlab`) and write pinned `requirements.txt`.
- [x] Create `.gitignore` (explicitly ignoring `.env`, `*.duckdb.wal`, `__pycache__/`, `.pytest_cache/`, `.streamlit/secrets.toml`).
- [x] Create `.env.example` with `GEMINI_API_KEY=` placeholder and confirm `.env` is never committed.
- [x] Scaffold `AI_JUDGMENT_LOG.md` with template entries (Issue / AI Output / What We Verified / Override or Decision / Impact).
- [x] Create `src/config.py` with single-source-of-truth constants (`LAUNCH_TS_IST = '2026-09-28 00:00:00'`, `NIGHT_HOURS = (0, 1, 2, 3)`, `NIGHT_STORE_COST = 2300.0`, `PACKAGING_COST = 7.0`, `GROSS_MARGIN_RATE = 0.22`, city normalization map).

**Phase 0 Verification Gate:**
- [x] `python -c "import duckdb, pandas, numpy, scipy, statsmodels, plotly, streamlit, pytest, pyarrow, google.genai"` exits `0`.
- [x] `git status` confirms `.env` (if present) is ignored and raw data files are unmodified.

---

### Phase 1: M1 Data Quality & Cleaning Pipeline
- [x] Implement `sql/01_staging_and_clean.sql` following this exact cleaning order of operations:
  1. **Ingest raw tables** (`orders.csv`, `customers.csv`, `stores.csv`, `riders.csv`, `experiment_assignment.csv`, `cost_rider_by_hour.csv`, `cost_sheet.json`) with explicit types (never mutate raw files).
  2. **Standardize `city`:** `TRIM` + `LOWER` + canonical mapping covering all 13 raw values (`Bengaluru`, `Mumbai`, `Gurugram`, `Hyderabad`); assert 0 unmapped values and 0 mismatches vs `stores.city`.
  3. **Normalize timestamps to IST (`ts_ist`):**
     - `source_system = 'legacy_pos'` (ISO UTC ending in `Z`) → parse as UTC, add `+05:30` to naive IST timestamp (`is_utc_source = TRUE`).
     - `source_system = 'app'` (naive IST) → parse directly as IST (`is_utc_source = FALSE`).
     - Derive `order_date_ist`, `order_hour_ist`, `iso_week`, `week_num` (1–16 starting `2026-08-03`), `is_post_launch`, `is_night` (`hour IN (0,1,2,3)`), `hour_band` (`Night 00–03`, `Morning 06–11`, `Afternoon 12–16`, `Evening 17–21`, `Late 22–23`).
  4. **Deduplicate on `order_id`:** deterministic tie-breaker (`ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY CASE WHEN source_system = 'app' THEN 0 ELSE 1 END, is_test ASC)`), logging exact full-row duplicates (1,133) vs near-duplicates (2,569) separately from total removed duplicate rows (3,702, incl. 17 test dup rows).
  5. **Separate test rows (`is_test = TRUE`):** quarantine 900 unique test orders (917 raw rows) into audit count; never silently drop.
  6. **Split by `status`:**
     - `orders_delivered_clean`: `DELIVERED` only (316,981 rows), with `is_on_time = (delivered_minutes <= promised_minutes)`.
     - `orders_refunds_clean`: `REFUNDED` only (10,005 rows), deriving `base_order_id = REGEXP_REPLACE(order_id, '-R$', '')` and inner-joining to `orders_delivered_clean` to inherit `orig_ts_ist`, `orig_is_night`, `orig_is_post_launch`, `orig_city`, `orig_week_num`, `orig_gmv`.
     - `orders_cancelled_clean`: `CANCELLED` only (8,661 rows).
- [x] Implement `src/pipeline.py` to execute SQL, materialize `data/processed/zippto.duckdb` + Parquet exports, and generate `data/processed/cleaning_audit.csv` (before/after row counts, GMV sums, UTC count, duplicate breakdown, city mapping counts, refund linkage verification).

**Phase 1 Verification Gate (`tests/test_cleaning.py`):**
- [x] Raw row count = `340,249`; UTC row count = `102,224`; duplicate `order_id` rows removed = `3,702` (`3,685` non-test + `17` test); cleaned `DELIVERED` = `316,981`; `CANCELLED` = `8,661`; `REFUNDED` = `10,005`.
- [x] 0 null `city_clean`, 0 city mismatches vs `stores.csv`/`riders.csv`/`customers.csv`, 0 duplicate `order_id` in any cleaned table.
- [x] 100% of `orders_refunds_clean.base_order_id` match `orders_delivered_clean.order_id`; 0 refunds exceed original GMV; verify `orig_is_night` vs `ref_is_night` trap count (`1,357` night orders refunded in day hours).
- [x] Independent Pandas cleaning script matches DuckDB cleaned Parquet row counts, GMV sums, and night/day splits to `1e-6`.

---

### Phase 2: M2 Unit Economics & M3 12 Business Questions
- [x] Implement `sql/02_unit_economics.sql`:
  - Build explicit **`store_night_spine`**: `CROSS JOIN` of `stores (WHERE night_enabled = TRUE)` (16 stores) × `post_launch_dates` (56 dates `2026-09-28` to `2026-11-22`) = **896 rows**.
  - Left-join aggregated night orders per `(store_id, order_date_ist)` with `COALESCE(orders, 0)` so zero-order store-nights still carry `₹2,300` fixed cost.
  - Allocate `night_store_cost_allocated = 2300.0 / store_night_orders` for each night order (and preserve unallocated zero-order store-night cost at store-night grain so totals always sum to exactly `₹2,060,800`).
  - Join `cost_rider_by_hour.csv` on `order_hour_ist` (`₹58` / `₹42` / `₹34`) and apply `packaging_cost = ₹7.00`.
  - Compute full **order-level margin waterfall**:
    - `gmv`
    - `refund_amount` (linked by `base_order_id`, negative)
    - `net_gmv = gmv + refund_amount` (and track gross vs refund-adjusted sensitivity — see Risk Log)
    - `discount`
    - `net_goods_margin = 0.22 * (gmv - discount)` (document refund-adjusted variant in Risk Log)
    - `delivery_fee`
    - `net_revenue = net_goods_margin + delivery_fee`
    - `contribution_margin_pre_fixed = net_revenue - rider_cost - packaging_cost`
    - `contribution_margin = contribution_margin_pre_fixed - night_store_cost_allocated`
  - Create summary views by **city × day/night**, **city × hour band**, **week × day/night**, and **store × night**.
- [x] Implement `sql/03_questions_q1_q12.sql` answering **every Q1–Q12** cleanly in one reproducible script, with `src/questions.py` exporting `report/q1_q12_answer_table.csv` and `.md` (question text, numeric answer, unit, SQL snippet):
  - **Q1:** Delivered orders after cleaning (all 16 weeks)
  - **Q2:** Net GMV (`GMV - refunds`) by city since launch, ranked
  - **Q3:** Share of orders since launch that are night orders (%)
  - **Q4:** AOV (GMV) of night vs day orders since launch
  - **Q5:** On-time % (`delivered_minutes <= promised_minutes`) night vs day since launch
  - **Q6:** Contribution margin per order (night vs day since launch, incl. store-nights with 0 orders)
  - **Q7:** City with most negative contribution margin per night order
  - **Q8:** Night repeat rate (% of night customers with ≥2 night orders since launch)
  - **Q9:** Refund rate (refunded GMV as % of GMV) night vs day since launch (linked via `base_order_id`!)
  - **Q10:** Duplicate order rows removed (with footnote on `3,702` total vs `3,685` non-test)
  - **Q11:** Raw rows with timestamps stamped in UTC
  - **Q12:** Experiment ITT: night orders per assigned user (`free_delivery` vs `control`) and % lift

**Phase 2 Verification Gate (`tests/test_unit_economics.py`, `tests/test_questions.py`):**
- [x] `store_night_spine` has exactly `896` rows (`16 × 56`) and total fixed night store cost = `₹2,060,800.00` (exact match between order-level allocated sum and spine sum).
- [x] Every question Q1–Q12 computed independently in Pandas matches DuckDB SQL within `1e-4` relative tolerance (exact integer match for counts).
- [x] Waterfall arithmetic identity holds on every city × day/night slice (`net_revenue - rider_cost - packaging_cost - night_store_cost == contribution_margin`).

---

### Phase 3: M4 Experiment Readout (`free_delivery` vs `control`)
- [x] Implement `sql/04_experiment_base.sql` building a **42,000-row assigned-user panel** (`experiment_assignment.csv` left-joined to orders — includes zero-order users for true ITT!) plus a **weekly user × week panel** (Weeks 9–16).
- [x] Implement `src/experiment.py`:
  - **SRM check:** Chi-square goodness-of-fit test against 50/50 split (`21,098` vs `20,902`, verify p-value and flag if `< 0.01`).
  - **Pre-launch balance checks (Weeks 1–8):** Test equality across city distribution (chi-square), signup cohort, pre-launch day orders/user, AOV, discount usage, and refund rate (Welch t-tests / SMD `< 0.05`).
  - **Compliance audit:** Confirm 100% of `free_delivery` night orders paid `₹0` delivery fee and 100% of `control` paid `₹25`.
  - **Primary ITT Effects (all 42,000 assigned users, Weeks 9–16):**
    - Night conversion (≥1 night order, two-proportion z-test)
    - Night orders per assigned user (frequency — Welch t-test + Poisson/non-parametric check)
    - Night AOV conditional on ordering (also report unconditional GMV/assigned user)
    - Night contribution margin per assigned user AND per night order (crucial: does free delivery destroy or improve unit economics?)
    - Report **point estimate, absolute lift, % lift, p-value, and 95% CI** for every metric, plus **overall (day + night) net revenue & CM per user**.
  - **Weekly Novelty Curve (Weeks 9–16):** Treatment vs control night orders/user, conversion, and % lift week-by-week with 95% CIs; test for linear trend in lift over weeks (novelty decay vs steady habit).
  - **Threats to Validity write-up:**
    - **SUTVA / Shared rider pool interference** (treatment surge in night orders consumes city-level rider capacity → check night `delivered_minutes` & on-time % as capacity proxy!).
    - **Intra-household / social spillover** (word of mouth / promo awareness).
    - **Novelty effect vs 8-week horizon** (long-run steady state).
    - **City heterogeneity** (check lift & margin impact separately by city).

**Phase 3 Verification Gate (`tests/test_experiment.py`):**
- [x] User panel has exact row count `42,000`, zero missing groups, sum of night orders across panel equals `29,343`.
- [x] Q12 numbers from `src/experiment.py` exactly match `sql/03_questions_q1_q12.sql`.
- [x] All 95% CIs contain their point estimates with `ci_low < estimate < ci_high`, and p-values are in `[0, 1]`.

---

### Phase 4: Bonus Analyses (+30 pts)
- [x] **Bonus A — Daytime Habit / Halo Effect (Causal DiD + Observational Comparison):**
  - Build `sql/05_did_and_forecast_base.sql`: balanced customer × period panel (`pre`: Weeks 1–8, `post`: Weeks 9–16) for daytime orders (`06:00–23:59 IST`), daytime GMV, and daytime contribution margin.
  - Implement `src/bonus_did.py`:
    - **Observational comparison** (explicitly labeled non-causal): daytime orders/week for night-users vs non-night-users post-launch (shows why selection bias exaggerates the "halo").
    - **Causal Difference-in-Differences (DiD):** `Y_it = α + β₁·Treat_i + β₂·Post_t + β₃·(Treat_i × Post_t) + ε_it` using `statsmodels` OLS with **customer-clustered standard errors** (plus week fixed effects & city controls specification).
    - **Parallel trends check:** Event-study plot of weekly Treat − Control daytime orders/user across Weeks 1–8 (pre-launch coefficients centered near 0) and Weeks 9–16.
    - Contrast causal DiD estimate vs observational correlation to deliver an honest executive verdict on whether free night delivery drives incremental daytime habit.
- [x] **Bonus B — 4-Week Night Demand Forecast:**
  - Aggregate daily night order counts (overall + by city) across the 56 post-launch days (`2026-09-28` to `2026-11-22`).
  - Inspect day-of-week seasonality (Fri/Sat/Sun vs Mon–Thu) and post-launch trend.
  - Implement `src/bonus_forecast.py`:
    - **Rolling-origin / holdout backtest** (e.g., train on first 42 days / 6 weeks, validate on last 14 days / 2 weeks; compare naive seasonal-weekly baseline vs SARIMAX/Holt-Winters with 7-day seasonality and weekend indicator).
    - Report backtest **MAPE, MAE, RMSE** and empirical **80% / 95% prediction interval coverage**.
    - Refit best model on all 56 days and generate **28-day (4-week) forecast** (`2026-11-23` to `2026-12-20`) with **80% & 95% prediction intervals** (overall and city-level breakdown) + operational staffing/store-cost implication.

**Phase 4 Verification Gate (`tests/test_bonus.py`):**
- [x] DiD pre/post panel has `42,000 × 2 = 84,000` rows with no missing values; parallel trends joint F-test runs cleanly.
- [x] Forecast backtest strictly separates train (`<= day 42`) and test (`> day 42`) with zero data leakage; lower CI ≤ point forecast ≤ upper CI for all 28 forecast days; no negative demand predictions.

---

### Phase 5: M5 Live Dashboard + Bonus "Ask the Data" Chat
- [x] Build shared Plotly visual helpers in `src/charts.py` (consistent color palette, currency formatting in `₹`, clean hover templates, exportable to PNG for the PDF report).
- [x] Build `app/streamlit_app.py` with clean multipage/tabbed layout:
  1. **Executive Overview:** KPI strip explicitly displaying all 6 required metrics (**Orders, GMV, AOV, Margin per order, Repeat rate, On-time %**) matching Phase 2 SQL outputs, plus Margin Waterfall chart.
  2. **Unit Economics & City Deep Dive:** City × Hour-band heatmaps, night CM/order by city, fixed-cost leverage curve (orders/store-night vs break-even threshold!).
  3. **Experiment Readout:** SRM/balance badges, ITT effect table with 95% CIs, weekly novelty curve, city heterogeneity chart, rider-pool SLA comparison.
  4. **Bonus: Halo DiD & 4-Week Forecast:** Event-study plot, DiD vs observational comparison card, backtest fit chart + 28-day forecast fan chart with PIs.
  5. **Store-Level Drill-Down (`app/components/store_drilldown.py`):** Sortable table of all 28 stores (flagging `night_enabled`), orders/night, min/max/avg store-night utilization, on-time %, and store-level night CM; scatter plot identifying profitable vs money-losing night stores.
  6. **Bonus: "Ask the Data" Read-Only SQL Chat (`app/components/sql_chat.py`):**
     - Loads `GEMINI_API_KEY` from `.env` locally or `st.secrets` on Streamlit Community Cloud (never hardcoded, gracefully degrades if missing).
     - Injects compact schema + business definitions (night = 00–03 IST, since launch = `2026-09-28`, cleaned tables only, refund linkage note) into system prompt.
     - **Strict Read-Only SQL Guardrails:**
       - DuckDB connection opened with `read_only=True`.
       - Pre-execution validator: single statement only (reject `;` chaining), must start with `SELECT` or `WITH`, blocklist keywords (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `ATTACH`, `COPY`, `EXPORT`, `PRAGMA`, `READ_CSV`, `READ_PARQUET`, `INSTALL`, `LOAD`), enforce `LIMIT 500` if omitted, query timeout.
       - Shows generated SQL transparently alongside the result table and brief natural-language summary.
- [x] Global sidebar filters (`app/components/filters.py`): **City**, **Hour Band**, **Week Range (W1–W16)**, **Experiment Group** — dynamically filtering charts/KPIs while noting fixed night-store cost allocation semantics.

**Phase 5 Verification Gate (`tests/test_sql_chat_guard.py` + smoke test):**
- [x] `pytest tests/test_sql_chat_guard.py` blocks all destructive/multi-statement/file-read SQL injections and permits valid analytical `SELECT`/`WITH` queries.
- [x] Dashboard KPIs with default post-launch filters match Phase 2 `q1_q12_answer_table.csv` to the exact digit.
- [x] `streamlit run app/streamlit_app.py` boots with zero errors/warnings locally (verify via short headless check).

---

### Phase 6: M6 1-Page CFO Memo, Full Report (PDF) & M7 AI Judgment Log
- [x] Draft **standalone 1-page CFO Memo** (`report/cfo_memo.md` → `report/cfo_memo.pdf`):
  - Explicitly structured around: **Decision**, **3 pieces of evidence**, **Risks**, and **Next actions**.
  - **Decision:** Clear Go / Conditional-Scale / Pause recommendation for Night Owl and the free-delivery promo, backed by exact `₹` economics.
  - **3 pieces of evidence:** Night vs Day unit economics waterfall, Free Delivery ITT impact & novelty/DiD summary, and city/store-level performance & break-even orders/store-night.
  - **Risks:** SUTVA/rider-pool capacity strain, refund-adjusted margin sensitivity, novelty decay, and operating-cost leverage.
  - **Next actions:** 3 concrete actions with quantified `₹` upside/downside (e.g., city/store pruning, dynamic minimum order value or delivery fee threshold, rider-pool reallocation).
  - **1–2 crisp high-impact charts** sized strictly to fit on **exactly 1 PDF page**.
- [x] Build **Full Report** (`report/zippto_night_owl_report.md` → `report/zippto_night_owl_report.pdf`):
  - Executive summary + cleaning audit table (before/after) + data traps discovered.
  - Unit economics waterfall & break-even analysis.
  - Complete Q1–Q12 Answer Table with embedded SQL queries.
  - Experiment readout (SRM, balance, ITT, novelty, SUTVA/validity threats).
  - Bonus DiD halo analysis & 4-week demand forecast.
  - Embedded high-DPI charts from `report/figures/`.
- [x] Finalize **`AI_JUDGMENT_LOG.md`** with 6–10 concrete, honest entries documenting real AI mistakes, edge cases caught by human/verification checks, and deliberate analytical choices (e.g., refund timestamp trap, near-duplicate `order_id`s, `BLR`/`Hyd` spellings, fixed-cost spine, DiD vs observational bias, read-only SQL guardrails).

**Phase 6 Verification Gate:**
- [x] `report/cfo_memo.pdf` exists, renders cleanly, and is **strictly 1 page**.
- [x] `report/zippto_night_owl_report.pdf` exists, has embedded charts and complete Q1–Q12 SQL table with zero truncated/broken formatting.
- [x] Every number cited in the memo and report matches `report/q1_q12_answer_table.csv` and Phase 3/4 outputs (zero discrepancies).

---

### Phase 7: Final QA, Deployment & Walkthrough Prep
- [x] Run full automated test suite: `pytest -v` (100% pass).
- [x] Run end-to-end clean rebuild from raw CSVs → DuckDB → Parquet → Q1–Q12 → figures → PDFs via a single reproducible command script (`python run_all.py`).
- [x] Audit `git status` and repository contents: verify `.env` is NOT tracked, no secrets in code/logs, clean `README.md` with setup instructions and live dashboard link placeholder.
- [ ] Push to public GitHub repository and deploy Streamlit app to Streamlit Community Cloud (configure `GEMINI_API_KEY` in Community Cloud Secrets, verify public link loads cleanly).
- [x] Prepare **3 concise walkthrough talking points** (`WALKTHROUGH_NOTES.md`) aligned directly to the brief's prompts:
  1. **A cleaning decision** (e.g., `order_id` deduplication across UTC/IST & city-spelling near-duplicates, and linking `-R` refunds back to original order timestamps).
  2. **How margin was computed** (exact `cost_sheet.json` formula, `stores × dates` spine for ₹2,300/night fixed store cost, primary vs refund-adjusted sensitivity).
  3. **Whether the experiment result could be wrong** (SUTVA/shared rider pool interference, novelty decay over Weeks 9–16, intra-household spillover, margin vs volume trade-off).

**Phase 7 Verification Gate:**
- [x] `pytest -v` passes 100% with 0 failures (`43 passed in 2.61s`).
- [ ] Public GitHub repo URL and live Streamlit URL both verified accessible in a fresh incognito session.
- [x] Local deliverable checklist complete (reproducible SQL+Python, dashboard + read-only chat, Q1–Q12 table, 1-page CFO memo PDF, full report PDF, `AI_JUDGMENT_LOG.md`, `WALKTHROUGH_NOTES.md`).

---

## 4. Risk & Ambiguity Log

| # | Edge Case / Ambiguity | Observed Impact | Proposed Handling & Documentation |
|---|---|---|---|
| 1 | **Refund treatment in contribution margin (Q6 / Q7)** | 10,005 linked refunds (mostly partial: median 60% of GMV). `cost_sheet.json` defines `Net revenue = 22% of (GMV - discount) + delivery fee` without explicitly stating whether refunded GMV deducts the 22% margin. | **Locked decision:** Primary follows `cost_sheet.json` verbatim on `DELIVERED` orders (reference targets: Night CM ≈ `-₹21.52`, Day CM ≈ `+₹97.17`, to be verified in Phase 2 SQL), **and** includes the *refund-adjusted sensitivity* (`-0.22 * abs(refund_gmv)`) alongside it in the waterfall, report, and CFO memo. |
| 2 | **Refund timestamp vs. original order timestamp (Q9)** | All 1,357 night-order refunds are timestamped in DAY hours; 2,946 day-order refunds are timestamped in NIGHT hours. 36 refunds fall on `2026-11-23`. | Always join `REFUNDED` rows to their parent `DELIVERED` order via `base_order_id = REPLACE(order_id, '-R', '')` and attribute refunds to the **original order's** IST timestamp, night/day flag, city, and week. Highlight this trap in M1 & `AI_JUDGMENT_LOG.md`. |
| 3 | **Deduplication order vs. `is_test` rows (Q10)** | 3,702 duplicate `order_id` rows total (1,133 exact full-row + 2,569 near-duplicates). 17 of the duplicate rows belong to `is_test = True` orders. | Deduplicate on `order_id` **after** normalizing city spellings and UTC→IST, **before** filtering `is_test = True` (primary Q10 = `3,702`), and explicitly footnote `3,685` non-test duplicates in the audit table and Q10 answer note. |
| 4 | **On-time SLA exact boundary (Q5)** | 33,825 delivered orders have `delivered_minutes == promised_minutes`. | Use inclusive `delivered_minutes <= promised_minutes` ("within the promised minutes"), and report strict `<` as a footnote sensitivity check. |
| 5 | **Zero-order store-nights in cost allocation (Q6)** | Dataset has 896/896 active night-enabled store-nights (min 10 orders), so no zero-order nights exist globally — though `questions.md` requires handling them. | Build the explicit `16 stores × 56 dates` `CROSS JOIN` spine anyway so the SQL is 100% general and guarantees exact fixed cost (`₹2,060,800`) even under subsetting or future data. |
| 6 | **Missing `problem_statement.md`** | Referenced in prompt but not present in workspace; only `README.md` and `questions.md` exist. | Rely on `README.md`, `questions.md`, and `cost_sheet.json` as authoritative specs; note the absence in `README.md` and confirm any external rubric requirements (e.g., bonus point weights) with the user. |
| 7 | **Text-to-SQL API key & safety** | Bonus chat uses Gemini API; risk of secret leakage or destructive/slow SQL queries. | Load `GEMINI_API_KEY` solely from `.env` (gitignored) or `st.secrets`; open DuckDB `read_only=True`; enforce strict single-statement `SELECT`/`WITH` validation + `LIMIT 500` + unit tests in `tests/test_sql_chat_guard.py`. |
| 8 | **Streamlit Community Cloud data footprint** | `orders.csv` is ~37 MB; bundling raw CSVs + DuckDB could slow cold starts. | Commit compact, compressed Parquet files (and/or build `zippto.duckdb` in-memory/at startup from Parquet with `@st.cache_resource`) to keep cloud deploys fast and reliable. |
