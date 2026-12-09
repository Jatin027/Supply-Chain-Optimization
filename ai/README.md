# Supply Chain AI Assistant

The assistant is a grounded chat interface for the calculated supply-chain KPIs. It reads the aggregated artifact at `data/processed/kpi_summary.json` and can answer questions about:

- overall revenue, profit, fill rate and delayed orders
- category and regional service levels
- monthly revenue and delay trends
- supplier revenue and fill-rate watchlists
- practical improvement priorities

## Run locally

From the project root:

```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
```

The app works in **local KPI mode** without an API key. To enable conversational OpenAI answers, copy `.env.example` to `.env` and add:

```text
OPENAI_API_KEY=your-key
OPENAI_MODEL=gpt-4o-mini
```

Alternatively, put the same values in `.streamlit/secrets.toml`. Both files are ignored by Git. The raw processed CSV is not sent to the model; only the aggregated KPI summary is included in the prompt.

## Example questions

- `Give me the overall supply-chain summary`
- `Where are delays highest?`
- `Which suppliers need attention?`
- `What should I improve first?`
