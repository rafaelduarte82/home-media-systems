import json, os, re, subprocess, urllib.request
from pathlib import Path
from flask import Flask, jsonify, request, send_file

app = Flask(__name__)
DOWNLOADS = Path("/data/downloads")
LOG_FILE = Path("/tmp/etl-media.log")
VIDEO_EXTS = {".mkv", ".mp4", ".avi", ".mov", ".m4v"}
PROBE_CACHE = {}

MAX_4K = os.getenv("TV_MAX_BITRATE_4K", "14M")
MAX_1080 = os.getenv("TV_MAX_BITRATE_1080P", "6M")
AUDIO_BR = os.getenv("TV_AUDIO_BITRATE", "448k")
JF_KEY = os.getenv("JELLYFIN_API_KEY", "")

def refresh_jellyfin():
    if not JF_KEY:
        return
    try:
        req = urllib.request.Request(
            "http://cinema-jellyfin:8096/Library/Refresh",
            method="POST",
            headers={"Authorization": f'MediaBrowser Token="{JF_KEY}"'}
        )
        urllib.request.urlopen(req, timeout=3)
    except Exception:
        pass

def get_active_job():
    if not LOG_FILE.exists():
        return None
    try:
        raw = LOG_FILE.read_bytes()[-65536:].decode("utf-8", errors="ignore")
        lines = [l.strip() for l in raw.replace("\r", "\n").splitlines() if l.strip()]
        if not lines or any("Concluído:" in l for l in lines[-5:]):
            return None
        prog = next((l for l in reversed(lines) if "time=" in l and "speed=" in l), "")
        src = next((l for l in reversed(lines) if "[ETL] Fonte:" in l), "")
        t_m = re.search(r"time=([\d:.]+)", prog)
        s_m = re.search(r"speed=\s*([\d.]+x)", prog)
        if not t_m:
            return None
        return {"time": t_m.group(1), "speed": s_m.group(1) if s_m else "?", "info": src.replace(">>> [ETL] Fonte:", "").strip()}
    except Exception:
        return None

def scan_media():
    queue, done = [], []
    active = get_active_job()
    for sub in ("filmes", "series"):
        base = DOWNLOADS / sub
        if not base.exists():
            continue
        files = [p for p in base.rglob("*") if p.is_file() and p.suffix.lower() in VIDEO_EXTS]
        lg_map = {p.stem[:-5]: p for p in files if p.stem.endswith("_LG4K")}
        seen_lg = set()

        for p in files:
            if p.stem.endswith("_LG4K"):
                continue
            rel = str(p.relative_to(DOWNLOADS))
            size_gb = round(p.stat().st_size / (1024**3), 2)
            if p.stem in lg_map:
                lg = lg_map[p.stem]
                seen_lg.add(p.stem)
                done.append({
                    "name": p.name, "rel": rel, "folder": sub, "size_gb": size_gb,
                    "lg_name": lg.name, "lg_rel": str(lg.relative_to(DOWNLOADS)),
                    "lg_size_gb": round(lg.stat().st_size / (1024**3), 2),
                    "has_original": True
                })
            else:
                queue.append({"name": p.name, "rel": rel, "folder": sub, "size_gb": size_gb})

        for stem, lg in lg_map.items():
            if stem not in seen_lg:
                lg_rel = str(lg.relative_to(DOWNLOADS))
                done.append({
                    "name": lg.name, "rel": lg_rel, "folder": sub,
                    "size_gb": 0, "lg_name": lg.name, "lg_rel": lg_rel,
                    "lg_size_gb": round(lg.stat().st_size / (1024**3), 2),
                    "has_original": False
                })
    return {"active": active, "queue": queue, "done": done}

@app.route("/")
def index():
    return send_file("index.html")

@app.route("/api/status")
def api_status():
    return jsonify(scan_media())

