"""Expense capture app — submit receipts straight into Notion.

Replaces the WhatsApp-photo -> bookkeeper workflow: anyone (owner, admin,
Flor the bookkeeper) opens this page on their phone or laptop, fills in a
short form, attaches the receipt photo, and it lands in a shared Notion
database that Flor can then reconcile against DoorLoop.
"""

from __future__ import annotations

import mimetypes
from datetime import date
from typing import Any

import streamlit as st

from notion_client import Expense, NotionClient, NotionError, extract_select_options


DEFAULT_CATEGORIES = [
    "Repairs & Maintenance",
    "Utilities",
    "Supplies",
    "Insurance",
    "Mortgage / Interest",
    "Property Taxes",
    "HOA Fees",
    "Landscaping",
    "Cleaning",
    "Management Fees",
    "Legal & Professional",
    "Marketing",
    "Travel / Mileage",
    "Office",
    "Other",
]

DEFAULT_PAYMENT_METHODS = [
    "Credit Card",
    "Debit Card",
    "Cash",
    "Check",
    "ACH / Bank Transfer",
    "Zelle",
    "Venmo",
    "Other",
]

DEFAULT_SUBMITTERS = ["Owner", "Admin", "Flor (Bookkeeper)", "Other"]
STATUS_OPTIONS = ["Pending", "Reconciled", "In DoorLoop", "Needs Review"]


st.set_page_config(
    page_title="Expense Uploader",
    page_icon="🧾",
    layout="centered",
)


def get_client() -> NotionClient | None:
    token = st.secrets.get("NOTION_TOKEN") if hasattr(st, "secrets") else None
    db_id = st.secrets.get("NOTION_DATABASE_ID") if hasattr(st, "secrets") else None
    if not token or not db_id:
        return None
    return NotionClient(token=token, database_id=db_id)


@st.cache_data(ttl=300, show_spinner=False)
def load_schema(_client: NotionClient) -> dict[str, Any]:
    return _client.get_database()


def options_with_defaults(schema: dict[str, Any], prop: str, defaults: list[str]) -> list[str]:
    existing = extract_select_options(schema, prop)
    # Preserve user ordering of existing Notion options, then append defaults
    # that aren't there yet so the form offers a useful starter set.
    merged = list(existing)
    for item in defaults:
        if item not in merged:
            merged.append(item)
    return merged


def render_expense_card(page: dict[str, Any]) -> None:
    props = page.get("properties", {})

    def _plain(prop_name: str, kind: str) -> str:
        node = props.get(prop_name, {})
        if kind == "title":
            return "".join(t.get("plain_text", "") for t in node.get("title", []))
        if kind == "rich_text":
            return "".join(t.get("plain_text", "") for t in node.get("rich_text", []))
        if kind == "select":
            sel = node.get("select") or {}
            return sel.get("name", "")
        if kind == "date":
            d = node.get("date") or {}
            return d.get("start", "") or ""
        if kind == "number":
            n = node.get("number")
            return f"${n:,.2f}" if isinstance(n, (int, float)) else ""
        return ""

    title = _plain("Name", "title") or "(untitled expense)"
    with st.container(border=True):
        st.markdown(f"**{title}**")
        cols = st.columns(3)
        cols[0].caption(f"Date: {_plain('Date', 'date') or '—'}")
        cols[1].caption(f"Amount: {_plain('Amount', 'number') or '—'}")
        cols[2].caption(f"Status: {_plain('Status', 'select') or '—'}")
        cols = st.columns(3)
        cols[0].caption(f"Property: {_plain('Property', 'select') or '—'}")
        cols[1].caption(f"Category: {_plain('Category', 'select') or '—'}")
        cols[2].caption(f"By: {_plain('Submitted By', 'select') or '—'}")
        notes = _plain("Notes", "rich_text")
        if notes:
            st.caption(notes)
        url = page.get("url")
        if url:
            st.markdown(f"[Open in Notion →]({url})")


