# Cinema TV & Espelhamento — Documentação Técnica e Guia Pós-Instalação

Documentação consolidada da infraestrutura local de streaming, gerenciamento remoto de downloads e espelhamento de tela entre o **VAIO FE15 (Ubuntu 24.04)** e a **LG 50UM7500PSB (webOS 4.5)**, projetada para operar com **isolamento de rede (Zero-Rastro)** e **contenção térmica/elétrica (VRM-Safe)**.

---

## 1. Arquitetura e Premissas de Hardware

### 1.1 Ambiente de Referência

| Componente | Especificação / Configuração | Implicação Prática na Stack |
| :--- | :--- | :--- |
| **Notebook** | VAIO FE15 (Emdoor `EM_AB528_V3.0`) — AMD Ryzen 7 5700U (8C/16T), 32 GB RAM | Muita RAM disponível; foco em evitar picos simultâneos de corrente nos 16 threads. |
| **GPU Integrada** | AMD Radeon Lucienne (`radeonsi`, `/dev/dri/renderD128`) | Aceleração VA-API para **H.264**, **HEVC (8/10-bit)** e **VP9**. **Sem AV1 em hardware.** |
| **Perfil Elétrico (`vrm-shield.service`)** | Boost `0` (~0,95 V / ~1,8 GHz), PPT `11 W`, EDC `17,5 A`, SoC `9,5 A`, Tctl máx. `62 °C` (~49,5 °C típicos) | Proibido ativar *HDR Tone Mapping* (shaders 3D/SoC), *Trickplay* ou transcodificação AV1 por CPU. |
| **Armazenamento** | `/` (`nvme0n1p6`, ~148 GB livres) e `/home` (`nvme0n1p7`, ~97% cheio) | Tudo (Docker, `/srv/cinema`, Flatpak `--system`) fica **fora do `/home`**. |
| **Placa Wi-Fi** | Intel Wireless 3165 (Dual-Band 2.4/5 GHz) | Usar preferencialmente a rede **5 GHz (`<SEU_WIFI_5G>`)** para streaming e espelhamento. |
| **TV** | LG **50UM7500PSB** (webOS 4.5 + Homebrew Channel, IP ref. `192.168.1.200`) | Decodifica H.264/HEVC nativamente (*Direct Play*); **não suporta AV1** em hardware. |
| **Sistema Operacional** | Ubuntu 24.04.5 LTS (GNOME / Wayland) + Docker Engine nativo (`docker.io`) | Sem VM pesada (Docker nativo no kernel); controle em 2 cliques perto do relógio. |

### 1.2 Mapa de Serviços e Limites (`VRM-Safe`)

Todos os serviços rodam sob demanda (`restart: "no"`) na rede bridge isolada `cinema_net`, com os arquivos salvos em `/srv/cinema`:

| Serviço | Container | Porta LAN | Limite CPU / RAM | Papel e Regras de Segurança |
| :--- | :--- | :---: | :---: | :--- |
| **Jellyfin** | `cinema-jellyfin` | `8096` | `4.0 CPUs` / `2 GB` | Servidor de mídia para a LG; enxerga `/srv/cinema/downloads` apenas como **somente leitura (`:ro`)**; usa `/dev/dri` (VA-API). |
| **qBittorrent + VueTorrent** | `cinema-qbittorrent` | `8080` (`6881` P2P) | `2.0 CPUs` / `1 GB` | Fila de downloads com tema mobile; pausa *seeding* ao atingir 100% (`ratio 0` / `15 min`), upload máx. `50 KiB/s`, `UPnP` e `LSD` desativados, `HashingThreadsCount=2`. |
| **Prowlarr** | `cinema-prowlarr` | `9696` | `1.0 CPU` / `512 MB` | Buscador unificado de filmes/séries para celular e navegador da TV; fala com o qBittorrent internamente via `http://qbittorrent:8080`. |
| **Miracast (Opção 1)** | Flatpak (`--system`) | Wi-Fi Direct | Sob demanda | *GNOME Network Displays* — espelhamento estilo Smart View direto para o *Screen Share* da LG. |
| **Sunshine (Opção 2)** | Nativo (`/usr/bin/sunshine`) | `47984–48010` | Sob demanda | Espelhamento de baixa latência para o app *Moonlight* na LG (configurado em **1080p @ 30 FPS / VA-API**). |

### 1.3 Blindagem de Rede (`Zero-Rastro`)

