# SharePoint and ERP integration

## SharePoint (Microsoft Graph)

PO PDFs are expected to live in a customer SharePoint document library. The
backend includes:

- `LocalFolderConnector` — development and manual folder sync
- `GraphSharePointConnector` — stub with **delta query** design (not full impl)

### Azure AD app: Sites.Selected

Use a dedicated Entra ID application registration:

1. **Application permission**: `Sites.Selected` (not broad `Sites.Read.All` unless required for bootstrap).
2. **Admin consent** in the tenant.
3. **Grant site access** via Graph:

   ```http
   POST https://graph.microsoft.com/v1.0/sites/{site-id}/permissions
   ```

   Bind the app to the PO document library site only.

4. Store **tenant ID**, **client ID**, and **client secret** (or certificate) in
   environment variables — never in source code.

### Delta sync (intended design)

Implemented in `GraphSharePointConnector.delta_query_design()`:

| Step | Action |
|------|--------|
| Initial | `GET /sites/{siteId}/drives/{driveId}/root/delta` |
| Page | Follow `@odata.nextLink` until `@odata.deltaLink` is returned |
| Persist | Save `deltaLink` in job payload or connector state |
| Filter | Ingest `*.pdf` only; set `document.sharepoint_url` |
| Worker | Enqueue `ingest` jobs for new/changed files |

Full Graph HTTP client, token acquisition, and webhook/alternate polling are
**Phase 8+** follow-ups.

---

## ERP embedding (iframe / widget SSO)

For surfacing PO search inside an ERP shell:

| Option | Description |
|--------|-------------|
| **Iframe embed** | Host the Next.js UI in an iframe; pass Entra ID OIDC session via same tenant SSO. |
| **Widget + API** | ERP loads a small JS widget calling `/api/chat` and `/api/pos` with bearer tokens. |
| **Stub today** | `X-Stub-Role` header and `AUTH_STUB_*` env vars for local RBAC testing. |

### Recommended production path

1. Replace auth stub with **Entra ID OIDC** (authorization code + PKCE).
2. Register redirect URIs for the frontend and optional ERP widget origin.
3. Map Entra **app roles** → `admin` | `reviewer` | `viewer` (same as `require_role`).
4. Use **CORS** `cors_origins` for allowed ERP parent origins when not using iframe same-site cookies.

### iframe considerations

- Set `Content-Security-Policy: frame-ancestors` to ERP host(s) only.
- Avoid passing secrets in query strings; rely on OIDC session cookies or short-lived tokens.
- Chat and RFP responses include `currency_conversion_note` — display in ERP UI footer.

---

## Local development without SharePoint

```powershell
cd backend
python -m app.cli ingest ../samples/ --resume
```

Or point `LocalFolderConnector` at a synced OneDrive/SharePoint folder.