"""Global sidebar filter component for the Streamlit dashboard."""

from __future__ import annotations

from dataclasses import dataclass
import streamlit as st

from src import config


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
    st.sidebar.header("Filters")

    cities = st.sidebar.multiselect(
        "City",
        options=list(config.CANONICAL_CITIES),
        default=list(config.CANONICAL_CITIES),
    )

    hour_bands = st.sidebar.multiselect(
        "Hour Band (IST)",
        options=list(config.HOUR_BAND_ORDER),
        default=list(config.HOUR_BAND_ORDER),
    )

    week_min, week_max = st.sidebar.slider(
        "Week Range (W1–W8 Pre, W9–W16 Post)",
        min_value=1,
        max_value=16,
        value=(9, 16),
        format="W%d",
    )

    experiment_group = st.sidebar.selectbox(
        "Experiment Group",
        options=["All", "free_delivery", "control"],
        index=0,
    )

    st.sidebar.markdown("---")
    st.sidebar.caption(
        "**Fixed Night Store Cost Note:** ₹2,300/store-night applies to 16 night-enabled "
        "stores post-launch (W9–W16) and is allocated across that store-night's orders. "
        "Filtering by `experiment_group` keeps the order-level allocated share so "
        "per-order CM remains apples-to-apples."
    )
    return DashboardFilters(
        cities=cities,
        hour_bands=hour_bands,
        week_min=week_min,
        week_max=week_max,
        experiment_group=experiment_group,
    )