A trava de rede valida identidade de Camada 2 (e não apenas faixa de IP) para impedir rastros P2P ou portas abertas em universidades e clientes:

* **SSIDs autorizados:** `<SEU_WIFI_2.4G>` e `<SEU_WIFI_5G>`
* **BSSIDs autorizados:** `XX:XX:XX:XX:XX:01` (2.4G) e `XX:XX:XX:XX:XX:02` (5G)
* **MAC do Gateway (`192.168.1.1`):** `XX:XX:XX:XX:XX:00`
* **Firewall UFW:** Portas abertas exclusivamente para `192.168.1.0/24`.
* **Defesas automáticas:**
  * `/lib/systemd/system-sleep/99-cinema-sleep`: derruba todos os containers e o Sunshine **antes** de o notebook suspender/fechar a tampa (evita vazamento ao acordar fora de casa).
  * `/etc/NetworkManager/dispatcher.d/99-cinema-guard`: ao detectar rede externa, mantém tudo desligado por padrão e exibe notificação.
  * `/usr/local/bin/cinema-on`: em rede externa, exige aprovação manual em caixa de diálogo (`zenity`) válida apenas até a próxima desconexão.

---

## 2. Passo a Passo Pós-Execução do Script

Execute os passos abaixo **uma única vez**, logo após o término do `bootstrap_cinema_vaio.sh`.

### Passo 0 — Validação Inicial, Grupo `docker` e Wi-Fi 5 GHz

1. **Faça Logout e Login no Ubuntu (uma única vez):**
   * O script adicionou seu usuário aos grupos `docker`, `video` e `render`. Fazer logout/login garante que o ícone perto do relógio e os comandos de terminal funcionem sem precisar de `sg docker` ou `sudo`.
2. **Troque o Wi-Fi do VAIO para 5 GHz:**
   * Conecte na rede **`<SEU_WIFI_5G>`** nas configurações do Ubuntu.
   * *Verificação:* Deve aparecer a notificação `Rede de Casa Reconhecida (<SEU_WIFI_5G>)`.
3. **Ligue a stack e anote o IP atual e a senha inicial do qBittorrent:**
   * Clique no ícone **`Cinema: OFF`** perto do relógio -> **Ligar Cinema TV** (ou rode `cinema-on` no terminal).
   * Rode no terminal:
     ```bash
     /usr/local/bin/cinema-net-check
     docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
     docker logs cinema-qbittorrent 2>&1 | grep -i "temporary password" | tail -n 1
     ```
   * *Verificação:* A primeira linha deve começar com `HOME|<SEU_WIFI_5G>|<SEU_IP>`, os três containers (`cinema-jellyfin`, `cinema-qbittorrent`, `cinema-prowlarr`) devem aparecer como `Up`, e a última linha exibirá a senha temporária do `admin`.

---

### Passo 1 — Configurar o qBittorrent + VueTorrent (`:8080`)

1. No navegador do Ubuntu, abra `http://localhost:8080` (ou clique em **Abrir qBittorrent** no ícone perto do relógio).
2. Faça login com usuário **`admin`** e a **senha temporária** capturada no Passo 0.
3. Vá em **Settings (Engrenagem) -> Web UI -> Authentication**:
   * Defina um **usuário e senha definitivos** (anote-os — serão usados no Prowlarr).
   * Salve as alterações.
4. Confira em **Settings -> BitTorrent -> Seeding Limits**:
   * Verifique se está ativo o limite de **Ratio = `0`** ou **Seeding Time = `15` minutos** com ação **Stop / Pause torrent**.
   * Verifique em **Connection** se **UPnP / NAT-PMP** está desmarcado e em **BitTorrent** se **Local Peer Discovery (LSD)** está desmarcado.
5. **Teste no celular (no Wi-Fi de casa):**
   * Abra `http://<IP-DO-UBUNTU>:8080` no navegador do celular e faça login.
   * *Verificação:* O layout mobile do **VueTorrent** carrega limpo e adaptado à tela vertical. (Dica: no Chrome/Safari do celular, use **"Adicionar à tela inicial"** para virar um ícone de app.)

---

### Passo 2 — Configurar o Prowlarr (`:9696`) — Buscador de Filmes

1. Abra `http://localhost:9696` no navegador do Ubuntu.
2. Na tela inicial de autenticação:
   * **Authentication Method:** `Forms (Login Page)`
   * **Authentication Required:** `Enabled` (ou `Disabled for Local Addresses` se preferir não digitar senha na rede de casa)
   * Crie seu usuário e senha e clique em **Save**.
