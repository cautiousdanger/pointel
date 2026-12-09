# Google Drive → PO extract → Excel → Chatbot

## Flow

1. Put all PO files (PDF / Word / images) in one Google Drive **folder**.
2. Share the folder:
   - **Anyone with the link** (viewer), **or**
   - Share with your Google **service account** email.
3. In the app (**Upload PO** page), paste the folder link → **Sync & extract all POs**.
4. Files download into Postgres via the same ingest worker.
5. Excel downloads:
   - **Combined Excel** — `/api/pos/export?format=xlsx`
   - **ZIP (1 Excel per PO)** — `/api/pos/exports/zip` (also auto-written under `/data/uploads/excel_exports` after each ingest; path stored on `po_master.excel_export_path` in Postgres)
6. Use the floating **Chatbot** (or **Chatbot** tab). Answers come live from Postgres (header, `extra_fields`, line items, terms, and `source_text`) — not from browser/cache memory.

## Backend env

```env
# Public / link-shared folders
GOOGLE_DRIVE_API_KEY=your_google_cloud_api_key

# OR private folders (JSON string or path to JSON file)
GOOGLE_SERVICE_ACCOUNT_JSON=/secrets/sa.json
```

Create an API key in Google Cloud Console with **Google Drive API** enabled.
For service accounts, enable Drive API and share the folder with `...@....iam.gserviceaccount.com`.

## API

- `GET /api/drive/ping` — credentials configured?
- `POST /api/drive/sync` — `{ "folder_url": "https://drive.google.com/drive/folders/..." }`
- `POST /api/chat` — `{ "question": "..." }`
- `GET /api/pos/export?format=xlsx` — combined Excel
