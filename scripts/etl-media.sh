#!/usr/bin/env bash
set -euo pipefail

# Uso: ./etl-media.sh "/caminho/para/arquivo.mkv"
INPUT="$1"
[ -f "$INPUT" ] || { echo "Arquivo não encontrado: $INPUT"; exit 1; }

BASE_DIR="${BASE_DIR:-/srv/cinema}"
if [ -f "$BASE_DIR/.env" ]; then
  set -a
  source "$BASE_DIR/.env"
  set +a
fi
MEDIA_DIR="${MEDIA_DIR:-$BASE_DIR/downloads}"
DIR="$(dirname "$INPUT")"
BASE="$(basename "${INPUT%.*}")"
OUTPUT="${DIR}/${BASE}_LG4K.mp4"

# Inspeção do stream de vídeo via ffprobe
CODEC=$(ffprobe -v error -select_streams v:0 -show_entries stream=codec_name -of csv=p=0 "$INPUT")
PIX_FMT=$(ffprobe -v error -select_streams v:0 -show_entries stream=pix_fmt -of csv=p=0 "$INPUT")
HEIGHT=$(ffprobe -v error -select_streams v:0 -show_entries stream=height -of csv=p=0 "$INPUT")
BITRATE=$(ffprobe -v error -show_entries format=bit_rate -of csv=p=0 "$INPUT")

if [ "${HEIGHT:-1080}" -ge 1800 ]; then
  MAXRATE="$TV_MAX_BITRATE_4K"
  LIMIT_BPS=$(( ${TV_MAX_BITRATE_4K%M} * 1000000 ))
else
  MAXRATE="$TV_MAX_BITRATE_1080P"
  LIMIT_BPS=$(( ${TV_MAX_BITRATE_1080P%M} * 1000000 ))
fi

echo ">>> [ETL] Fonte: ${CODEC} | ${HEIGHT}p | ${PIX_FMT} | ~$(( ${BITRATE:-0} / 1000000 )) Mbps"

# 1. Extração inteligente de legendas (PT-BR, EN-US e Idioma Original)
echo ">>> [ETL] Analisando legendas (PT-BR, EN-US e Original)..."
python3 - "$INPUT" "${DIR}/${BASE}_LG4K" <<'PYEOF'
import json, subprocess, sys, os

inp, prefix = sys.argv[1], sys.argv[2]
probe = subprocess.check_output([
    "ffprobe", "-v", "error", "-show_streams", "-of", "json", inp
])
streams = json.loads(probe).get("streams", [])

# Idioma do áudio principal (0:a:0)
orig_lang = ""
for s in streams:
    if s.get("codec_type") == "audio":
        orig_lang = s.get("tags", {}).get("language", "").lower()
        break

# Apenas legendas em texto (ignora PGS/VobSub em imagem)
text_codecs = {"subrip", "srt", "ass", "ssa", "webvtt", "mov_text", "text"}
subs = [s for s in streams if s.get("codec_type") == "subtitle" and s.get("codec_name") in text_codecs]

def pick(langs, prefer_words=()):
    matches = []
    for s in subs:
        tags = s.get("tags", {})
        lang = tags.get("language", "").lower()
        title = tags.get("title", "").lower()
        if any(l in lang or l in title for l in langs):
            score = 2 if any(w in title or w in lang for w in prefer_words) else 1
            if "forced" in title:
                score -= 1
            matches.append((score, s["index"]))
    matches.sort(reverse=True)
    return matches[0][1] if matches else None

targets = {
    "pt-BR": pick(["por", "pob", "pt", "braz", "portug"], prefer_words=("br", "braz", "pob")),
    "en":    pick(["eng", "en", "english"], prefer_words=("us", "american")),
}

if orig_lang and not any(x in orig_lang for x in ("por", "pob", "pt", "eng", "en", "und")):
    targets[orig_lang] = pick([orig_lang])

for label, idx in targets.items():
    if idx is None:
        continue
    out_srt = f"{prefix}.{label}.srt"
    print(f"    -> Extraindo stream #{idx} para {os.path.basename(out_srt)}")
    subprocess.run(
        ["ffmpeg", "-y", "-nostdin", "-v", "error", "-i", inp, "-map", f"0:{idx}", "-c:s", "srt", out_srt],
        check=False
    )
    if os.path.exists(out_srt) and os.path.getsize(out_srt) == 0:
        os.remove(out_srt)
PYEOF

# 2. Decide entre Remux rápido (-c:v copy) ou Transcode VA-API (8-bit ou 10-bit)
if [ "$CODEC" = "hevc" ] && [ "${BITRATE:-99999999}" -le "$LIMIT_BPS" ]; then
  echo ">>> [ETL] Já é HEVC dentro do limite (${MAXRATE}). Fazendo remux rápido para MP4 + faststart..."
  nice -n 19 ionice -c 3 ffmpeg -y -nostdin \
    -i "$INPUT" \
    -map 0:v:0 -map 0:a:0 \
    -c:v copy -tag:v hvc1 \
    -c:a ac3 -b:a "$TV_AUDIO_BITRATE" -ac 6 \
    -movflags +faststart \
    "$OUTPUT"
else
  if [[ "$PIX_FMT" == *"10"* ]]; then
    VF="format=p010,hwupload"
    PROFILE="main10"
  else
    VF="format=nv12,hwupload"
    PROFILE="main"
  fi

  echo ">>> [ETL] Transcodificando via GPU (HEVC VA-API ${PROFILE}, teto ${MAXRATE})..."
  nice -n 19 ionice -c 3 ffmpeg -y -nostdin \
    -vaapi_device "$VAAPI_DEVICE" \
    -i "$INPUT" \
    -vf "$VF" \
    -map 0:v:0 -map 0:a:0 \
    -c:v hevc_vaapi -profile:v "$PROFILE" -tag:v hvc1 \
    -b:v "$MAXRATE" -maxrate "$MAXRATE" -bufsize "$MAXRATE" \
    -c:a ac3 -b:a "$TV_AUDIO_BITRATE" -ac 6 \
    -movflags +faststart \
    "$OUTPUT"
fi

if [ -s "$OUTPUT" ] && [ "${ETL_DELETE_SOURCE:-false}" = "true" ]; then
  echo ">>> [ETL] Removendo arquivo original: $INPUT"
  rm -f "$INPUT"
fi

echo ">>> [ETL] Concluído: $OUTPUT"