3. **Conectar ao qBittorrent (via rede interna Docker `cinema_net`):**
   * Vá em **Settings -> Download Clients -> `+` -> qBittorrent**.
   * Preencha:
     * **Name:** `qBittorrent`
     * **Host:** `qbittorrent`
     * **Port:** `8080`
     * **Username / Password:** os que você definiu no Passo 1.
   * Clique em **Test** (aguarde o ícone verde de sucesso) e depois em **Save**.
4. **Adicionar Indexadores:**
   * Vá em **Indexers -> Add Indexer**.
   * Adicione os indexadores públicos ou privados de sua preferência no catálogo do Prowlarr.
   * Em cada um, clique em **Test** -> **Save**.
5. **Teste de busca e envio para a fila pelo celular:**
   * Acesse `http://<IP-DO-UBUNTU>:9696` no celular (também vale salvar na tela inicial).
   * Vá em **Search**, digite o nome de um filme, ordene por **Peers/Seeders** e clique no botão de download (**Grab**).
   * *Regra de ouro ao escolher o release:* dê preferência a **1080p `x264`/`H.264`** ou **`HEVC`/`x265` SDR**. **Evite** arquivos com `AV1` ou `4K HDR / Dolby Vision` no título.
   * *Verificação:* O filme aparece automaticamente baixando no qBittorrent (`:8080`) dentro de `/srv/cinema/downloads/filmes`.

---

### Passo 3 — Configurar o Jellyfin (`:8096`) — Perfis, VA-API VRM-Safe e Legendas PT-BR

#### 3.1 Assistente Inicial e Bibliotecas
1. Abra `http://localhost:8096` no navegador do Ubuntu.
2. Selecione idioma **Portuguese (Brazil)** e crie sua conta administradora (ex.: `admin`).
3. Em **Bibliotecas de Mídia**, adicione duas bibliotecas:
   * **Biblioteca 1 — Filmes:**
     * Tipo de conteúdo: `Filmes (Movies)`
     * Pasta: `/media/filmes`
     * Idioma preferido / País: `Portuguese` / `Brazil`
     * **CRÍTICO (VRM-Safe):** role para baixo e deixe **DESMARCADAS** as opções:
       * `Ativar extração de imagens de capítulo` (*Chapter Images*)
       * `Ativar geração de imagens Trickplay` (*Trickplay*)
   * **Biblioteca 2 — Séries:**
     * Tipo de conteúdo: `Séries (Shows)`
     * Pasta: `/media/series`
     * Idioma preferido / País: `Portuguese` / `Brazil`
     * Deixe **DESMARCADAS** *Chapter Images* e *Trickplay*.
4. Conclua o assistente (deixe acesso remoto/UPnP desmarcados).

#### 3.2 Perfil Adicional / Infantil (Opcional)
1. Vá em **Painel (Dashboard) -> Usuários -> `+`**.
2. Crie o perfil secundário (pode deixar sem senha na rede local se quiser facilitar no controle remoto da TV).
3. Na aba **Controle Parental**, caso queira, defina a classificação indicativa máxima e salve.

#### 3.3 Aceleração por Hardware (AMD Lucienne + VRM-Safe)
1. Vá em **Painel -> Reprodução (Playback) -> Transcodificação (Transcoding)**.
2. Ajuste exatamente os campos abaixo:
   * **Aceleração de hardware:** `Video Acceleration API (VAAPI)`
   * **Dispositivo VA-API:** `/dev/dri/renderD128`
   * **Ativar decodificação de hardware para:**
     * **MARCAR:** `H264`, `HEVC`, `HEVC 10bit`, `VP9`, `MPEG2`, `VC1`
     * **DESMARCAR:** `AV1` *(inexistente na GPU Lucienne)*
   * **Ativar codificação de hardware:** **MARCAR**
   * **Ativar mapeamento de tons (HDR Tone Mapping / VPP):** **DESMARCAR** *(protege os shaders 3D e o limite SoC de 9,5 A do VRM)*
   * **Threads de codificação:** mudar de `Auto` para **`4`**
3. Role até o fim da página e clique em **Salvar**.

#### 3.4 Legendas PT-BR Automáticas (OpenSubtitles.com)
1. Crie uma conta gratuita em **`https://www.opensubtitles.com`** *(atenção: precisa ser o `.com`, pois a API do antigo `.org` foi descontinuada)*.
2. No Jellyfin, vá em **Painel -> Plugins -> Catálogo**, procure **Open Subtitles** e clique em **Instalar**.
3. Reinicie o container do Jellyfin no terminal:
   ```bash
   docker restart cinema-jellyfin
   ```
