#!/usr/bin/env bash
set -euo pipefail

[ -f .env ] || { echo "Copie .env.example para .env e ajuste seus valores antes de rodar."; exit 1; }
set -a; source .env; set +a

echo "=== [1/5] Pacotes base, FFmpeg (VA-API) e Flatpak ==="
sudo apt update
sudo apt install -y curl git ufw ffmpeg vainfo mesa-va-drivers flatpak
flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo

echo "=== [2/5] Apps de Desktop/TV (Network Displays, RetroArch, Sunshine) ==="
flatpak install -y flathub org.gnome.NetworkDisplays org.libretro.RetroArch dev.lizardbyte.app.Sunshine
echo 'KERNEL=="uinput", SUBSYSTEM=="misc", OPTIONS+="static_node=uinput", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/60-sunshine.rules >/dev/null
sudo udevadm control --reload-rules && sudo udevadm trigger

echo "=== [3/5] Firewall (UFW) ==="
sudo ufw allow ${PORT_CENTRAL:-42000},${PORT_JELLYFIN:-42001},${PORT_PROWLARR:-42002},${PORT_QBIT:-42003},${PORT_STREMIO:-42010},${PORT_SUNSHINE:-42013}/tcp
sudo ufw allow 47984,47989,47990,48010/tcp
sudo ufw allow 47998,47999,48000,48002,48010/udp
sudo ufw allow in on p2p-+ && sudo ufw allow out on p2p-+ && sudo ufw allow 7236/tcp

echo "=== [4/5] Implantando infraestrutura em ${BASE_DIR:-/srv/cinema} ==="
BASE="${BASE_DIR:-/srv/cinema}"
sudo mkdir -p "$BASE"/{scripts,config/{jellyfin,prowlarr,qbit},downloads/{filmes,series,livros,games,incompletos}}
sudo chown -R "${PUID:-1000}:${PGID:-1000}" "$BASE"

cp -a srv-cinema/* "$BASE/"
cp .env "$BASE/.env"
chmod +x scripts/etl-media.sh scripts/etl-queue.sh
ln -sf "$(pwd)/scripts/etl-media.sh" "$BASE/scripts/etl-media.sh"
ln -sf "$(pwd)/scripts/etl-queue.sh" "$BASE/scripts/etl-queue.sh"

echo "=== [5/5] Subindo stack Docker e agendando ETL ==="
docker compose -f "$BASE/docker-compose.yml" up -d --build
(crontab -l 2>/dev/null | grep -v "etl-queue.sh"; echo "*/15 * * * * $BASE/scripts/etl-queue.sh") | crontab -

echo "Setup concluído! Central: http://${HOST_NAME:-cinema.em.casa}:${PORT_CENTRAL:-42000}"
