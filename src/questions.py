"""Phase 2 (M3) reproducible Q1-Q12 answer table generator.

Parses tagged queries (-- [Q1] ... -- [Q12]) from sql/03_questions_q1_q12.sql,
executes each against data/processed/zippto.duckdb, and exports:
  - report/q1_q12_answer_table.csv
  - report/q1_q12_answer_table.md
"""

from __future__ import annotations

import re
import duckdb
import pandas as pd

from src import config

QUESTION_META: dict[str, tuple[str, str]] = {
    "Q1": (
        "How many delivered orders are there after cleaning (all 16 weeks)?",
        "All non-test, deduplicated DELIVERED orders (2026-08-03 to 2026-11-22 IST).",
    ),
    "Q2": (
        "What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.",
        "Refunds linked to parent DELIVERED order via base_order_id.",
    ),
    "Q3": (
        "What share of orders since launch are night orders (%)?",
        "Night = 00:00–03:59 IST; since launch = >= 2026-09-28 00:00 IST.",
    ),
    "Q4": (
        "What is the average order value (GMV) of night and day orders since launch?",
        "Gross GMV per DELIVERED order.",
    ),
    "Q5": (
        "What is the on-time % (delivered within promised minutes) for night and day since launch?",
        "Inclusive SLA `delivered_minutes <= promised_minutes` (strict `<` also shown in query).",
    ),
    "Q6": (
        "What is the contribution margin per order for night and day since launch (incl. zero-order store-nights)?",
        "Primary follows `cost_sheet.json` verbatim (`0.22*(GMV-discount)+delivery_fee - rider - packaging - fixed_night_store`). Refund-adjusted sensitivity (`-0.22*abs(refund_gmv)`) shown alongside.",
    ),
    "Q7": (
        "Which city has the most negative contribution margin per night order?",
        "Computed from explicit `store_night_spine` (₹2,300/store/night fixed cost).",
    ),
    "Q8": (
        "What is the night repeat rate (% of night customers with >=2 night orders since launch)?",
        "Denominator = unique customers with >=1 delivered night order post-launch.",
    ),
    "Q9": (
        "What is the refund rate (refunded GMV as % of GMV) for night and day since launch?",
        "Attributed using parent DELIVERED order's `orig_is_night` (avoids refund timestamp trap).",
    ),
    "Q10": (
        "How many duplicate order rows did you remove?",
        "3,702 total duplicate `order_id` rows removed (3,685 non-test + 17 test duplicate rows; 1,133 were exact full-row duplicates).",
    ),
    "Q11": (
        "How many raw rows have timestamps stamped in UTC?",
        "100% of `legacy_pos` rows carry ISO-8601 UTC (`Z`) timestamps.",
    ),
    "Q12": (
        "Experiment: night orders per assigned user (`free_delivery` vs `control`) and % lift?",
        "True ITT across all 42,000 assigned customers (includes zero-order users).",
    ),
}


def parse_tagged_queries(sql_text: str) -> dict[str, str]:
    """Extract SQL statements preceded by `-- [Q1]` ... `-- [Q12]` markers."""
    pattern = re.compile(r"--\s*\[(Q\d+)\]\s*\n(.*?);", re.DOTALL)
    queries: dict[str, str] = {}
    for match in pattern.finditer(sql_text):
        q_id = match.group(1)
        stmt = match.group(2).strip()
        queries[q_id] = stmt
    return queries


