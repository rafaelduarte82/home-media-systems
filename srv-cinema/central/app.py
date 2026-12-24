import asyncio
import json
import os
import httpx
from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel

app = FastAPI()

PROWLARR_URL = os.getenv("PROWLARR_URL", "http://prowlarr:9696")
PROWLARR_KEY = os.getenv("PROWLARR_API_KEY", "")
JELLYFIN_URL = os.getenv("JELLYFIN_URL", "http://jellyfin:8096")
JELLYFIN_KEY = os.getenv("JELLYFIN_API_KEY", "")
QBIT_URL = os.getenv("QBIT_URL", "http://qbittorrent:8080")
QBIT_USER = os.getenv("QBIT_USER", "")
QBIT_PASS = os.getenv("QBIT_PASS", "")
PRESETS_FILE = "/app/presets.json"

class GrabReq(BaseModel):
    guid: str
    indexerId: int
    preset: str = "filmes"

class TorrentActionReq(BaseModel):
    hash: str
    delete_files: bool = True

def load_presets():
    try:
        with open(PRESETS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"todos": {"label": "Todos", "min_gb": 0, "max_gb": 999, "min_seeders": 0, "block": [], "save_path": "/downloads/filmes"}}

def jf_headers():
    return {"Authorization": f'MediaBrowser Token="{JELLYFIN_KEY}"'}

async def qbit_auth(client: httpx.AsyncClient):
    if QBIT_USER and QBIT_PASS:
        await client.post(
            f"{QBIT_URL}/api/v2/auth/login",
            data={"username": QBIT_USER, "password": QBIT_PASS},
        )

@app.get("/")
def home():
    return FileResponse("index.html")

@app.get("/api/config")
def get_config():
    return {
        "port_jellyfin": os.getenv("PORT_JELLYFIN", "42001"),
        "port_prowlarr": os.getenv("PORT_PROWLARR", "42002"),
        "port_qbit": os.getenv("PORT_QBIT", "42003"),
        "port_stremio": os.getenv("PORT_STREMIO", "42010"),
        "port_sunshine": os.getenv("PORT_SUNSHINE", "42013"),
        "port_etl_mgr": os.getenv("PORT_ETL_MGR", "42014"),
    }

@app.get("/api/presets")
def get_presets():
    return load_presets()

@app.get("/api/search")
async def search(q: str, preset: str = "filmes"):
    presets = load_presets()
    cfg = presets.get(preset, {"min_gb": 0, "max_gb": 999, "min_seeders": 0, "block": []})
    async with httpx.AsyncClient(timeout=20.0) as client:
        r = await client.get(
            f"{PROWLARR_URL}/api/v1/search",
            params={"query": q, "type": "search"},
            headers={"X-Api-Key": PROWLARR_KEY},
        )
        if r.status_code != 200:
            raise HTTPException(status_code=502, detail="Erro ao consultar Prowlarr")
        items = r.json()

    results = []
    gb = 1024**3
    min_b = cfg.get("min_gb", 0) * gb
    max_b = cfg.get("max_gb", 999) * gb
    min_s = cfg.get("min_seeders", 0)
    blocked = [b.lower() for b in cfg.get("block", [])]

    for it in items:
        title = it.get("title", "")
        low = title.lower()
        size = it.get("size", 0) or 0
        seeders = it.get("seeders", 0) or 0
        if seeders < min_s or size < min_b or size > max_b:
            continue
        if any(b in low for b in blocked):
            continue
        results.append({
            "title": title,
            "size_gb": round(size / gb, 2),
            "seeders": seeders,
            "indexer": it.get("indexer", ""),
            "guid": it.get("guid", ""),
            "indexerId": it.get("indexerId", 0),
        })
    results.sort(key=lambda x: x["seeders"], reverse=True)
    return results[:25]

