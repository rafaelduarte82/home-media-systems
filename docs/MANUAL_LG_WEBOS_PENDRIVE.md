# Manual Consolidado — LG 50UM7500PSB (webOS 4.5 + Pendrive `ext4`)

Guia técnico de referência, provisionamento e manutenção da **LG 50UM7500PSB**, preparado para trabalhar em conjunto com o servidor **Cinema TV** no **VAIO FE15 (Ubuntu 24.04)** (`CINEMA_TV_GUIA_COMPLETO.md` e `bootstrap_cinema_vaio.sh`).

---

## 1. Especificações e Limites Reais da TV

| Parâmetro | Especificação / Referência | Implicação Prática |
| :--- | :--- | :--- |
| **Modelo** | LG **50UM7500PSB** (safra 2019) | webOS 4.5 (firmware série `4.10.x`), CPU Quad-Core ARM Cortex-A53 (`ARMv7 softfp`). |
| **Memória / Armazenamento** | ~1,5 GB RAM / Flash interna restrita (`/media/developer`) | Evitar apps pesados ou múltiplos daemons em background (Kodi e `torrest` foram removidos). |
| **Decodificação de Vídeo** | Hardware: **H.264**, **HEVC (H.265)** | **Não possui suporte em hardware para AV1.** Priorizar sempre 1080p H.264/HEVC SDR. |
| **Rede Local (Referência)** | IP `192.168.1.200` / SSH `dropbear` porta `22` | O `dropbear` da TV não expõe SFTP padrão — **não usar `sshfs`**; usar `scp` ou `tar` via SSH. |
| **Armazenamento Externo** | Pendrive 32 GB formatado em **`ext4`** (rótulo `webos_cache`) | Suporta arquivos $> 4\text{ GB}$ e permissões POSIX; montado em `/tmp/usb/sda/sda1`. |

---

## 2. Preparação do Pendrive de 32 GB no Ubuntu (`ext4`)

O pendrive precisa usar `ext4` com o rótulo exato **`webos_cache`**, pois o script de inicialização da TV localiza a partição pelo `LABEL` via `blkid` (evitando erros caso o kernel alterne entre `sda1` e `sdb1`).

### 2.1 Identificar o Dispositivo Correto

Plugue o pendrive no Ubuntu e liste os discos antes de qualquer comando destrutivo (**nunca** selecione `/dev/nvme0n1`):

```bash
lsblk -f
```

### 2.2 Limpar, Particionar e Formatar em `ext4`

Substitua `/dev/sdX` pelo dispositivo exato identificado acima (por exemplo, `/dev/sdb`):

```bash
PENDRIVE="/dev/sdX"   # <-- AJUSTE AQUI ANTES DE RODAR

# 1. Desmonta quaisquer partições montadas automaticamente pelo Ubuntu
sudo umount ${PENDRIVE}* 2>/dev/null || true

# 2. Remove assinaturas antigas (FAT32/NTFS/exFAT)
sudo wipefs -a "$PENDRIVE"

# 3. Cria tabela MBR nova + 1 partição primária ocupando 100% do disco
printf "o\nn\np\n1\n\n\nw\n" | sudo fdisk "$PENDRIVE"
sudo partprobe "$PENDRIVE"
sleep 2

# 4. Formata em ext4 com o rótulo obrigatório 'webos_cache'
sudo mkfs.ext4 -F -L webos_cache "${PENDRIVE}1"

# 5. Confirma o rótulo e o sistema de arquivos
lsblk -f "$PENDRIVE"
```

### 2.3 Aviso Importante ao Plugar na LG 50UM7500PSB

* Ao conectar o pendrive na porta USB da TV, o webOS exibirá um popup informando que o dispositivo USB não é suportado e sugerindo **Formatar**.
* **Recuse / feche o aviso.** A camada gráfica da LG só reconhece `FAT32`/`NTFS`, mas o kernel Linux da TV enxerga e monta a partição `ext4` normalmente por baixo dos panos.

---

## 3. Ambiente Homebrew Channel e Acesso SSH na TV

Caso a TV passe por uma restauração de fábrica:

1. **Instalar o Homebrew Channel (`org.webosbrew.hbchannel`):**
   * Consulte a documentação oficial da comunidade em **`https://www.webosbrew.org`** para aplicar o método compatível com a revisão de firmware do seu webOS 4.5 (via navegador da TV ou **webOS Dev Manager** no Ubuntu).