def _format_answer(q_id: str, df: pd.DataFrame) -> tuple[str, str]:
    """Format concise human-readable answer & unit from result DataFrame."""
    if q_id == "Q1":
        val = int(df.iloc[0]["delivered_orders"])
        return f"{val:,}", "orders"
    if q_id == "Q2":
        parts = [
            f"{int(r['city_rank'])}. {r['city']}: ₹{r['net_gmv']:,.2f}"
            for _, r in df.iterrows()
        ]
        return "; ".join(parts), "INR (ranked)"
    if q_id == "Q3":
        r = df.iloc[0]
        return (
            f"{r['night_share_pct']:.4f}% ({int(r['night_orders']):,} / {int(r['total_orders']):,})",
            "%",
        )
    if q_id == "Q4":
        vals = {r["day_night"]: r["aov_inr"] for _, r in df.iterrows()}
        return f"Night: ₹{vals['Night']:,.2f}; Day: ₹{vals['Day']:,.2f}", "INR / order"
    if q_id == "Q5":
        vals = {r["day_night"]: r for _, r in df.iterrows()}
        return (
            f"Night: {vals['Night']['on_time_pct']:.2f}% (strict <: {vals['Night']['on_time_strict_pct']:.2f}%); "
            f"Day: {vals['Day']['on_time_pct']:.2f}% (strict <: {vals['Day']['on_time_strict_pct']:.2f}%)",
            "%",
        )
    if q_id == "Q6":
        vals = {r["segment"]: r for _, r in df.iterrows()}
        return (
            f"Night: ₹{vals['Night']['cm_per_order_inr']:+.2f} (refund-adj: ₹{vals['Night']['cm_per_order_refund_adj_inr']:+.2f}); "
            f"Day: ₹{vals['Day']['cm_per_order_inr']:+.2f} (refund-adj: ₹{vals['Day']['cm_per_order_refund_adj_inr']:+.2f})",
            "INR / order",
        )
    if q_id == "Q7":
        worst = df.iloc[0]
        others = ", ".join(
            f"{r['city']} ₹{r['night_cm_per_order_inr']:+.2f}"
            for _, r in df.iloc[1:].iterrows()
        )
        return (
            f"{worst['city']} (₹{worst['night_cm_per_order_inr']:+.2f}); others: {others}",
            "INR / night order",
        )
    if q_id == "Q8":
        r = df.iloc[0]
        return (
            f"{r['night_repeat_rate_pct']:.2f}% ({int(r['repeat_customers']):,} / {int(r['total_night_customers']):,})",
            "%",
        )
    if q_id == "Q9":
        vals = {r["day_night"]: r["refund_rate_pct"] for _, r in df.iterrows()}
        return f"Night: {vals['Night']:.2f}%; Day: {vals['Day']:.2f}%", "% of GMV"
    if q_id == "Q10":
        r = df.iloc[0]
        return (
            f"{int(r['total_dup_rows_removed']):,} ({int(r['non_test_dup_rows_removed']):,} non-test + {int(r['test_dup_rows_removed']):,} test)",
            "rows",
        )
    if q_id == "Q11":
        val = int(df.iloc[0]["raw_utc_rows"])
        return f"{val:,}", "rows"
    if q_id == "Q12":
        vals = {r["experiment_group"]: r for _, r in df.iterrows()}
        lift = float(df.iloc[0]["lift_pct_free_vs_control"])
        return (
            f"free_delivery: {vals['free_delivery']['orders_per_assigned_user']:.4f}; "
            f"control: {vals['control']['orders_per_assigned_user']:.4f}; "
            f"lift: {lift:+.4f}%",
            "orders / assigned user",
        )
    return df.to_json(orient="records"), ""


def generate_answer_table() -> pd.DataFrame:
    """Execute Q1-Q12 SQL and write CSV + Markdown answer tables."""
    config.REPORT_DIR.mkdir(parents=True, exist_ok=True)
    sql_text = (config.SQL_DIR / "03_questions_q1_q12.sql").read_text(encoding="utf-8")
    queries = parse_tagged_queries(sql_text)
    assert len(queries) == 12, f"Expected 12 tagged queries, found {len(queries)}"

    con = duckdb.connect(str(config.DUCKDB_PATH), read_only=True)
    try:
        rows = []
        for idx in range(1, 13):
            q_id = f"Q{idx}"
            sql_stmt = queries[q_id]
            res_df = con.execute(sql_stmt).df()
            answer, unit = _format_answer(q_id, res_df)
            question_text, footnote = QUESTION_META[q_id]
            rows.append(
                {
                    "question_id": q_id,
                    "question": question_text,
                    "answer": answer,
                    "unit": unit,
                    "footnote": footnote,
                    "sql_query": sql_stmt,
                }
            )
    finally:
        con.close()

    out_df = pd.DataFrame(rows)
    csv_path = config.REPORT_DIR / "q1_q12_answer_table.csv"
    md_path = config.REPORT_DIR / "q1_q12_answer_table.md"
    out_df.to_csv(csv_path, index=False)

    md_lines = [
        "# Zippto Night Owl — Q1 to Q12 Answer Table",
        "",
        "All answers computed on **cleaned** data (`orders_delivered_clean`, `orders_refunds_clean`, `store_night_spine`, `dim_experiment`) via [03_questions_q1_q12.sql](../sql/03_questions_q1_q12.sql).",
        "",
        "| ID | Question | Answer | Unit | Footnote |",
        "|---|---|---|---|---|",
    ]
    for _, r in out_df.iterrows():
        md_lines.append(
            f"| **{r['question_id']}** | {r['question']} | {r['answer']} | {r['unit']} | {r['footnote']} |"
        )
    md_lines.extend(["", "## Reproducible SQL Queries", ""])
    for _, r in out_df.iterrows():
        md_lines.extend(
            [
                f"### {r['question_id']}: {r['question']}",
                "```sql",
                r["sql_query"] + ";",
                "```",
                "",
            ]
        )
    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    return out_df


def main() -> None:
    df = generate_answer_table()
    print("=== Q1-Q12 ANSWER TABLE ===")
    for _, r in df.iterrows():
        print(f"{r['question_id']:>3}: {r['answer']}  [{r['unit']}]")


if __name__ == "__main__":
    main()
