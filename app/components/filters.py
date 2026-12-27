"""Global sidebar filter component for the Streamlit dashboard."""

from __future__ import annotations

from dataclasses import dataclass
import streamlit as st

from src import config
from src.charts import HOUR_BAND_DISPLAY


@dataclass(frozen=True)
class DashboardFilters:
    cities: list[str]
    hour_bands: list[str]
    week_min: int
    week_max: int
    experiment_group: str  # "All", "free_delivery", "control"

    def build_where_clause(self, alias: str = "u") -> str:
        """Build safe SQL WHERE predicate using allowlisted filter values."""
        clauses = [f"{alias}.week_num BETWEEN {int(self.week_min)} AND {int(self.week_max)}"]

        safe_cities = [c for c in self.cities if c in config.CANONICAL_CITIES]
        if safe_cities and len(safe_cities) < len(config.CANONICAL_CITIES):
            quoted = ", ".join(f"'{c}'" for c in safe_cities)
            clauses.append(f"{alias}.city IN ({quoted})")
        elif not safe_cities:
            clauses.append("1 = 0")

        safe_bands = [b for b in self.hour_bands if b in config.HOUR_BAND_ORDER]
        if safe_bands and len(safe_bands) < len(config.HOUR_BAND_ORDER):
            quoted = ", ".join(f"'{b}'" for b in safe_bands)
            clauses.append(f"{alias}.hour_band IN ({quoted})")
        elif not safe_bands:
            clauses.append("1 = 0")

        if self.experiment_group in ("free_delivery", "control"):
            clauses.append(f"{alias}.experiment_group = '{self.experiment_group}'")

        return " AND ".join(clauses)


def render_sidebar_filters() -> DashboardFilters:
    """Render global sidebar controls and return active DashboardFilters."""
    with st.sidebar:
        st.header("Filters")
        st.caption("Applies to **Overview**, **Unit Economics**, and **Store Drill-Down**.")

        cities = st.multiselect(
            "City",
            options=list(config.CANONICAL_CITIES),
            default=list(config.CANONICAL_CITIES),
        )

        selected_bands = st.pills(
            "Hour Band (IST)",
            options=list(config.HOUR_BAND_ORDER),
            default=list(config.HOUR_BAND_ORDER),
            format_func=lambda b: HOUR_BAND_DISPLAY.get(b, b),
            selection_mode="multi",
        )
        hour_bands = list(selected_bands) if selected_bands is not None else []

        week_min, week_max = st.slider(
            "Week Range (W1–W8 Pre, W9–W16 Post)",
            min_value=1,
            max_value=16,
            value=(9, 16),
            format="W%d",
        )

        experiment_group = st.selectbox(
            "Experiment Group",
            options=["All", "free_delivery", "control"],
            index=0,
        )

        st.markdown("---")
        with st.expander("Fixed Cost Allocation Note", expanded=False):
            st.caption(
                "₹2,300/store-night applies to 16 night-enabled stores post-launch (W9–W16) "
                "and is allocated across that store-night's orders. Filtering by "
                "`experiment_group` keeps the order-level allocated share so per-order CM "
                "remains apples-to-apples."
            )

    return DashboardFilters(
        cities=cities,
        hour_bands=hour_bands,
        week_min=week_min,
        week_max=week_max,
        experiment_group=experiment_group,
    )
