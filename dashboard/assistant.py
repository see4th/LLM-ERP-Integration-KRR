"""Page 7: the AI Business Assistant."""

import streamlit as st

from dashboard.common import get_settings, load_data_or_stop, page_header, show_chart, show_table
from src import eda
from src.llm_assistant import Answer, BusinessAssistant
from src.query_engine import BusinessData, ToolResult

EXAMPLE_GROUPS = {
    "Sales": ["What are the total sales this month?", "Which product generates the highest revenue?",
              "Show me the top five selling products."],
    "Compare": ["Compare sales between different regions.", "What is the average profit margin?",
                "Analyze the monthly sales trend."],
    "Stock and suppliers": ["Which products have low stock?", "Who are our biggest suppliers?",
                            "Draft purchase orders for low stock."],
    "Company": ["What is our result after salaries?", "How many employees work in each department?",
                "Give me recommendations to improve business performance."],
}
EXAMPLES = [question for group in EXAMPLE_GROUPS.values() for question in group]


def _plain(text: str) -> str:
    """Show text exactly as written: no Markdown, links, formulas or HTML from data or AI."""
    for character in "\\`*_{}[]()#+-.!|~<>$:":
        text = text.replace(character, "\\" + character)
    return text


def _label(text: str) -> None:
    st.markdown(f'<div class="block-label">{text}</div>', unsafe_allow_html=True)


def _show_result(result: ToolResult, data: BusinessData, key: str) -> None:
    st.markdown(f"**{_plain(result.title)}**")
    st.caption(_plain(result.period))
    for fact in result.facts:
        st.markdown(f"- {_plain(fact)}")
    table = result.table
    if table is None or table.empty:
        return
    kind, _, metric = (result.chart or "").partition(":")
    if kind == "trend":
        show_chart(eda.sales_trend(table.sort_values("month"), data.currency), key)
    elif kind == "years":
        show_chart(eda.yearly_bars(table, data.currency), key)
    elif kind == "stock":
        show_chart(eda.ranked_bars(table, "product_category", "units", "Units in stock by category"), key)
    elif kind == "finance":
        show_chart(eda.finance_years(table, data.currency), key)
    elif kind == "staff":
        show_chart(eda.ranked_bars(table, "department", "employees", "Employees by department"), key)
    elif kind == "suppliers":
        show_chart(eda.ranked_bars(table, "supplier", "spending", "Purchases by supplier", data.currency), key)
    elif kind in ("products", "regions", "categories") and len(table) > 1:
        label = {"products": "product_name", "regions": "region", "categories": "product_category"}[kind]
        show_chart(eda.ranked_bars(table, label, metric, result.title, data.currency), key)
    with st.expander("Show the table", expanded=result.chart is None):
        show_table(table, data.currency)


def _show_answer(answer: Answer, data: BusinessData, key: str) -> None:
    if answer.notice:
        st.warning(answer.notice, icon=":material/cloud_off:")
    if answer.message:
        st.markdown(_plain(answer.message))
    if answer.results:
        _label("Calculated from your data")
        for index, result in enumerate(answer.results):
            _show_result(result, data, f"{key}_{index}")
    advice = [item for result in answer.results for item in result.recommendations]
    if advice:
        _label("Recommended actions (suggestions from business rules, not calculated facts)")
        for item in advice:
            st.markdown(f"- **{_plain(item.title)}** ({item.priority} priority): {_plain(item.action)}")
    if answer.ai_text:
        _label("AI explanation and suggestions (written by a language model, please check)")
        with st.container(border=True):
            for line in filter(None, map(str.strip, answer.ai_text.splitlines())):
                st.markdown(_plain(line))
        if answer.unverified_numbers:
            st.warning("These numbers in the AI text were not found in the calculated results: "
                       f"{_plain(', '.join(answer.unverified_numbers))}. Do not rely on them.",
                       icon=":material/warning:")
    st.caption(f"{'AI mode' if answer.mode == 'ai' else 'Demo mode'}, answered in {answer.seconds:.1f} seconds")


def render() -> None:
    page_header("AI Business Assistant", "Ask questions about your business in everyday language.",
                "Type a question, or click an example.\n\n**Calculated from your data** is always calculated by the app. "
                "**AI explanation** is written by the AI, so check it.\n\nThe assistant can only read. It cannot change "
                "your data.")
    data, settings = load_data_or_stop(), get_settings()
    assistant = BusinessAssistant(data, settings)
    if assistant.mode == "ai":
        st.markdown('<span class="mode-badge mode-ai">AI mode</span>', unsafe_allow_html=True)
        st.caption("Your question and calculated totals are sent to the configured AI service. "
                   "Customer and employee records are not sent.")
    else:
        st.markdown('<span class="mode-badge mode-demo">Demo mode</span>', unsafe_allow_html=True)
        st.caption("No AI service is configured, so keyword rules choose the calculation. The numbers are real. "
                   "To use AI mode, add LLM_API_KEY and LLM_MODEL to the .env file and restart.")

    history: list[Answer] = st.session_state.setdefault("assistant_history", [])
    question = st.chat_input("Ask about sales, stock, finance, staff or suppliers", max_chars=1000)
    with st.expander("Example questions", expanded=not history):
        columns = st.columns(2)
        for index, (group, examples) in enumerate(EXAMPLE_GROUPS.items()):
            column = columns[index % 2]
            column.markdown(f"**{group}**")
            for example in examples:
                if column.button(example, key=f"example_{EXAMPLES.index(example)}", width="stretch"):
                    question = example
    if history and st.button("Clear conversation"):
        history.clear()
        st.rerun()

    for index, answer in enumerate(history):
        with st.chat_message("user"):
            st.markdown(_plain(answer.question))
        with st.chat_message("assistant"):
            _show_answer(answer, data, f"answer_{index}")
    if question:
        with st.chat_message("user"):
            st.markdown(_plain(question))
        with st.chat_message("assistant"):
            with st.spinner("Analysing your data..."):
                answer = assistant.ask(question, history)
            _show_answer(answer, data, f"answer_{len(history)}")
        history.append(answer)