2. **Ativar acesso SSH persistente na TV:**
   * Abra o **Homebrew Channel** na TV -> **Configurações (ícone de engrenagem)**.
   * Habilite **SSH Server** e **Failsafe / Root**.
   * Isso mantém o servidor SSH (`dropbear`) ativo na porta `22` (usuário `root`).
3. **Instalar o `sshpass` no Ubuntu e testar o acesso:**

```bash
# Instala o sshpass no Ubuntu caso ainda não esteja presente
sudo apt-get update -qq && sudo apt-get install -y -qq sshpass

# Teste rápido de conexão e verificação do pendrive plugado na TV
TV_IP="192.168.1.200"
TV_PASS="sua_senha_ssh"

sshpass -p "$TV_PASS" ssh -o StrictHostKeyChecking=no "root@${TV_IP}" '
  echo "=== SISTEMA ==="
  uname -a
  echo "=== PENDRIVE (blkid) ==="
  blkid | grep -i webos_cache || echo "Pendrive webos_cache nao encontrado!"
  echo "=== FLASH INTERNA ==="
  df -h /media/developer
'
```

*(Recomendado — altere imediatamente a senha padrão de fábrica do `root` no `webosbrew`)*:

```bash
sshpass -p "$TV_PASS" ssh -o StrictHostKeyChecking=no root@192.168.1.200 "passwd"
```

---

## 4. Script Único de Configuração da TV (`setup_lg_tv.sh`)

Salve este script no Ubuntu junto com o `bootstrap_cinema_vaio.sh`. Ele automatiza toda a configuração do lado da TV:
* Localiza o pendrive pelo rótulo `webos_cache` e garante a montagem em `/tmp/usb/sda/sda1`;
* Cria a árvore de diretórios do **Stremio** e do **RetroArch** no pendrive;
* Instala o script de inicialização persistente **`/var/lib/webosbrew/init.d/99-usb-cache`** com `mount --bind` transparente sobre a pasta de cache interna do Stremio;
* Ajusta o limite de cache no `server-settings.json` do Stremio para **10 GB** ($10\,737\,418\,240$ bytes).

### 4.1 Criar e Tornar Executável no Ubuntu

