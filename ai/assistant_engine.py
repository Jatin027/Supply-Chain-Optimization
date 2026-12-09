"""Grounded question answering for the supply-chain KPI dataset.

The engine has two modes:

* Local KPI mode works without an API key and returns deterministic answers.
* OpenAI mode uses the same KPI context to produce conversational answers.

Only aggregated, project-generated KPI data is sent to the model. The raw
200k-row CSV is not included in prompts.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable, Mapping

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_KPI_PATH = PROJECT_ROOT / "data" / "processed" / "kpi_summary.json"
DEFAULT_MODEL = "gpt-4o-mini"

Row = Mapping[str, Any]


def load_kpi_summary(path: str | Path = DEFAULT_KPI_PATH) -> dict[str, Any]:
    """Load the precomputed KPI summary used by the assistant."""

    kpi_path = Path(path)
    if not kpi_path.exists():
        raise FileNotFoundError(f"KPI summary not found: {kpi_path}")

    with kpi_path.open("r", encoding="utf-8") as file:
        summary = json.load(file)

    if not isinstance(summary, dict) or "overall" not in summary:
        raise ValueError("KPI summary must be a JSON object with an 'overall' section")
    return summary


def build_context(summary: Mapping[str, Any]) -> str:
    """Build a compact, JSON-serialised context for the language model."""

    context = {
        "overall": summary.get("overall", {}),
        "by_category": summary.get("by_category", []),
        "by_region": summary.get("by_region", []),
        "by_month": summary.get("by_month", []),
        "top_suppliers_by_revenue": summary.get("top_suppliers_by_revenue", []),
        "weakest_suppliers_by_fill_rate": summary.get(
            "weakest_suppliers_by_fill_rate", []
        ),
    }
    return json.dumps(context, indent=2, ensure_ascii=False, default=str)


def _number(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _format_number(value: Any) -> str:
    return f"{_number(value):,.0f}"


def _format_currency(value: Any) -> str:
    amount = _number(value)
    if abs(amount) >= 1_000_000_000:
        return f"${amount / 1_000_000_000:,.2f}B"
    if abs(amount) >= 1_000_000:
        return f"${amount / 1_000_000:,.2f}M"
    if abs(amount) >= 1_000:
        return f"${amount / 1_000:,.1f}K"
    return f"${amount:,.2f}"


def _format_percent(value: Any) -> str:
    return f"{_number(value):.2f}%"


def _rows(summary: Mapping[str, Any], key: str) -> list[Row]:
    values = summary.get(key, [])
    return [value for value in values if isinstance(value, Mapping)]


def _best_by(rows: Iterable[Row], metric: str, reverse: bool = True) -> Row | None:
    rows = list(rows)
    return max(rows, key=lambda row: _number(row.get(metric)), default=None) if reverse else min(
        rows, key=lambda row: _number(row.get(metric)), default=None
    )


def _named_row(rows: Iterable[Row], label_key: str, question: str) -> Row | None:
    question = question.lower()
    for row in rows:
        label = str(row.get(label_key, ""))
        if label and label.lower() in question:
            return row
    return None


def _category_response(row: Row) -> str:
    category = row.get("Product_Category", "the selected category")
    return (
        f"**{category}**\n\n"
        f"- Revenue: **{_format_currency(row.get('revenue_usd'))}**\n"
        f"- Profit: **{_format_currency(row.get('profit_usd'))}**\n"
        f"- Delayed orders: **{_format_percent(row.get('delayed_orders_pct'))}**\n"
        f"- Fill rate: **{_format_percent(row.get('fill_rate_pct'))}**\n"
        f"- Average delivery time: **{_number(row.get('avg_delivery_time_days')):.2f} days**\n\n"
        "**Interpretation:** use delay rate and fill rate together: a high delay rate points to service risk, while a low fill rate points to availability risk."
    )


def _region_response(row: Row) -> str:
    region = row.get("Warehouse_Location", "the selected region")
    return (
        f"**{region} region**\n\n"
        f"- Revenue: **{_format_currency(row.get('revenue_usd'))}**\n"
        f"- Delayed orders: **{_format_percent(row.get('delayed_orders_pct'))}**\n"
        f"- Fill rate: **{_format_percent(row.get('fill_rate_pct'))}**\n"
        f"- Warehouse utilisation: **{_format_percent(row.get('avg_warehouse_utilization_pct'))}**\n"
        f"- Average lead time: **{_number(row.get('avg_lead_time_days')):.2f} days**"
    )


def _overall_response(summary: Mapping[str, Any]) -> str:
    overall = summary["overall"]
    return (
        "**Current supply-chain snapshot**\n\n"
        f"- Orders: **{_format_number(overall.get('total_orders'))}**\n"
        f"- Revenue: **{_format_currency(overall.get('revenue_usd'))}**\n"
        f"- Profit: **{_format_currency(overall.get('profit_usd'))}**\n"
        f"- Delayed orders: **{_format_percent(overall.get('delayed_orders_pct'))}** "
        f"({_format_number(overall.get('delayed_orders'))} orders)\n"
        f"- Fill rate: **{_format_percent(overall.get('fill_rate_pct'))}**\n"
        f"- Reorder-point compliance: **{_format_percent(overall.get('reorder_point_compliance_pct'))}**\n"
        f"- Warehouse utilisation: **{_format_percent(overall.get('avg_warehouse_utilization_pct'))}**\n\n"
        "**Main signal:** reorder-point compliance is strong, but the fill rate is only about half of demand and delayed orders are material. Prioritise availability and fulfilment execution before increasing inventory broadly."
    )


def local_answer(question: str, summary: Mapping[str, Any]) -> str:
    """Return a deterministic answer when no model API key is configured."""

    question_lower = question.lower().strip()
    categories = _rows(summary, "by_category")
    regions = _rows(summary, "by_region")
    suppliers = _rows(summary, "weakest_suppliers_by_fill_rate")

    supplier_terms = ("supplier", "vendor")
    delay_terms = ("delay", "late", "delivery", "shipment", "on-time")
    recommendation_terms = ("recommend", "action", "improve", "what should", "next step")

    if any(term in question_lower for term in supplier_terms):
        top_supplier = _best_by(_rows(summary, "top_suppliers_by_revenue"), "revenue_usd")
        weakest_supplier = _best_by(suppliers, "fill_rate_pct", reverse=False)
        if top_supplier and weakest_supplier:
            return (
                "**Supplier watchlist**\n\n"
                f"- Highest revenue supplier: **{top_supplier.get('Supplier_ID')}** at **{_format_currency(top_supplier.get('revenue_usd'))}** revenue.\n"
                f"- Weakest fill-rate supplier: **{weakest_supplier.get('Supplier_ID')}** at **{_format_percent(weakest_supplier.get('fill_rate_pct'))}** fill rate and **{_format_percent(weakest_supplier.get('delayed_orders_pct'))}** delayed orders.\n\n"
                "**Recommended action:** review the weakest supplier's service-level agreement, open purchase orders and replenishment variability before adding volume."
            )

    category = _named_row(categories, "Product_Category", question_lower)
    if category:
        return _category_response(category)

    region = _named_row(regions, "Warehouse_Location", question_lower)
    if region:
        return _region_response(region)

    if any(term in question_lower for term in recommendation_terms):
        worst_category = _best_by(categories, "delayed_orders_pct")
        worst_region = _best_by(regions, "delayed_orders_pct")
        weakest_supplier = _best_by(suppliers, "fill_rate_pct", reverse=False)
        return (
            "**Priority actions**\n\n"
            f"1. Investigate **{worst_category.get('Product_Category')}** first; it has the highest category delay rate at **{_format_percent(worst_category.get('delayed_orders_pct'))}**.\n"
            f"2. Review fulfilment capacity and carrier performance in **{worst_region.get('Warehouse_Location')}**; its delay rate is **{_format_percent(worst_region.get('delayed_orders_pct'))}**.\n"
            f"3. Put **{weakest_supplier.get('Supplier_ID')}** on a supplier-improvement plan; its fill rate is **{_format_percent(weakest_supplier.get('fill_rate_pct'))}**.\n\n"
            "Track fill rate, delayed-order rate and lead-time variance weekly to confirm that the actions improve service without creating excess stock."
        )

    if any(term in question_lower for term in ("trend", "monthly", "month", "time series")):
        months = _rows(summary, "by_month")
        best_month = _best_by(months, "revenue_usd")
        worst_month = _best_by(months, "delayed_orders_pct")
        if best_month and worst_month:
            return (
                "**Monthly trend highlights**\n\n"
                f"- Highest revenue month: **{int(_number(best_month.get('Year')))}-{int(_number(best_month.get('Month'))):02d}**, with **{_format_currency(best_month.get('revenue_usd'))}**.\n"
                f"- Highest delay-rate month: **{int(_number(worst_month.get('Year')))}-{int(_number(worst_month.get('Month'))):02d}**, at **{_format_percent(worst_month.get('delayed_orders_pct'))}**.\n"
                "- Use the monthly view to compare revenue growth against service-level deterioration rather than looking at revenue alone."
            )

    if any(term in question_lower for term in delay_terms):
        worst_category = _best_by(categories, "delayed_orders_pct")
        worst_region = _best_by(regions, "delayed_orders_pct")
        return (
            "**Delay analysis**\n\n"
            f"- Overall delayed orders: **{_format_percent(summary['overall'].get('delayed_orders_pct'))}**.\n"
            f"- Highest-risk category: **{worst_category.get('Product_Category')}** at **{_format_percent(worst_category.get('delayed_orders_pct'))}**.\n"
            f"- Highest-risk region: **{worst_region.get('Warehouse_Location')}** at **{_format_percent(worst_region.get('delayed_orders_pct'))}**.\n\n"
            "Start with carrier, supplier and warehouse-level root-cause checks in those two slices."
        )

    return _overall_response(summary)


SYSTEM_PROMPT = """You are Supply Chain Copilot for a retail and logistics analytics project.
Answer only from the supplied KPI context. Never invent a metric, date, supplier, or operational fact.
If the context does not answer the question, say that clearly. Separate calculated observations from recommendations.
Use concise Markdown with a short answer, the relevant numbers and units, and practical next actions when useful.
The context is aggregated project data, not a live production system.
"""


def _history_messages(history: Iterable[Mapping[str, Any]] | None) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = []
    for item in list(history or [])[-8:]:
        role = str(item.get("role", ""))
        content = str(item.get("content", "")).strip()
        if role in {"user", "assistant"} and content:
            messages.append({"role": role, "content": content})
    return messages


def answer_question(
    question: str,
    summary: Mapping[str, Any],
    *,
    api_key: str | None = None,
    model: str = DEFAULT_MODEL,
    history: Iterable[Mapping[str, Any]] | None = None,
) -> str:
    """Answer a question using OpenAI when configured, with a local fallback."""

    question = question.strip()
    if not question:
        return "Ask me about revenue, delays, fill rate, suppliers, regions, categories or recommendations."

    if api_key and api_key.strip():
        try:
            from openai import OpenAI

            messages: list[dict[str, str]] = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "system",
                    "content": "Verified dataset context:\n" + build_context(summary),
                },
                *_history_messages(history),
                {"role": "user", "content": question},
            ]
            client = OpenAI(api_key=api_key.strip())
            response = client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=0.2,
            )
            answer = response.choices[0].message.content or ""
            if answer.strip():
                return answer.strip()
        except Exception:
            fallback = local_answer(question, summary)
            return (
                f"{fallback}\n\n"
                "*OpenAI mode was unavailable for this request, so I showed the local KPI-grounded answer instead.*"
            )

    return local_answer(question, summary)