@app.route("/api/inspect")
def api_inspect():
    rel = request.args.get("rel", "")
    target = (DOWNLOADS / rel).resolve()
    if not str(target).startswith(str(DOWNLOADS.resolve())) or not target.exists():
        return jsonify({"error": "Arquivo inválido"}), 404
    mtime = target.stat().st_mtime
    if rel in PROBE_CACHE and PROBE_CACHE[rel]["mtime"] == mtime:
        return jsonify(PROBE_CACHE[rel]["data"])

    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(target)])
    info = json.loads(out)
    streams = info.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), {})
    audios = [s.get("tags", {}).get("language", "und") for s in streams if s.get("codec_type") == "audio"]
    subs = [f"{s.get('tags',{}).get('language','und')} ({s.get('codec_name')})" for s in streams if s.get("codec_type") == "subtitle"]

    height = int(v.get("height", 1080) or 1080)
    pix = v.get("pix_fmt", "yuv420p")
    br_mbps = round(int(info.get("format", {}).get("bit_rate", 0) or 0) / 1_000_000, 1)
    is_10bit = "10" in pix
    target_br = MAX_4K if height >= 1800 else MAX_1080

    data = {
        "orig": {
            "codec": v.get("codec_name", "?").upper(),
            "res": f"{v.get('width','?')}x{height}",
            "depth": "10-bit" if is_10bit else "8-bit",
            "bitrate": f"{br_mbps} Mbps",
            "audios": list(dict.fromkeys(audios)) or ["indefinido"],
            "subs": subs[:8] or ["nenhuma"]
        },
        "dest": {
            "codec": f"HEVC (hvc1 / {'main10' if is_10bit else 'main'})",
            "container": "MP4 (+faststart)",
            "bitrate": f"Teto {target_br}",
            "audio": f"AC3 5.1 ({AUDIO_BR})",
            "subs": "SRT externo: PT-BR, EN-US + Original (se aplicável)"
        }
    }
    PROBE_CACHE[rel] = {"mtime": mtime, "data": data}
    return jsonify(data)

@app.route("/api/delete-original", methods=["POST"])
def api_delete():
    rel = (request.json or {}).get("rel", "")
    target = (DOWNLOADS / rel).resolve()
    if not str(target).startswith(str(DOWNLOADS.resolve())) or not target.exists():
        return jsonify({"error": "Arquivo não encontrado"}), 404
    if target.stem.endswith("_LG4K"):
        return jsonify({"error": "Bloqueado: não apaga arquivo _LG4K"}), 400
    lg_file = target.with_name(f"{target.stem}_LG4K.mp4")
    if not lg_file.exists() or lg_file.stat().st_size == 0:
        return jsonify({"error": "Conversão _LG4K não encontrada ou vazia"}), 400
    target.unlink()
    PROBE_CACHE.pop(rel, None)
    refresh_jellyfin()
    return jsonify({"ok": True, "deleted": target.name})

@app.route("/api/delete-transcoded", methods=["POST"])
def api_delete_transcoded():
    rel = (request.json or {}).get("rel", "")
    target = (DOWNLOADS / rel).resolve()
    if not str(target).startswith(str(DOWNLOADS.resolve())) or not target.exists():
        return jsonify({"error": "Arquivo _LG4K não encontrado"}), 404
    if not target.stem.endswith("_LG4K"):
        return jsonify({"error": "Bloqueado: endpoint exclusivo para arquivos _LG4K"}), 400
    target.unlink()
    PROBE_CACHE.pop(rel, None)
    refresh_jellyfin()
    return jsonify({"ok": True, "deleted": target.name})

@app.route("/api/delete-all-originals", methods=["POST"])
def api_delete_all():
    deleted = []
    for item in scan_media()["done"]:
        if not item["has_original"]:
            continue
        target = (DOWNLOADS / item["rel"]).resolve()
        lg_file = target.with_name(f"{target.stem}_LG4K.mp4")
        if target.exists() and not target.stem.endswith("_LG4K") and lg_file.exists() and lg_file.stat().st_size > 0:
            target.unlink()
            PROBE_CACHE.pop(item["rel"], None)
            deleted.append(target.name)
    if deleted:
        refresh_jellyfin()
    return jsonify({"ok": True, "count": len(deleted), "deleted": deleted})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=42014)