```bash
mkdir -p ~/Documentos/Projetos/CinemaTV

cat << 'EOF_SCRIPT' > ~/Documentos/Projetos/CinemaTV/setup_lg_tv.sh
#!/usr/bin/env bash
set -euo pipefail

TV_IP="${1:-192.168.1.200}"
TV_PASS="${2:-sua_senha_ssh}"

if ! command -v sshpass >/dev/null 2>&1; then
  echo "Instalando sshpass..."
  sudo apt-get update -qq && sudo apt-get install -y -qq sshpass
fi

echo ">>> Conectando na LG 50UM7500PSB em ${TV_IP}..."

sshpass -p "$TV_PASS" ssh -o StrictHostKeyChecking=no "root@${TV_IP}" '
set -e

echo ">>> [1/5] Localizando particao ext4 (LABEL=webos_cache)..."
DEV_PART=$(blkid | grep "webos_cache" | cut -d: -f1 | head -n 1 || true)
if [ -z "$DEV_PART" ]; then
    echo "ERRO: Pendrive com rotulo webos_cache nao detectado na TV."
    echo "Verifique se o pendrive ext4 esta plugado e recuse o popup de formatacao da LG."
    exit 1
fi
echo "Particao encontrada: $DEV_PART"

mkdir -p /tmp/usb/sda/sda1
if ! grep -q "/tmp/usb/sda/sda1" /proc/mounts; then
    mount -t ext4 "$DEV_PART" /tmp/usb/sda/sda1
fi

echo ">>> [2/5] Criando estrutura de pastas no pendrive..."
mkdir -p /tmp/usb/sda/sda1/webos_cache/stremio_cache \
         /tmp/usb/sda/sda1/retroarch/roms/megadrive \
         /tmp/usb/sda/sda1/retroarch/roms/snes \
         /tmp/usb/sda/sda1/retroarch/roms/mame \
         /tmp/usb/sda/sda1/retroarch/bios \
         /tmp/usb/sda/sda1/retroarch/saves \
         /tmp/usb/sda/sda1/retroarch/states
chmod -R 777 /tmp/usb/sda/sda1/webos_cache /tmp/usb/sda/sda1/retroarch

echo ">>> [3/5] Gravando script de boot persistente (/var/lib/webosbrew/init.d/99-usb-cache)..."
mkdir -p /var/lib/webosbrew/init.d
cat << "EOF_INIT" > /var/lib/webosbrew/init.d/99-usb-cache
#!/bin/sh
# Aguarda o kernel detectar o pendrive (ate 30s) e garante montagem em /tmp/usb/sda/sda1
for i in $(seq 1 30); do
    if grep -q "/tmp/usb/sda/sda1" /proc/mounts; then
        break
    fi
    DEV_PART=$(blkid | grep "webos_cache" | cut -d: -f1 | head -n 1)
    if [ -n "$DEV_PART" ]; then
        mkdir -p /tmp/usb/sda/sda1
        mount -t ext4 "$DEV_PART" /tmp/usb/sda/sda1 2>/dev/null && break
    fi
    sleep 1
done

USB_ROOT="/tmp/usb/sda/sda1"
STREMIO_CACHE="/media/developer/apps/usr/palm/data/tv.stremioorigin.app/cache"

if grep -q "$USB_ROOT" /proc/mounts; then
    mkdir -p "$USB_ROOT/webos_cache/stremio_cache" "$STREMIO_CACHE"
    chmod -R 777 "$USB_ROOT/webos_cache/stremio_cache"
    if ! grep -q "$STREMIO_CACHE" /proc/mounts; then
        mount --bind "$USB_ROOT/webos_cache/stremio_cache" "$STREMIO_CACHE"
    fi
fi
EOF_INIT
chmod +x /var/lib/webosbrew/init.d/99-usb-cache

echo ">>> [4/5] Aplicando montagem e ajustando cache do Stremio para 10 GB..."
killall -9 stremioorigin 2>/dev/null || true
sleep 1
/var/lib/webosbrew/init.d/99-usb-cache

STREMIO_DATA="/media/developer/apps/usr/palm/data/tv.stremioorigin.app"
for dir in "$STREMIO_DATA" "/tmp/usb/sda/sda1/webos_cache/stremio_cache"; do
    if [ -f "$dir/server-settings.json" ]; then
        sed -i "s/\"cacheSize\":[0-9.]*/\"cacheSize\":10737418240/g" "$dir/server-settings.json"
        echo "server-settings.json atualizado em: $dir"
    fi
done
sync

echo ">>> [5/5] Validacao final..."
echo "--- Espaco disponivel ---"
df -h /media/developer /tmp/usb/sda/sda1 "$STREMIO_DATA/cache"
echo "--- Pontos de montagem ativos ---"
grep -E "sda1|stremioorigin" /proc/mounts || true
echo "=== CONFIGURACAO DA LG 50UM7500PSB CONCLUIDA ==="
'
EOF_SCRIPT

chmod +x ~/Documentos/Projetos/CinemaTV/setup_lg_tv.sh
```

### 4.2 Executar a Configuração

```bash
# Usando IP e senha definidos (altere a senha padrão de fábrica do webosbrew imediatamente com `passwd`)
~/Documentos/Projetos/CinemaTV/setup_lg_tv.sh

# Ou informando IP e senha customizados
~/Documentos/Projetos/CinemaTV/setup_lg_tv.sh 192.168.1.200 "sua_senha"
```

---

## 5. Aplicativos na LG 50UM7500PSB (Catálogo do Homebrew Channel)

Abra o **Homebrew Channel** na TV e instale apenas o que efetivamente entra na arquitetura enxuta:

### 5.1 Jellyfin (Principal — Filmes e Séries via VAIO FE15)
* **Instalação:** Catálogo do Homebrew Channel -> **Jellyfin**.
* **Servidor:** `http://<IP-DO-UBUNTU>:8096` (ex.: `http://192.168.1.100:8096`).
* **Vantagem:** Reprodução em **Direct Play** para 1080p H.264/HEVC SDR sem sobrecarregar a TV nem o VRM do VAIO; suporta perfis separados e legendas PT-BR automáticas.

### 5.2 Moonlight (Espelhamento de Tela — Opção 2 via Sunshine)
* **Instalação:** Catálogo do Homebrew Channel -> **Moonlight**.
* **Ajuste VRM-Safe no Moonlight da TV (Engrenagem):**
  * Resolução: **1080p**
  * FPS: **30 FPS**
  * Bitrate: **10 a 15 Mbps**
* **Na TV:** Mude o Modo de Imagem para **Jogo (Game Mode)** para reduzir o *input lag*.
* **Pareamento:** Ligue o Sunshine no ícone do relógio do Ubuntu -> abra `https://localhost:47990` -> digite o PIN de 4 dígitos exibido na TV.