4. Recarregue o navegador, vá em **Painel -> Plugins -> Open Subtitles**, insira seu usuário e senha do `opensubtitles.com` e salve.
5. Vá em **Painel -> Bibliotecas**, clique nos **3 pontinhos (`...`)** em **Filmes -> Gerenciar Biblioteca**, role até **Download de Legendas**:
   * Marque **Portuguese (Brazil)** (e opcionalmente *Portuguese*).
   * Marque **Open Subtitles** em *Provedores de legendas*.
   * Clique em **OK** e repita o processo na biblioteca **Séries**.
6. *Verificação:* Com um filme concluído no qBittorrent, clique em **Painel -> Bibliotecas -> Escanear Todas as Bibliotecas**. A capa, a sinopse em português e a legenda `.srt` PT-BR aparecerão automaticamente.

---

### Passo 4 — Configurar a TV LG 50UM7500PSB

1. **Instalar os apps nativos via Homebrew Channel:**
   * Na TV, abra o **Homebrew Channel**.
   * Procure e instale **Jellyfin** (para assistir aos filmes e séries).
   * Procure e instale **Moonlight** (para a Opção 2 de espelhamento de tela).
2. **Conectar o Jellyfin da TV ao Ubuntu:**
   * Abra o app **Jellyfin** na LG.
   * Em endereço do servidor, informe: `http://<IP-DO-UBUNTU>:8096`
   * Escolha o perfil (principal ou outro perfil) e faça login.
   * *Verificação:* Dê play no filme baixado, abra a engrenagem do player -> **Informações de Reprodução** e confirme **`Reprodução Direta (Direct Play)`** (carga mínima no VAIO, ~49 °C).
3. **Gerenciar a fila pelo navegador da TV (opcional):**
   * Abra o **Navegador Web** nativo da LG e salve nos favoritos:
     * `http://<IP-DO-UBUNTU>:9696` *(Buscar novos filmes no Prowlarr)*
     * `http://<IP-DO-UBUNTU>:8080` *(Ver fila e progresso no qBittorrent)*

---

### Passo 5 — Configurar e Testar o Espelhamento de Tela

> **Regra VRM-Safe:** Não rode transcodificação no Jellyfin ao mesmo tempo em que espelha a tela.

#### Opção 1 — Miracast Nativo (Estilo Smart View, sem app extra na TV)
1. Clique no ícone perto do relógio no Ubuntu -> **Espelhar Tela: Miracast / Smart View (Opção 1)**.
2. Aguarde a **LG 50UM7500PSB** aparecer na lista, clique nela e aceite o aviso na tela da TV com o controle remoto.
3. *Verificação:* A tela e o áudio do Ubuntu aparecem na TV. *(Se a placa Intel 3165 derrubar o Wi-Fi durante o espelhamento ou a imagem engasgar, use a Opção 2 abaixo.)*

#### Opção 2 — Sunshine + Moonlight (Baixa Latência via Rede 5 GHz + GPU AMD)
1. Clique no ícone perto do relógio -> **Ligar Espelho Sunshine / Moonlight (Opção 2)**.
2. Clique em **Abrir Painel PIN do Sunshine (`https://localhost:47990`)**:
   * Aceite o aviso de certificado autoassinado local e crie um usuário/senha do Sunshine.
   * Vá em **Configuration -> Video** e garanta:
     * **Encoder:** `VA-API`
     * **Adapter Name:** `/dev/dri/renderD128`
   * Clique em **Save** e **Apply**.
3. Na TV LG, abra o app **Moonlight**:
   * Clique em **Configurações (Engrenagem)** no Moonlight e ajuste para **1080p**, **30 FPS** e **10–15 Mbps** *(suave para filmes/desktop e super leve para o limite de 11 W do VAIO)*.
   * Adicione/selecione o computador pelo IP do Ubuntu (`<IP-DO-UBUNTU>`). A TV exibirá um **PIN de 4 dígitos**.
4. Volte ao painel do Sunshine (`https://localhost:47990 -> aba PIN`), digite os 4 dígitos exibidos na TV e confirme.
5. *Verificação:* Ao clicar em **Desktop** no Moonlight da TV, a área de trabalho do Ubuntu abre na LG em 1080p com áudio. Quando terminar, clique em **Desligar Sunshine** no ícone perto do relógio.

