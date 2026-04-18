"""Thin wrapper around the Notion API for the expense tracker.

Handles three things:
  1. Uploading a receipt file via Notion's file-upload endpoint.
  2. Creating a page in the Expenses database with the receipt attached.
  3. Listing recent expense pages so submitters see what was just filed.

All network errors surface as NotionError so the UI can show them cleanly.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

import requests

NOTION_API = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"


class NotionError(RuntimeError):
    """Raised when the Notion API returns a non-2xx response."""


@dataclass
class Expense:
    expense_date: date
    amount: float
    vendor: str
    category: str
    property_name: str
    payment_method: str
    submitted_by: str
    notes: str
    status: str = "Pending"


class NotionClient:
    def __init__(self, token: str, database_id: str):
        if not token or not database_id:
            raise ValueError("Notion token and database_id are required")
        self.token = token
        self.database_id = database_id

    # ---------- internal helpers ----------
    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Notion-Version": NOTION_VERSION,
        }
        if extra:
            headers.update(extra)
        return headers

    def _raise_for_status(self, resp: requests.Response, action: str) -> None:
        if resp.status_code >= 400:
            try:
                payload = resp.json()
                msg = payload.get("message") or payload
            except ValueError:
                msg = resp.text
            raise NotionError(f"{action} failed ({resp.status_code}): {msg}")

    # ---------- file upload ----------
    def upload_file(self, filename: str, content: bytes, content_type: str) -> str:
        """Upload a single-part file to Notion and return the file_upload id."""
        create_resp = requests.post(
            f"{NOTION_API}/file_uploads",
            headers=self._headers({"Content-Type": "application/json"}),
            json={"mode": "single_part", "filename": filename},
            timeout=30,
        )
        self._raise_for_status(create_resp, "Create file upload")
        upload_id = create_resp.json()["id"]

        send_resp = requests.post(
            f"{NOTION_API}/file_uploads/{upload_id}/send",
            headers=self._headers(),
            files={"file": (filename, content, content_type)},
            timeout=120,
        )
        self._raise_for_status(send_resp, "Send file bytes")
        return upload_id

    # ---------- database / pages ----------
    def get_database(self) -> dict[str, Any]:
        resp = requests.get(
            f"{NOTION_API}/databases/{self.database_id}",
            headers=self._headers(),
            timeout=30,
        )
        self._raise_for_status(resp, "Fetch database")
        return resp.json()

    def create_expense(
        self,
        expense: Expense,
        receipt_upload_id: str | None = None,
        receipt_filename: str | None = None,
    ) -> dict[str, Any]:
        title = f"{expense.vendor} — ${expense.amount:,.2f} — {expense.expense_date.isoformat()}"
        properties: dict[str, Any] = {
            "Name": {"title": [{"text": {"content": title}}]},
            "Date": {"date": {"start": expense.expense_date.isoformat()}},
            "Amount": {"number": float(expense.amount)},
            "Vendor": {"rich_text": [{"text": {"content": expense.vendor}}]},
            "Category": {"select": {"name": expense.category}},
            "Property": {"select": {"name": expense.property_name}},
            "Payment Method": {"select": {"name": expense.payment_method}},
            "Submitted By": {"select": {"name": expense.submitted_by}},
            "Status": {"select": {"name": expense.status}},
            "Notes": {"rich_text": [{"text": {"content": expense.notes or ""}}]},
        }

        if receipt_upload_id:
            properties["Receipt"] = {
                "files": [
                    {
                        "name": receipt_filename or "receipt",
                        "type": "file_upload",
                        "file_upload": {"id": receipt_upload_id},
                    }
                ]
            }

        resp = requests.post(
            f"{NOTION_API}/pages",
            headers=self._headers({"Content-Type": "application/json"}),
            json={
                "parent": {"database_id": self.database_id},
                "properties": properties,
            },
            timeout=30,
        )
        self._raise_for_status(resp, "Create expense page")
        return resp.json()

    def list_recent_expenses(self, page_size: int = 10) -> list[dict[str, Any]]:
        resp = requests.post(
            f"{NOTION_API}/databases/{self.database_id}/query",
            headers=self._headers({"Content-Type": "application/json"}),
            json={
                "page_size": page_size,
                "sorts": [{"timestamp": "created_time", "direction": "descending"}],
            },
            timeout=30,
        )
        self._raise_for_status(resp, "Query expenses")
        return resp.json().get("results", [])


def extract_select_options(db_schema: dict[str, Any], prop: str) -> list[str]:
    """Pull the existing options off a Notion select property so the form can
    offer them as a dropdown. Returns [] if the property is missing."""
    prop_def = (db_schema.get("properties") or {}).get(prop, {})
    options = prop_def.get("select", {}).get("options") or []
    return [opt["name"] for opt in options if opt.get("name")]