### 5.3 Stremio (Secundário — Streaming P2P Direto na TV)
* **Sobre o botão "Armazenar torrents em cache USB":** Ele permanecerá desabilitado na interface do Stremio porque a API da LG ignora `ext4`. **Não tente ativá-lo.** O `mount --bind` configurado no `99-usb-cache` redireciona a pasta de cache padrão do aplicativo diretamente para os ~27 GB livres do pendrive no nível do kernel Linux.
* **Limitação conhecida:** O Stremio no webOS trabalha sob janela de *read-ahead* (streaming sob demanda) e não baixa o filme inteiro em *idle*. Para filmes com poucos *seeds*, 1080p pesados ou reprodução garantida sem travar, use a stack **Prowlarr + qBittorrent + Jellyfin** no VAIO.

### 5.4 RetroArch (Opcional — Emulação Nativa no Pendrive)
* **Instalação:** Catálogo do Homebrew Channel -> **RetroArch** (substitui a aba Games do Kodi, que não tem cores `softfp` compilados para webOS).
* **Controle:** Plugue um gamepad **USB com fio** ou com **dongle 2.4 GHz** na segunda porta USB da TV e ative o **Modo Jogo (Game Mode)** na LG.
* **Diretórios no RetroArch (`Settings -> Directory`):**
  * **File Browser:** `/tmp/usb/sda/sda1/retroarch/roms`
  * **System/BIOS:** `/tmp/usb/sda/sda1/retroarch/bios`
  * **Savefiles:** `/tmp/usb/sda/sda1/retroarch/saves`
  * **Savestates:** `/tmp/usb/sda/sda1/retroarch/states`
* **Cores recomendados para o Cortex-A53 da LG (60 FPS):**
  * **Mega Drive:** `Genesis Plus GX` ou `PicoDrive`
  * **Super Nintendo (SNES):** `Snes9x` (ou `Snes9x 2010` para jogos com chips especiais)
  * **Arcade / MAME:** `MAME 2003-Plus` (romset `0.78`) ou `FinalBurn Neo (FBNeo)`

---

## 6. Receitas de Manutenção, Transferência e Troubleshooting

### 6.1 Verificar Saúde da Montagem e Crescimento do Cache do Stremio

```bash
sshpass -p "$TV_PASS" ssh -o StrictHostKeyChecking=no root@192.168.1.200 '
  echo "=== MONTAGEM ==="
  df -h /media/developer /tmp/usb/sda/sda1 /media/developer/apps/usr/palm/data/tv.stremioorigin.app/cache
  echo "=== TAMANHO DO CACHE DO STREMIO ==="
  du -sh /tmp/usb/sda/sda1/webos_cache/stremio_cache
  ls -lh /tmp/usb/sda/sda1/webos_cache/stremio_cache
'
```

### 6.2 Limpar Cache Antigo do Stremio (Liberar Espaço no Pendrive)

```bash
sshpass -p "$TV_PASS" ssh -o StrictHostKeyChecking=no root@192.168.1.200 '
  killall -9 stremioorigin 2>/dev/null || true
  rm -rf /tmp/usb/sda/sda1/webos_cache/stremio_cache/*
  sync
  df -h /tmp/usb/sda/sda1
'
```

### 6.3 Enviar ROMs ou BIOS do Ubuntu para o Pendrive da TV (Sem `sshfs`)

Envio de arquivo único com `scp`:

```bash
sshpass -p "$TV_PASS" scp -o StrictHostKeyChecking=no \
  ~/Downloads/Sonic.md \
  root@192.168.1.200:/tmp/usb/sda/sda1/retroarch/roms/megadrive/
```

Envio em lote de uma pasta inteira usando `tar` via pipe SSH (muito mais rápido que vários `scp` e contorna a ausência de SFTP no `dropbear`):

```bash
tar -C ~/Downloads/minhas_roms_snes -cf - . | \
  sshpass -p "$TV_PASS" ssh -o StrictHostKeyChecking=no root@192.168.1.200 \
  "tar -C /tmp/usb/sda/sda1/retroarch/roms/snes -xf - && sync"
```

### 6.4 Fazer Backup / Clonar o Pendrive da TV para o Ubuntu (via `tar` sobre SSH)

Use este comando se um dia quiser trocar o pendrive sem perder configurações ou saves do RetroArch:

```bash
mkdir -p ~/backup_pendrive_tv

sshpass -p "$TV_PASS" ssh -o StrictHostKeyChecking=no root@192.168.1.200 \
  "tar -C /tmp/usb/sda/sda1 --exclude='lost+found' -cf - ." | \
  tar -C ~/backup_pendrive_tv -xf -
```