@app.post("/api/grab")
async def grab(req: GrabReq):
    presets = load_presets()
    target_path = presets.get(req.preset, {}).get("save_path", "/downloads/filmes")

    async with httpx.AsyncClient(timeout=20.0) as client:
        await qbit_auth(client)
        before_r = await client.get(f"{QBIT_URL}/api/v2/torrents/info")
        before_hashes = {t.get("hash") for t in before_r.json()} if before_r.status_code == 200 else set()

        r = await client.post(
            f"{PROWLARR_URL}/api/v1/search",
            json={"guid": req.guid, "indexerId": req.indexerId},
            headers={"X-Api-Key": PROWLARR_KEY},
        )
        if r.status_code not in (200, 201):
            raise HTTPException(status_code=502, detail="Falha ao enviar para o qBittorrent")

        # Aguarda o torrent aparecer no qBit e move para a pasta do preset
        if target_path and target_path != "/downloads/filmes":
            for _ in range(6):
                await asyncio.sleep(0.8)
                after_r = await client.get(f"{QBIT_URL}/api/v2/torrents/info")
                if after_r.status_code == 200:
                    new_hashes = [t.get("hash") for t in after_r.json() if t.get("hash") not in before_hashes]
                    if new_hashes:
                        await client.post(
                            f"{QBIT_URL}/api/v2/torrents/setLocation",
                            data={"hashes": "|".join(new_hashes), "location": target_path},
                        )
                        break

    return {"ok": True, "save_path": target_path}

@app.get("/api/queue")
async def queue():
    async with httpx.AsyncClient(timeout=10.0) as client:
        await qbit_auth(client)
        r = await client.get(f"{QBIT_URL}/api/v2/torrents/info")
        if r.status_code == 403:
            return {"auth_required": True, "items": []}
        if r.status_code != 200:
            return {"auth_required": False, "items": []}
        data = r.json()
    items = [
        {
            "hash": t.get("hash", ""),
            "name": t.get("name", ""),
            "progress": round((t.get("progress", 0) or 0) * 100, 1),
            "speed_mb": round((t.get("dlspeed", 0) or 0) / (1024**2), 2),
            "state": t.get("state", ""),
            "seeds": t.get("num_seeds", 0) or 0,
            "seeds_total": t.get("num_complete", 0) or 0,
            "leechs": t.get("num_leechs", 0) or 0,
            "leechs_total": t.get("num_incomplete", 0) or 0,
        }
        for t in data
    ]
    items.sort(key=lambda x: x["progress"], reverse=True)
    return {"auth_required": False, "items": items}

@app.post("/api/torrent/{action}")
async def torrent_action(action: str, req: TorrentActionReq):
    async with httpx.AsyncClient(timeout=10.0) as client:
        await qbit_auth(client)
        if action == "pause":
            r = await client.post(f"{QBIT_URL}/api/v2/torrents/stop", data={"hashes": req.hash})
            if r.status_code == 404:
                r = await client.post(f"{QBIT_URL}/api/v2/torrents/pause", data={"hashes": req.hash})
        elif action == "resume":
            r = await client.post(f"{QBIT_URL}/api/v2/torrents/start", data={"hashes": req.hash})
            if r.status_code == 404:
                r = await client.post(f"{QBIT_URL}/api/v2/torrents/resume", data={"hashes": req.hash})
        elif action == "delete":
            r = await client.post(
                f"{QBIT_URL}/api/v2/torrents/delete",
                data={"hashes": req.hash, "deleteFiles": "true" if req.delete_files else "false"},
            )
        else:
            raise HTTPException(status_code=400, detail="Ação inválida")
        if r.status_code != 200:
            raise HTTPException(status_code=502, detail="Erro ao executar ação no qBittorrent")
    return {"ok": True}

@app.get("/api/library")
async def library():
    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.get(
            f"{JELLYFIN_URL}/Items",
            params={
                "Recursive": "true",
                "IncludeItemTypes": "Movie,Series",
                "SortBy": "DateCreated",
                "SortOrder": "Descending",
                "Limit": "36",
            },
            headers=jf_headers(),
        )
        if r.status_code != 200:
            return []
        items = r.json().get("Items", [])
    return [
        {
            "id": i.get("Id"),
            "name": i.get("Name"),
            "year": i.get("ProductionYear", ""),
            "type": i.get("Type"),
        }
        for i in items
    ]

@app.get("/api/poster/{item_id}")
async def poster(item_id: str):
    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.get(
            f"{JELLYFIN_URL}/Items/{item_id}/Images/Primary?maxWidth=300",
            headers=jf_headers(),
        )
        if r.status_code != 200:
            return Response(status_code=404)
        return Response(content=r.content, media_type=r.headers.get("content-type", "image/jpeg"))
