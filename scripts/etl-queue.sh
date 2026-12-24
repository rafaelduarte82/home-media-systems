#!/usr/bin/env bash
set -euo pipefail

BASE_DIR="${BASE_DIR:-/srv/cinema}"
if [ -f "$BASE_DIR/.env" ]; then
  set -a
  source "$BASE_DIR/.env"
  set +a
fi
MEDIA_DIR="${MEDIA_DIR:-$BASE_DIR/downloads}"

LOCK="/tmp/cinema-etl.lock"
exec 200>"$LOCK"
flock -n 200 || exit 0  # Sai se já houver uma conversão rodando

# Procura vídeos em filmes/ e series/ que não sejam _LG4K
find "$MEDIA_DIR/filmes" "$MEDIA_DIR/series" \
  -type f \( -iname "*.mkv" -o -iname "*.mp4" \) \
  ! -iname "*_LG4K.mp4" \
   | while read -r FILE; do
    OUT="${FILE%.*}_LG4K.mp4"
    [ -f "$OUT" ] && continue
    echo "=== $(date '+%F %T') | Iniciando: $FILE ===" >> /tmp/etl-queue.log
    "$BASE_DIR/scripts/etl-media.sh" "$FILE" >> /tmp/etl-queue.log 2>&1 || true
done
