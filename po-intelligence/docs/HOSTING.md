# Hosting PO Intelligence (LAN / office)

The app runs in Docker on this machine and is reachable on the office network.

## URLs

| Who | URL |
|-----|-----|
| On this PC | http://localhost:3100 |
| Other PCs on LAN | http://172.16.110.79:3100 |
| API (optional direct) | http://172.16.110.79:8100/docs |
| pgAdmin | http://172.16.110.79:5051 |

Frontend calls `/api/...` on the **same host** (Next.js proxies to the backend).  
No need to change API URL when using the LAN IP.

## Start / restart

```powershell
cd po-intelligence
docker compose up -d --build
```

## Requirements

- This PC must stay on (Docker Desktop running)
- Ollama reachable at `OLLAMA_BASE_URL` (currently `http://172.16.200.26:11434`)
- Windows Firewall allows inbound TCP **3100** (and optionally 8100, 5051)
- If your LAN IP changes, update `CORS_ORIGINS` in `.env` and recreate backend

## Firewall (run once as Administrator)

```powershell
netsh advfirewall firewall add rule name="PO Intelligence Frontend 3100" dir=in action=allow protocol=TCP localport=3100
netsh advfirewall firewall add rule name="PO Intelligence Backend 8100" dir=in action=allow protocol=TCP localport=8100
```

## Stop

```powershell
docker compose down
```
