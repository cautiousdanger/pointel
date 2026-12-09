# Local Postgres + pgAdmin (Windows)

## Recommended: browse app data in desktop pgAdmin

The app database runs in Docker with **pgvector** (required).  
Connect your **desktop pgAdmin** to it:

| Field | Value |
|--------|--------|
| Host | `localhost` |
| Port | `15432` |
| Maintenance database | `po_intelligence` |
| Username | `po_user` |
| Password | `po_password_change_me` |

Then open: **Databases → po_intelligence → Schemas → public → Tables**

---

## Using native Windows Postgres (`po-intel` on :5433)

### 1. Install pgvector files (done by script)

```powershell
# Download zip for PG16, extract to %TEMP%\pgvector-pg16, then:
# Right-click / Run as Administrator:
.\scripts\install-pgvector-local.ps1
```

Files go to:

- `C:\Program Files\PostgreSQL\16\lib\vector.dll`
- `C:\Program Files\PostgreSQL\16\share\extension\vector*`

### 2. Enable extension

In pgAdmin Query Tool on `po-intel`:

```sql
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
```

### 3. Corporate Application Control (WDAC)

If you see:

> could not load library "...\vector.dll": An Application Control policy has blocked this file

Windows **blocked the unsigned DLL**. IT must allow:

- `C:\Program Files\PostgreSQL\16\lib\vector.dll`

Until then the app **must** keep using Docker Postgres (`localhost:15432`).

### 4. Point the app at local DB (after CREATE EXTENSION works)

In `.env`:

```env
POSTGRES_USER=postgres
POSTGRES_PASSWORD=12345
POSTGRES_DB=po-intel
POSTGRES_HOST=host.docker.internal
POSTGRES_PORT=5433
DATABASE_URL=postgresql+psycopg://postgres:12345@host.docker.internal:5433/po-intel
```

Update `docker-compose.yml` backend/worker `DATABASE_URL` / `POSTGRES_HOST` the same way, remove `depends_on: postgres` (or keep Docker DB unused), then:

```powershell
docker compose up -d --force-recreate backend worker
```
