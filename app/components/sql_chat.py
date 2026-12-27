"""Bonus 'Ask the Data' Read-Only Text-to-DuckDB SQL Chat using Gemini API.

Security guardrails:
  - API key loaded strictly from st.secrets or .env (never hardcoded).
  - Pure validator `validate_and_limit_sql` rejects multi-statement queries,
    non-SELECT/WITH statements, and DDL/DML/file-I/O keywords.
  - Enforces LIMIT 500 when no LIMIT clause is present.
"""

from __future__ import annotations

import os
import re
import duckdb
import streamlit as st
from dotenv import load_dotenv

GEMINI_MODEL = "gemini-3.5-flash-lite"

BLOCKED_KEYWORDS = (
    "INSERT",
    "UPDATE",
    "DELETE",
    "DROP",
    "ALTER",
    "CREATE",
    "REPLACE",
    "TRUNCATE",
    "ATTACH",
    "DETACH",
    "COPY",
    "EXPORT",
    "IMPORT",
    "PRAGMA",
    "READ_CSV",
    "READ_CSV_AUTO",
    "READ_PARQUET",
    "READ_JSON",
    "READ_JSON_AUTO",
    "READ_TEXT",
    "GLOB",
    "INSTALL",
    "LOAD",
    "CALL",
    "EXECUTE",
    "SET",
    "USE",
)

EXAMPLE_QUESTIONS = [
    "Which city has the highest night contribution margin per order since launch?",
    "Show total net GMV and refund rate (%) by week for night orders.",
    "Top 5 night-enabled stores by average orders per night and their on-time %.",
    "Compare control vs free_delivery average AOV and variable margin per night order.",
]

SCHEMA_SYSTEM_PROMPT = """You are a senior DuckDB SQL analyst for Zippto Night Owl.
Convert the user's question into a SINGLE read-only DuckDB SQL query (SELECT or WITH only).
Return ONLY the SQL query (no markdown fences, no commentary).

Available cleaned tables:
1. orders_unit_economics (316,981 rows; all delivered non-test orders, W1–W16 IST):
   - order_id, customer_id, store_id, rider_id, city ('Bengaluru'|'Mumbai'|'Gurugram'|'Hyderabad')
   - store_night_enabled (BOOL), experiment_group ('free_delivery'|'control')
   - ts_ist (TIMESTAMP), order_date_ist (DATE), order_hour_ist (INT 0–23), week_num (INT 1–16)
   - is_post_launch (BOOL: >= 2026-09-28 IST, W9–W16), is_night (BOOL: hours 0–3 IST)
   - day_night ('Night'|'Day'), hour_band, promo_code ('SAVE15'|'NIGHT15'|NULL)
   - promised_minutes, delivered_minutes, is_on_time (BOOL: delivered <= promised)
   - gmv, refund_amount (negative, already linked by base_order_id), net_gmv (gmv + refund_amount)
   - discount, net_goods_margin, delivery_fee, net_revenue, rider_cost, packaging_cost
   - contribution_margin_pre_fixed, night_store_cost_allocated
   - contribution_margin (PRIMARY — matches dashboard: e.g. Bengaluru night = -₹1.77/order, overall night = -₹21.52/order)
   - contribution_margin_refund_adj (ONLY for explicit refund-adjusted / post-refund questions)

2. store_night_spine (896 rows; 16 night-enabled stores × 56 post-launch dates):
   - store_id, city, night_date, week_num, night_orders, is_zero_order_night
   - gross_gmv, refund_amount, net_gmv, net_revenue, rider_cost, packaging_cost
   - fixed_night_store_cost (2300.0 per store-night)
   - contribution_margin (PRIMARY — matches dashboard & cost_sheet.json)
   - contribution_margin_refund_adj (ONLY when the user explicitly asks about refunds or post-refund margin)
   - on_time_orders

3. dim_stores (28 rows): store_id, city, night_enabled

Rules:
- ALWAYS use `contribution_margin` (PRIMARY) by default for contribution margin questions. NEVER use `contribution_margin_refund_adj` unless the user explicitly asks about refund-adjusted or post-refund margin.
- For "since launch" / post-launch night metrics, filter `is_post_launch = TRUE AND is_night = TRUE`.
- Use orders_unit_economics for order/city/day/night metrics and store_night_spine for exact night fixed-cost store totals.
- Never use semicolons for multiple statements. Never query external files. Always stay read-only.
- Use LIMIT <= 500 where returning detail rows.
"""


