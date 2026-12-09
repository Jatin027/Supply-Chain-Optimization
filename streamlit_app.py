"""Streamlit entry point for the Supply Chain AI Assistant."""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from ai.assistant_engine import (
    DEFAULT_MODEL,
    _format_currency,
    _format_percent,
    answer_question,
    load_kpi_summary,
)

PROJECT_ROOT = Path(__file__).resolve().parent
load_dotenv(PROJECT_ROOT / ".env")

st.set_page_config(
    page_title="Supply Chain AI Assistant",
    page_icon=":material/psychology:",
    layout="wide",
)


@st.cache_data(ttl="15m", max_entries=4)
def get_kpi_summary() -> dict:
    """Cache the small aggregated KPI artifact between Streamlit reruns."""

    return load_kpi_summary()


def read_setting(name: str, default: str = "") -> str:
    """Read a setting from Streamlit secrets first, then environment variables."""

    try:
        value = st.secrets[name]
    except Exception:
        value = os.getenv(name, default)
    return str(value or default)


def render_kpi_snapshot(summary: dict) -> None:
    overall = summary["overall"]
    with st.container(horizontal=True):
        st.metric("Revenue", _format_currency(overall["revenue_usd"]), border=True)
        st.metric("Profit", _format_currency(overall["profit_usd"]), border=True)
        st.metric(
            "Delayed orders",
            _format_percent(overall["delayed_orders_pct"]),
            border=True,
        )
        st.metric("Fill rate", _format_percent(overall["fill_rate_pct"]), border=True)
        st.metric(
            "Reorder compliance",
            _format_percent(overall["reorder_point_compliance_pct"]),
            border=True,
        )


def render_explorer(summary: dict) -> None:
    categories = pd.DataFrame(summary.get("by_category", []))
    monthly = pd.DataFrame(summary.get("by_month", []))
    regions = pd.DataFrame(summary.get("by_region", []))

    with st.expander("Explore the calculated KPI snapshot"):
        if categories.empty:
            st.info("No category summary is available.")
            return

        category_view = categories.rename(
            columns={
                "Product_Category": "Category",
                "revenue_usd": "Revenue",
                "profit_usd": "Profit",
                "delayed_orders_pct": "Delayed orders %",
                "fill_rate_pct": "Fill rate %",
            }
        )
        monthly_view = monthly.rename(
            columns={"revenue_usd": "Revenue", "delayed_orders_pct": "Delayed orders %"}
        )
        if not monthly_view.empty:
            monthly_view["Period"] = pd.to_datetime(
                monthly_view["Year"].astype(str)
                + "-"
                + monthly_view["Month"].astype(str).str.zfill(2)
                + "-01"
            )

        left, right = st.columns(2)
        with left:
            st.subheader("Revenue by category")
            st.bar_chart(category_view, x="Category", y="Revenue")
        with right:
            st.subheader("Monthly revenue trend")
            if monthly_view.empty:
                st.info("No monthly trend is available.")
            else:
                st.line_chart(monthly_view, x="Period", y="Revenue")

        st.subheader("Category performance")
        st.dataframe(
            category_view[
                ["Category", "Revenue", "Profit", "Delayed orders %", "Fill rate %"]
            ],
            column_config={
                "Revenue": st.column_config.NumberColumn("Revenue", format="$%.0f"),
                "Profit": st.column_config.NumberColumn("Profit", format="$%.0f"),
                "Delayed orders %": st.column_config.NumberColumn(
                    "Delayed orders %", format="%.2f%%"
                ),
                "Fill rate %": st.column_config.NumberColumn(
                    "Fill rate %", format="%.2f%%"
                ),
            },
            hide_index=True,
        )

        if not regions.empty:
            with st.container(border=True):
                st.subheader("Regional service levels")
                region_view = regions.rename(
                    columns={
                        "Warehouse_Location": "Region",
                        "delayed_orders_pct": "Delayed orders %",
                        "fill_rate_pct": "Fill rate %",
                        "avg_warehouse_utilization_pct": "Warehouse utilisation %",
                    }
                )
                st.dataframe(
                    region_view[
                        [
                            "Region",
                            "Delayed orders %",
                            "Fill rate %",
                            "Warehouse utilisation %",
                        ]
                    ],
                    column_config={
                        "Delayed orders %": st.column_config.NumberColumn(
                            format="%.2f%%"
                        ),
                        "Fill rate %": st.column_config.NumberColumn(format="%.2f%%"),
                        "Warehouse utilisation %": st.column_config.NumberColumn(
                            format="%.2f%%"
                        ),
                    },
                    hide_index=True,
                )


summary = get_kpi_summary()
api_key = read_setting("OPENAI_API_KEY")
model = read_setting("OPENAI_MODEL", DEFAULT_MODEL)

st.title("Supply Chain AI Assistant")
st.caption(
    "Ask questions about the verified supply-chain KPIs, trends, suppliers and operational priorities."
)
render_kpi_snapshot(summary)

with st.sidebar:
    st.header("Assistant settings")
    if api_key:
        st.success("OpenAI mode enabled", icon=":material/auto_awesome:")
        st.caption(f"Model: {model}")
    else:
        st.info("Local KPI mode is active. Add OPENAI_API_KEY for conversational answers.")
    st.caption("Context source: data/processed/kpi_summary.json")
    st.caption("The raw 200k-row CSV is not sent to the model.")
    if st.button("Clear conversation", icon=":material/delete_sweep:"):
        st.session_state.messages = []
        st.rerun()

render_explorer(summary)

suggestions = {
    ":material/monitoring: Give me the overall supply-chain summary": "Give me the overall supply-chain summary",
    ":material/local_shipping: Where are delays highest?": "Where are delays highest?",
    ":material/groups: Which suppliers need attention?": "Which suppliers need attention?",
    ":material/lightbulb: What should I improve first?": "What should I improve first?",
}

st.subheader("Ask the assistant")
st.session_state.setdefault("messages", [])

suggestion_prompt = None
if not st.session_state.messages:
    selected = st.pills(
        "Try asking",
        list(suggestions),
        label_visibility="collapsed",
    )
    suggestion_prompt = suggestions.get(selected)

for message in st.session_state.messages:
    avatar = ":material/psychology:" if message["role"] == "assistant" else None
    with st.chat_message(message["role"], avatar=avatar):
        st.markdown(message["content"])

typed_prompt = st.chat_input(
    "Ask about revenue, delays, fill rate, suppliers or recommendations",
    submit_mode="disable",
)
prompt = typed_prompt or suggestion_prompt

if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant", avatar=":material/psychology:"):
        with st.spinner("Analysing the KPI context..."):
            response = answer_question(
                prompt,
                summary,
                api_key=api_key,
                model=model,
                history=st.session_state.messages[:-1],
            )
        st.markdown(response)

    st.session_state.messages.append({"role": "assistant", "content": response})
