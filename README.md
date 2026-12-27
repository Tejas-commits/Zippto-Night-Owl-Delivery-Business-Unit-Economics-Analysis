# Zippto Night Owl — Analytics Build & Executive Readout

**India AI Open (Round 2 — Data Analyst Build)** · Reproducible DuckDB + Python + Streamlit analysis of 16 weeks of Zippto orders (`340,249` raw rows → `316,981` cleaned delivered orders, IST).

> **Verdict:** **End blanket free night delivery; keep Bengaluru at ₹25 fee; keep Mumbai on watch; consolidate or pause Hyderabad & Gurugram.** Night orders lose `−₹21.52/order` on actuals, and free delivery's `+36.6%` launch lift vanished by Week 16 (`0.0%`) while cutting night variable margin per user `−31%`. Under a conservative `−7%` volume adjustment for removing free delivery (pooled ITT), Bengaluru stays above break-even (`~41.8` vs. `37.1` orders/store-night) while Mumbai drops to `~37.3` (marginal break-even) — note this is a *₹25-fee scenario*, as both cities lose money on blended actuals.

---

## Deliverables

| Deliverable | Link |
|---|---|
| **Live Interactive Dashboard (+ Read-Only SQL Chat)** | [Open Live Streamlit App](https://zippto-night-owl-delivery-business-unit-economics-analysis-gdg.streamlit.app/) |
| **Standalone 1-Page CFO Memo (PDF)** | [report/cfo_memo.pdf](report/cfo_memo.pdf) · [Markdown](report/cfo_memo.md) |
| **Full Analytical Report (PDF, 10 pages)** | [report/zippto_night_owl_report.pdf](report/zippto_night_owl_report.pdf) · [Markdown](report/zippto_night_owl_report.md) |
| **Q1–Q12 Answer Table & SQL Queries** | [report/q1_q12_answer_table.md](report/q1_q12_answer_table.md) · [CSV](report/q1_q12_answer_table.csv) |
| **AI Judgment Log (M7)** | [AI_JUDGMENT_LOG.md](AI_JUDGMENT_LOG.md) |
| **Walkthrough Notes** | [WALKTHROUGH_NOTES.md](WALKTHROUGH_NOTES.md) |

---

## Key Verified Metrics (Post-Launch W9–W16, Cleaned IST)

- **Orders:** `173,726` total (`29,343` Night = `16.89%`, `144,383` Day) · `316,981` delivered across all 16 weeks (Q1)
- **AOV (Gross GMV):** Night `₹475.08` vs Day `₹575.30` (Q4)
- **On-Time % (`<= promised`):** Night `80.31%` vs Day `66.58%` (Q5)
- **Contribution Margin / Order:** Night **`-₹21.52`** (`-₹24.36` refund-adjusted) vs Day **`+₹97.17`** (Q6)
- **Break-Even Orders / Store-Night:** **`37.1`** at `₹25` fee vs **`61.7`** at `₹0` fee (fixed store cost `₹2,300/store/night`)
- **Free-Delivery Experiment (ITT, N=42,000):** `+14.86%` pooled lift (`0.7467` vs `0.6501`, `p = 1.66e-10`), decaying `-4.26%/wk` (`p = 0.0022`) to **`-0.03%` in W16 (`p = 0.994`)**
- **Bonus A (DiD Halo):** Parallel trends holds (`p = 0.121`); daytime orders/user `+0.039` (`p = 0.125`, NS); daytime variable margin/user `+₹7.18` (`p = 0.014`), still outweighed by `-₹12.48` night loss
- **Bonus B (4-Week Forecast, W17–W20):** Damped Holt-Winters (`MAPE 3.12%`) projects Bengaluru (`42.9`) & Mumbai (`39.1`) above `37.1` break-even; Gurugram (`22.7`) & Hyderabad (`21.7`) deeply below

---

## Repository Structure

```text
├── *.csv / cost_sheet.json           # Original raw dataset kept untouched (read-only)
├── data/processed/                   # Compact ZSTD Parquet files + summary CSVs/JSONs
├── sql/                              # Modular DuckDB SQL (01_clean → 05_did_forecast)
├── src/                              # Python pipeline, stats, charts & ReportLab builder
├── app/                              # Streamlit Community Cloud dashboard + read-only SQL chat
├── tests/                            # 43 pytest assertions (DuckDB vs Pandas parity + SQL guard)
├── report/                           # CFO memo, full report (MD + PDF), Q1–Q12 table, PNG figures
├── run_all.py                        # One-command end-to-end reproduction script
├── AI_JUDGMENT_LOG.md                # Honest M7 log of AI usage, verification & overrides
└── WALKTHROUGH_NOTES.md              # 60-second talking points for the 3 review prompts
```

---

## Reproduce Locally

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Rebuild entire pipeline end-to-end (SQL -> Parquet -> stats -> charts -> PDFs)
python run_all.py

# 3. Run full verification suite (43 checks: DuckDB vs Pandas parity + SQL chat guard)
python -m pytest -v

# 4. Launch interactive dashboard locally
streamlit run app/streamlit_app.py
```

*(Optional: copy `.env.example` to `.env` and add `GEMINI_API_KEY=...` to enable the Bonus "Ask the Data" read-only Text-to-DuckDB SQL chat tab. On Streamlit Community Cloud, add `GEMINI_API_KEY` under **App Settings → Secrets**. The dashboard runs purely on the committed `data/processed/` Parquet files with zero dependency on raw `orders.csv` or a local `.duckdb` binary.)*