Para restaurar no novo pendrive já formatado e plugado na TV:

```bash
tar -C ~/backup_pendrive_tv -cf - . | \
  sshpass -p "$TV_PASS" ssh -o StrictHostKeyChecking=no root@192.168.1.200 \
  "tar -C /tmp/usb/sda/sda1 -xf - && chmod -R 777 /tmp/usb/sda/sda1/webos_cache /tmp/usb/sda/sda1/retroarch && sync"
```

### 6.5 Remoção Segura de Aplicativos e Jails do webOS (Regra Crítica!)

> **ATENÇÃO:** O `jailer` do webOS monta pseudo-filesystems do kernel (`/proc`, `/sys`, `/dev`) dentro de `/var/palm/jail/<app_id>`. **NUNCA** rode `rm -rf /var/palm/jail/<app_id>` diretamente antes de desmontar os pontos internos — isso dispara erros em cascata (`Operation not permitted`) sobre `/proc`.

Use sempre este modelo seguro (substituindo `APP_ID`, ex.: `org.xbmc.kodi`):

```bash
APP_ID="org.xbmc.kodi"

sshpass -p "$TV_PASS" ssh -o StrictHostKeyChecking=no root@192.168.1.200 "
  # 1. Remove o app via serviço oficial do webOS
  luna-send -n 1 luna://com.webos.appInstallService/dev/remove '{\"id\":\"${APP_ID}\"}' 2>/dev/null || true

  # 2. Desmonta TODOS os mounts internos da jail em ordem reversa (/proc, /dev, /sys, binds)
  for mp in \$(awk '/${APP_ID}/ {print \$2}' /proc/mounts | sort -r); do
      echo \"Desmontando: \$mp\"
      umount -l \"\$mp\" 2>/dev/null || true
  done

  # 3. Agora sim remove as pastas vazias com segurança
  rm -rf /media/developer/apps/usr/palm/applications/${APP_ID} \
         /media/developer/apps/usr/palm/data/${APP_ID} \
         /var/palm/jail/${APP_ID}
  sync
  df -h /media/developer
"
```

### 6.6 Conferir Processos em Background na TV (Garantir Zero Peso Morto)

```bash
sshpass -p "$TV_PASS" ssh -o StrictHostKeyChecking=no root@192.168.1.200 '
  echo "=== MEMORIA RAM DA TV ==="
  free -m
  echo "=== SCRIPTS EM init.d DO WEBOSBREW ==="
  ls -la /var/lib/webosbrew/init.d/
  echo "=== PROCESSOS EXTRAS ==="
  ps | grep -iE "stremio|jellyfin|retroarch|kodi|torrest|dropbear" | grep -v grep
'
```

---

## 7. Checklist de Recuperação Total (TV + Notebook)

Se um dia você restaurar a TV **e** formatar o HD do VAIO FE15, basta guardar esta pasta de backup na nuvem/pendrive:

```text
CinemaTV_Backup/
├── vrm-shield.service              # Contenção 11W / 17,5A (ryzenadj) do VAIO FE15
├── bootstrap_cinema_vaio.sh        # Provisionamento completo do servidor no Ubuntu
├── CINEMA_TV_GUIA_COMPLETO.md      # Guia pós-instalação (Jellyfin, Prowlarr, qBittorrent, Espelhamento)
├── setup_lg_tv.sh                  # Provisionamento da LG 50UM7500PSB via SSH
├── LG_WEBOS_MANUAL_CONSOLIDADO.md  # Este manual
└── cinema_configs_backup.tar.gz    # (Opcional) Backup de /srv/cinema/config
```

**Ordem recomendada de restauração:**
1. **No VAIO:** Restaurar `vrm-shield.service` -> rodar `./bootstrap_cinema_vaio.sh` -> seguir `CINEMA_TV_GUIA_COMPLETO.md`.
2. **No Pendrive (32 GB):** Formatar em `ext4` com rótulo `webos_cache` (Seção 2) -> plugar na LG e recusar o popup de formatação.
3. **Na LG 50UM7500PSB:** Restaurar Homebrew Channel + habilitar SSH (Seção 3) -> rodar `./setup_lg_tv.sh` no Ubuntu (Seção 4) -> instalar **Jellyfin** e **Moonlight** (e opcionalmente **Stremio** / **RetroArch**) pelo Homebrew Channel (Seção 5).
