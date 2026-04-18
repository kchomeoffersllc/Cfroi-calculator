# 🧾 Expense Uploader → Notion

A lightweight Streamlit app that replaces the "take a picture, send it on
WhatsApp, hope the bookkeeper sees it" workflow. Owner, admin, and
bookkeeper (Flor) submit receipts through a single mobile-friendly form
that writes straight into a shared Notion database. Flor then reconciles
from Notion into DoorLoop — with every receipt attached in one place.

## What it does

- Short form: date, amount, vendor, property, category, payment method,
  notes — plus a receipt photo or PDF.
- Uploads the receipt via Notion's file-upload API and attaches it to
  the page (no third-party image host needed).
- Creates one row per expense in the Notion Expenses database.
- Shows the 8 most recent submissions so submitters can confirm it
  landed.
- Drop-downs auto-populate from the database's existing Select options,
  so Flor controls categories / properties / statuses in Notion.

## One-time Notion setup

1. Create a Notion database called **Expenses** (full-page) with these
   properties, matching names exactly:

   | Property         | Type            |
   | ---------------- | --------------- |
   | Name             | Title           |
   | Date             | Date            |
   | Amount           | Number ($ format) |
   | Vendor           | Text            |
   | Category         | Select          |
   | Property         | Select          |
   | Payment Method   | Select          |
   | Submitted By     | Select          |
   | Status           | Select          |
   | Notes            | Text            |
   | Receipt          | Files & media   |

2. Create an internal integration at
   <https://www.notion.so/profile/integrations>, copy the token.
3. Open the Expenses database → `⋯` → **Connections** → add your
   integration so it can write to the database.
4. Grab the database ID from the URL
   (`notion.so/workspace/<DATABASE_ID>?v=…`).
5. Create `.streamlit/secrets.toml` from the example:

   ```toml
   NOTION_TOKEN = "secret_..."
   NOTION_DATABASE_ID = "..."
   ```

## Run locally

```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
```

Open the URL on a phone to submit receipts in the field.

## Deploy

Works out of the box on [Streamlit Community Cloud](https://streamlit.io/cloud).
Set `NOTION_TOKEN` and `NOTION_DATABASE_ID` in the app's Secrets panel.

## Suggested Notion workflow for Flor

- **Status = Pending** → new submissions land here.
- Flor opens Notion, reviews attached receipt, enters into DoorLoop,
  then flips Status to **In DoorLoop** or **Reconciled**.
- Use Notion database views to filter by Property or Status, or group
  by Category for month-end reporting.