def validate_and_limit_sql(raw_sql: str, default_limit: int = 500) -> str:
    """Validate SQL is strictly read-only, single-statement SELECT/WITH, and cap rows."""
    if not raw_sql or not raw_sql.strip():
        raise ValueError("Empty SQL query.")

    # Strip markdown code fences if an LLM accidentally emits them
    cleaned = raw_sql.strip()
    cleaned = re.sub(r"^```(?:sql)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()

    # Strip SQL comments before inspection to prevent keyword obfuscation
    no_comments = re.sub(r"--[^\n]*", " ", cleaned)
    no_comments = re.sub(r"/\*.*?\*/", " ", no_comments, flags=re.DOTALL).strip()

    if not no_comments:
        raise ValueError("SQL query is empty after removing comments.")

    # Reject multi-statement queries (allow only one optional trailing semicolon)
    stripped_trailing = no_comments[:-1].strip() if no_comments.endswith(";") else no_comments
    if ";" in stripped_trailing:
        raise ValueError("Multiple SQL statements are not allowed.")

    # Must begin with SELECT or WITH
    first_token = stripped_trailing.split(None, 1)[0].upper()
    if first_token not in ("SELECT", "WITH"):
        raise ValueError(f"Only SELECT/WITH read-only queries are allowed (got {first_token}).")

    # Block dangerous DDL/DML/IO keywords (outside single-quoted string literals)
    without_strings = re.sub(r"'(?:''|[^'])*'", "''", stripped_trailing)
    for kw in BLOCKED_KEYWORDS:
        if re.search(rf"\b{kw}\b", without_strings, flags=re.IGNORECASE):
            raise ValueError(f"Blocked SQL keyword detected: {kw}")

    # Strip trailing semicolon from final executable SQL
    final_sql = cleaned[:-1].strip() if cleaned.endswith(";") else cleaned

    # Append LIMIT if omitted
    if not re.search(r"\bLIMIT\s+\d+\b", without_strings, flags=re.IGNORECASE):
        final_sql = f"{final_sql}\nLIMIT {int(default_limit)}"

    return final_sql


def _get_gemini_api_key() -> str | None:
    """Load GEMINI_API_KEY strictly from st.secrets or environment (.env)."""
    load_dotenv()
    try:
        if "GEMINI_API_KEY" in st.secrets:
            val = str(st.secrets["GEMINI_API_KEY"]).strip()
            if val:
                return val
    except Exception:
        pass
    env_val = os.getenv("GEMINI_API_KEY", "").strip()
    return env_val if env_val and env_val != "your_gemini_api_key_here" else None


def _generate_sql_with_gemini(api_key: str, question: str) -> str:
    """Call Gemini API to translate a business question to DuckDB SQL."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    resp = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=question,
        config=types.GenerateContentConfig(
            system_instruction=SCHEMA_SYSTEM_PROMPT,
            temperature=0.0,
        ),
    )
    return (resp.text or "").strip()


def _summarize_result_with_gemini(api_key: str, question: str, sql: str, preview_md: str) -> str:
    """Generate a concise 1–2 sentence plain-English answer grounded in SQL output."""
    from google import genai

    client = genai.Client(api_key=api_key)
    prompt = (
        f"Question: {question}\n"
        f"SQL run: {sql}\n"
        f"Result preview:\n{preview_md}\n\n"
        "Write a crisp 1–2 sentence executive answer strictly using the numbers above. "
        "Format currency in INR (₹)."
    )
    resp = client.models.generate_content(model=GEMINI_MODEL, contents=prompt)
    return (resp.text or "").strip()


def render_sql_chat_tab(con: duckdb.DuckDBPyConnection) -> None:
    """Render the 'Ask the Data' read-only Text-to-DuckDB SQL chat tab."""
    st.markdown(
        "<div class='section-finding'>Query cleaned DuckDB tables in plain English "
        "with strict read-only guardrails.</div>",
        unsafe_allow_html=True,
    )
    st.caption(
        "Powered by Gemini API — single-statement `SELECT`/`WITH` only, DDL/DML/file-IO blocked, auto `LIMIT 500`."
    )

    api_key = _get_gemini_api_key()
    if not api_key:
        st.info(
            "💡 **`GEMINI_API_KEY` is not configured.** Add `GEMINI_API_KEY=...` to your local `.env` "
            "(gitignored) or Streamlit Community Cloud Secrets to enable live Text-to-SQL chat. "
            "You can still inspect the verified Q1–Q12 SQL queries in `report/q1_q12_answer_table.md`."
        )
        return

    st.markdown("**Try an example question:**")
    ex_cols = st.columns(2)
    selected_example = None
    for idx, q_text in enumerate(EXAMPLE_QUESTIONS):
        if ex_cols[idx % 2].button(q_text, key=f"ex_q_{idx}", width="stretch"):
            selected_example = q_text

    user_question = st.text_input(
        "Ask a question about Zippto Night Owl data:",
        value=selected_example or "",
        placeholder="e.g., What is the night repeat rate in Mumbai vs Bengaluru?",
    )

    if st.button("Run Query", type="primary", disabled=not user_question.strip()) or selected_example:
        question = (selected_example or user_question).strip()
        with st.spinner("Generating read-only DuckDB SQL..."):
            try:
                raw_sql = _generate_sql_with_gemini(api_key, question)
                safe_sql = validate_and_limit_sql(raw_sql)
                res_df = con.execute(safe_sql).df()
            except ValueError as guard_err:
                st.error(f"SQL Guardrail Blocked Query: {guard_err}")
                return
            except Exception as exc:
                st.error(f"Query execution failed: {exc}")
                return

        if not res_df.empty:
            with st.spinner("Summarizing answer..."):
                try:
                    preview_md = res_df.head(15).to_csv(index=False)
                    summary = _summarize_result_with_gemini(api_key, question, safe_sql, preview_md)
                    st.success(summary)
                except Exception:
                    st.info("Query succeeded — see the results table below.")
        else:
            st.info("Query executed cleanly and returned 0 rows.")

        st.markdown(f"**Results ({len(res_df)} rows):**")
        st.dataframe(res_df, width="stretch", hide_index=True)

        with st.expander("View Generated Read-Only SQL", expanded=False):
            st.code(safe_sql, language="sql")
