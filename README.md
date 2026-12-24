# Home Media Systems — Stack Docker Modular & ETL VA-API

Infraestrutura local de **Home Media Server** em Docker Compose modular, projetada para rodar em notebooks/mini-PCs Linux com baixo consumo elétrico (**VRM-Safe**), aceleração de vídeo por hardware (**AMD VA-API**) e painel web unificado para controle via desktop, celular ou Smart TV (LG webOS).

## Arquitetura dos Serviços

| Serviço | Container | Porta Padrão | Descrição |
| :--- | :--- | :---: | :--- |
| **Central** | `cinema-central` | `42000` | Painel web (FastAPI) que unifica busca, fila, biblioteca Jellyfin, ETL e atalhos |
| **Jellyfin** | `cinema-jellyfin` | `42001` | Servidor de mídia com aceleração por hardware (`/dev/dri`, VA-API) |
| **Prowlarr** | `cinema-prowlarr` | `42002` | Gerenciador/buscador unificado de indexadores |
| **qBittorrent** | `cinema-qbittorrent` | `42003` | Cliente de downloads com suporte a VueTorrent |
| **Stremio Server** | `cinema-stremio` | `42010` | Servidor local auxiliar de streaming |
| **Sunshine Proxy** | `cinema-sunshine-proxy` | `42013` | Proxy Nginx local para interface web do Sunshine |
| **ETL Manager** | `cinema-etl-mgr` | `42014` | Painel web (Flask + `ffprobe`) para acompanhar a fila de conversão e limpar originais |

## Pipeline de ETL (HEVC + VA-API)

- **`scripts/etl-media.sh`**: inspeciona cada arquivo de vídeo via `ffprobe`, extrai legendas em texto (`pt-BR`, `en` e idioma original) para `.srt`, e decide entre remux rápido (`-c:v copy -tag:v hvc1`) ou transcodificação **HEVC VA-API** (`main` / `main10`) com áudio `AC3 5.1` e `+faststart`, sob `nice -n 19 ionice -c 3`.
- **`scripts/etl-queue.sh`**: processa a fila com trava `flock` (`/tmp/cinema-etl.lock`).
- **`systemd/cinema-etl.path` & `systemd/cinema-etl.service`**: disparam o ETL automaticamente ao detectar alteração no arquivo gatilho `/srv/cinema/downloads/.etl-trigger`.

## Estrutura do Repositório

```text
.
├── docs/
│   ├── GUIA_INSTALACAO_CINEMA_TV.md    # Guia pós-instalação e boas práticas VRM-Safe / Zero-Rastro
│   └── MANUAL_LG_WEBOS_PENDRIVE.md     # Guia de provisionamento webOS + pendrive ext4
├── scripts/
│   ├── cinema-tray.py                  # Indicador de bandeja GTK/AppIndicator para desktop Ubuntu
│   ├── etl-media.sh                    # Conversor/remuxer HEVC VA-API + extração de legendas
│   └── etl-queue.sh                    # Orquestrador da fila com lock
├── srv-cinema/
│   ├── central/                        # App FastAPI + interface web unificada
│   ├── compose.d/                      # Um arquivo Compose por serviço
│   ├── etl-mgr/                        # App Flask + interface do gerenciador de ETL
│   ├── docker-compose.yml              # Include modular da stack
│   └── sunshine-nginx.conf             # Proxy reverso para o Sunshine
├── systemd/
│   ├── cinema-etl.path                 # Watcher systemd do gatilho de download
│   └── cinema-etl.service              # Unit oneshot do ETL (ajuste User=)
├── .env.example                        # Modelo de variáveis de ambiente
└── setup.sh                            # Script de bootstrap inicial
```

## Instalação Rápida

1. Clone o repositório e crie seu `.env` local:
   ```bash
   git clone https://github.com/rafaelduarte82/home-media-systems.git
   cd home-media-systems
   cp .env.example .env
   ```
2. Edite `.env` com os valores da sua rede local, IDs de grupo (`id -g render` / `id -g video`), credenciais do qBittorrent e chaves de API do Prowlarr/Jellyfin.
3. Execute o bootstrap:
   ```bash
   chmod +x setup.sh scripts/etl-media.sh scripts/etl-queue.sh
   ./setup.sh
   ```
4. *(Opcional)* Para disparo imediato via `systemd` ao concluir downloads:
   - Edite `systemd/cinema-etl.service` trocando `User=SEU_USUARIO` pelo seu usuário Linux.
   - Copie ambos os arquivos para `/etc/systemd/system/` e habilite o watcher:
     ```bash
     sudo cp systemd/cinema-etl.path systemd/cinema-etl.service /etc/systemd/system/
     sudo systemctl daemon-reload
     sudo systemctl enable --now cinema-etl.path
     ```

## Segurança e Privacidade

- **Nunca versione** `.env`, arquivos de configuração (`srv-cinema/config/`), downloads, chaves de API, senhas, SSIDs, BSSIDs ou endereços MAC reais.
- Todos os exemplos deste repositório utilizam IPs e identificadores fictícios (`192.168.1.x`, `XX:XX:XX:XX:XX:XX`, `<SEU_WIFI_5G>`).
- Os scripts em `srv-cinema/` não contêm segredos hardcoded — tudo é injetado via variáveis de ambiente.

## Documentação Complementar

- [Guia de Instalação — Cinema TV & Espelhamento](docs/GUIA_INSTALACAO_CINEMA_TV.md)
- [Manual Consolidado — LG webOS + Pendrive ext4](docs/MANUAL_LG_WEBOS_PENDRIVE.md)

## Licença

MIT — veja [LICENSE](LICENSE).