---

## 3. Teste da Blindagem Zero-Rastro (Recomendado)

Antes de levar o notebook para a universidade ou para um cliente pela primeira vez, valide a proteção em 1 minuto usando o roteador do seu celular:

1. Com o Cinema TV ligado em casa (`Cinema: ON`), ligue o **Ponto de Acesso (Hotspot)** do seu celular e conecte o Ubuntu nele.
2. *Verificação esperada:*
   * Em poucos segundos, o ícone muda para **`Cinema: OFF`** e surge uma notificação crítica informando que os containers foram derrubados por entrada em rede externa.
   * Rodar `docker ps` no terminal não deve listar nenhum container `cinema-*`.
   * Ao clicar em **Ligar Cinema TV** estando no hotspot, aparece a janela popup do **`zenity`** exigindo confirmação explícita antes de iniciar qualquer container.
3. Reconecte na **`<SEU_WIFI_5G>`** e confirme a notificação de rede doméstica reconhecida.

---

## 4. Comandos Úteis do Dia a Dia e Manutenção

```bash
# Ligar / desligar o Cinema TV pelo terminal (mesmo efeito do ícone perto do relógio)
cinema-on
cinema-off

# Ligar / desligar o espelhamento Sunshine (Opção 2)
espelho-sunshine-on
espelho-sunshine-off

# Conferir assinatura de rede atual (HOME vs EXTERNAL)
/usr/local/bin/cinema-net-check

# Monitorar consumo real de CPU/RAM dos containers (checar tetos VRM-Safe)
docker stats --no-stream

# Monitorar temperatura da APU durante streaming ou espelhamento
sensors | grep -iE 'tctl|edge|ppt'

# Ver espaço livre na partição raiz (/srv/cinema) e arquivos baixados
df -h /srv/cinema
du -sh /srv/cinema/downloads/*

# Exibir o guia embutido no próprio script de bootstrap (offline)
~/Documentos/Projetos/CinemaTV/bootstrap_cinema_vaio.sh --guide
```

### Limpeza de Filmes Já Assistidos
* Você pode apagar filmes já assistidos de três formas:
  1. Pelo **VueTorrent** no celular (`:8080`) -> clique no torrent -> **Delete** marcando **Also delete files on disk** *(forma mais limpa)*.
  2. Pelo próprio **Jellyfin** (se o perfil for admin e o volume for alterado de `:ro`, mas mantivemos `:ro` de propósito por segurança).
  3. Pelo gerenciador de arquivos/terminal no Ubuntu em `/srv/cinema/downloads/filmes`.

---

## 5. Backup e Restauração Pós-Formatação do HD

Para reconstruir tudo do zero em menos de 10 minutos caso formate o Ubuntu no futuro, mantenha **3 arquivos** salvos fora do notebook (nuvem ou pendrive externo):

1. `bootstrap_cinema_vaio.sh` *(o script único de provisionamento)*
2. `CINEMA_TV_GUIA_COMPLETO.md` *(esta documentação)*
3. `vrm-shield.service` *(seu script/serviço do `ryzenadj` para contenção de 11 W / 17,5 A)*
4. *(Opcional, mas economiza todo o Passo 1 ao Passo 3)* O pacote de configurações dos containers:

```bash
# Gerar backup das configurações (sem os filmes, ocupa poucos MB)
cinema-off
sudo tar -czf ~/Documentos/Projetos/CinemaTV/cinema_configs_backup.tar.gz /srv/cinema/config
```

### Sequência Exata Após Formatar o Ubuntu
1. **Primeiro:** restaure e ative o **`vrm-shield.service`** (`ryzenadj`).
2. **Segundo:** copie e rode o bootstrap:
   ```bash
   chmod +x bootstrap_cinema_vaio.sh
   ./bootstrap_cinema_vaio.sh
   ```
   *(Se tiver trocado de roteador até lá, escolha a opção `[2]` no prompt inicial do script para capturar os novos SSID/BSSID/MAC automaticamente.)*
3. **Terceiro (se tiver salvo o backup de configs):**
   ```bash
   cinema-off
   sudo tar -xzf cinema_configs_backup.tar.gz -C /
   sudo chown -R "$(id -u):$(id -g)" /srv/cinema/config
   cinema-on
   ```
4. **Na LG 50UM7500PSB:** nada precisa ser reinstalado; caso o IP local do Ubuntu mude após a formatação, basta atualizar o IP no app **Jellyfin** (e no **Moonlight**) da TV.