def expense_form(client: NotionClient, schema: dict[str, Any]) -> None:
    categories = options_with_defaults(schema, "Category", DEFAULT_CATEGORIES)
    properties = options_with_defaults(schema, "Property", [])
    payment_methods = options_with_defaults(schema, "Payment Method", DEFAULT_PAYMENT_METHODS)
    submitters = options_with_defaults(schema, "Submitted By", DEFAULT_SUBMITTERS)
    statuses = options_with_defaults(schema, "Status", STATUS_OPTIONS)

    with st.form("expense_form", clear_on_submit=True):
        st.subheader("New expense")

        col1, col2 = st.columns(2)
        expense_date = col1.date_input("Date", value=date.today())
        amount = col2.number_input("Amount ($)", min_value=0.0, step=1.0, format="%.2f")

        vendor = st.text_input("Vendor / merchant", placeholder="Home Depot")

        col3, col4 = st.columns(2)
        if properties:
            property_name = col3.selectbox("Property", options=properties, index=0)
        else:
            property_name = col3.text_input(
                "Property",
                placeholder="e.g. 123 Main St",
                help="Add properties as Select options in your Notion database to get a dropdown.",
            )
        category = col4.selectbox("Category", options=categories)

        col5, col6 = st.columns(2)
        payment_method = col5.selectbox("Payment method", options=payment_methods)
        submitted_by = col6.selectbox("Submitted by", options=submitters)

        status = st.selectbox("Status", options=statuses, index=0)
        notes = st.text_area("Notes", placeholder="Anything Flor should know for reconciliation")

        receipt = st.file_uploader(
            "Receipt photo / PDF",
            type=["png", "jpg", "jpeg", "pdf", "heic", "webp"],
            accept_multiple_files=False,
        )

        submitted = st.form_submit_button("Send to Notion", type="primary", use_container_width=True)

    if not submitted:
        return

    if not vendor.strip():
        st.error("Vendor is required.")
        return
    if amount <= 0:
        st.error("Amount must be greater than zero.")
        return
    if not property_name or not str(property_name).strip():
        st.error("Property is required.")
        return

    expense = Expense(
        expense_date=expense_date,
        amount=float(amount),
        vendor=vendor.strip(),
        category=category,
        property_name=str(property_name).strip(),
        payment_method=payment_method,
        submitted_by=submitted_by,
        notes=notes.strip(),
        status=status,
    )

    try:
        upload_id = None
        filename = None
        if receipt is not None:
            filename = receipt.name
            content_type = receipt.type or mimetypes.guess_type(filename)[0] or "application/octet-stream"
            with st.spinner("Uploading receipt…"):
                upload_id = client.upload_file(filename, receipt.getvalue(), content_type)

        with st.spinner("Saving to Notion…"):
            page = client.create_expense(expense, upload_id, filename)
    except NotionError as exc:
        st.error(f"Notion rejected the submission: {exc}")
        return
    except Exception as exc:  # noqa: BLE001 - surface any network/unknown error to the user
        st.error(f"Something went wrong: {exc}")
        return

    st.success("Expense saved to Notion.")
    page_url = page.get("url")
    if page_url:
        st.markdown(f"[Open it in Notion →]({page_url})")
    # Refresh cached recents panel on the next rerun
    st.cache_data.clear()


def setup_instructions() -> None:
    st.title("🧾 Expense Uploader")
    st.warning(
        "Notion credentials are not configured. Add `NOTION_TOKEN` and "
        "`NOTION_DATABASE_ID` to `.streamlit/secrets.toml` (or the Streamlit "
        "Cloud secrets panel) to enable uploads."
    )
    with st.expander("One-time setup", expanded=True):
        st.markdown(
            """
1. In Notion, create a **database** called *Expenses* (full page).
2. Add these properties — the app writes to them by name:
   - **Name** (Title) · **Date** (Date) · **Amount** (Number, format: US Dollar)
   - **Vendor** (Text) · **Category** (Select) · **Property** (Select)
   - **Payment Method** (Select) · **Submitted By** (Select)
   - **Status** (Select) · **Notes** (Text) · **Receipt** (Files & media)
3. Create an internal integration at
   [notion.so/profile/integrations](https://www.notion.so/profile/integrations)
   and copy the token.
4. Open the Expenses database · **…** menu · **Connections** · add your integration.
5. Copy the database ID from its URL
   (`notion.so/…/<32-char-id>?v=…`).
6. Add both values to `.streamlit/secrets.toml`:
   ```toml
   NOTION_TOKEN = "secret_..."
   NOTION_DATABASE_ID = "..."
   ```
"""
        )


def main() -> None:
    client = get_client()
    if client is None:
        setup_instructions()
        return

    st.title("🧾 Expense Uploader")
    st.caption("Snap it, fill it in, send it to Flor — no more WhatsApp photo hunt.")

    try:
        schema = load_schema(client)
    except NotionError as exc:
        st.error(
            "Couldn't reach the Notion database. Double-check the database ID "
            f"and that the integration has been added to it.\n\n{exc}"
        )
        return

    expense_form(client, schema)

    st.divider()
    st.subheader("Recent submissions")
    try:
        recents = client.list_recent_expenses(page_size=8)
    except NotionError as exc:
        st.info(f"Couldn't load recent expenses: {exc}")
        return

    if not recents:
        st.caption("No expenses yet. Yours will show up here once submitted.")
        return

    for page in recents:
        render_expense_card(page)


if __name__ == "__main__":
    main()
