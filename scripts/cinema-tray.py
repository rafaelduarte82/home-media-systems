#!/usr/bin/python3
import os
os.environ["GSETTINGS_SCHEMA_DIR"] = "/usr/share/glib-2.0/schemas"
import shutil
import subprocess
import threading
import webbrowser
import gi

gi.require_version('Gtk', '3.0')
gi.require_version('AyatanaAppIndicator3', '0.1')
from gi.repository import Gtk, GLib, AyatanaAppIndicator3 as AppIndicator

def load_env(path):
    cfg = {}
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip().strip('"').strip("'")
    return cfg

BASE_DIR = os.getenv("BASE_DIR", "/srv/cinema")
ENV_CFG = load_env(os.path.join(BASE_DIR, ".env"))
BASE_DIR = os.getenv("BASE_DIR", ENV_CFG.get("BASE_DIR", BASE_DIR))
PORT_JELLYFIN = int(os.getenv("PORT_JELLYFIN", ENV_CFG.get("PORT_JELLYFIN", "8096")))
PORT_PROWLARR = int(os.getenv("PORT_PROWLARR", ENV_CFG.get("PORT_PROWLARR", "9696")))
PORT_QBIT = int(os.getenv("PORT_QBIT", ENV_CFG.get("PORT_QBIT", "8080")))

class CinemaTray:
    def __init__(self):
        self.indicator = AppIndicator.Indicator.new(
            "cinema-tv-indicator", "media-playback-stop",
            AppIndicator.IndicatorCategory.APPLICATION_STATUS
        )
        self.indicator.set_status(AppIndicator.IndicatorStatus.ACTIVE)
        self.menu = Gtk.Menu()

        self.status_item = Gtk.MenuItem(label="Verificando status...")
        self.status_item.set_sensitive(False)
        self.menu.append(self.status_item)

        self.toggle_cinema = Gtk.MenuItem(label="Ligar Cinema TV")
        self.toggle_cinema.connect("activate", self.on_toggle_cinema)
        self.menu.append(self.toggle_cinema)

        self.menu.append(Gtk.SeparatorMenuItem())
        for label, port in [
            (f"Abrir Jellyfin (Filmes - :{PORT_JELLYFIN})", PORT_JELLYFIN),
            (f"Abrir Prowlarr (Buscar - :{PORT_PROWLARR})", PORT_PROWLARR),
            (f"Abrir qBittorrent (Fila - :{PORT_QBIT})", PORT_QBIT),
        ]:
            it = Gtk.MenuItem(label=label)
            it.connect("activate", lambda _, p=port: webbrowser.open(f"http://{self.get_ip()}:{p}"))
            self.menu.append(it)

        self.menu.append(Gtk.SeparatorMenuItem())
        miracast_it = Gtk.MenuItem(label="Espelhar Tela: Miracast / Smart View (Opcao 1)")
        miracast_it.connect("activate", lambda _: subprocess.Popen(["flatpak", "run", "org.gnome.NetworkDisplays"]))
        self.menu.append(miracast_it)

        self.has_sunshine = shutil.which("sunshine") is not None
        if self.has_sunshine:
            self.toggle_sunshine = Gtk.MenuItem(label="Ligar Espelho Sunshine / Moonlight (Opcao 2)")
            self.toggle_sunshine.connect("activate", self.on_toggle_sunshine)
            self.menu.append(self.toggle_sunshine)

            sun_ui = Gtk.MenuItem(label="Abrir Painel PIN do Sunshine (:47990)")
            sun_ui.connect("activate", lambda _: webbrowser.open("https://localhost:47990"))
            self.menu.append(sun_ui)

        self.menu.append(Gtk.SeparatorMenuItem())
        info_it = Gtk.MenuItem(label="Ver Enderecos (Celular/TV) e Espaco em Disco")
        info_it.connect("activate", self.show_info)
        self.menu.append(info_it)

        quit_it = Gtk.MenuItem(label="Fechar Icone")
        quit_it.connect("activate", lambda _: Gtk.main_quit())
        self.menu.append(quit_it)

        self.menu.show_all()
        self.indicator.set_menu(self.menu)
        self.cinema_on = False
        self.sunshine_on = False
        self.refresh_status()
        GLib.timeout_add_seconds(5, self.refresh_status)
        GLib.timeout_add_seconds(3, self.startup_popup)

    def get_ip(self):
        try:
            out = subprocess.check_output(["hostname", "-I"], text=True).strip()
            return out.split()[0] if out else "127.0.0.1"
        except Exception:
            return "127.0.0.1"

    def refresh_status(self):
        try:
            out = subprocess.check_output(
                ["docker", "ps", "--filter", "name=cinema-jellyfin", "--format", "{{.Names}}"],
                text=True, stderr=subprocess.DEVNULL
            ).strip()
            self.cinema_on = "cinema-jellyfin" in out
        except Exception:
            self.cinema_on = False

        if self.has_sunshine:
            self.sunshine_on = subprocess.call(["pgrep", "-x", "sunshine"], stdout=subprocess.DEVNULL) == 0
            self.toggle_sunshine.set_label(
                "Desligar Sunshine / Moonlight (Opcao 2)" if self.sunshine_on
                else "Ligar Espelho Sunshine / Moonlight (Opcao 2)"
            )

        if self.cinema_on:
            self.indicator.set_icon_full("media-playback-start", "Cinema ON")
            self.indicator.set_label(" Cinema: ON", "")
            self.status_item.set_label(f"Cinema ATIVO ({self.get_ip()})")
            self.toggle_cinema.set_label("Desligar Cinema TV")
        else:
            self.indicator.set_icon_full("media-playback-stop", "Cinema OFF")
            self.indicator.set_label(" Cinema: OFF", "")
            self.status_item.set_label("Cinema DESLIGADO (modo trabalho)")
            self.toggle_cinema.set_label("Ligar Cinema TV")
        return True

    def startup_popup(self):
        state = "ATIVO" if self.cinema_on else "DESLIGADO (sob demanda)"
        subprocess.Popen([
            "notify-send", "-i", "video-television",
            "Cinema TV & Espelhamento",
            f"Estado: {state}. Use o icone perto do relogio para ligar/desligar em 2 cliques."
        ])
        return False

    def run_async(self, cmd, widget):
        widget.set_sensitive(False)
        def worker():
            subprocess.run([cmd], check=False)
            GLib.idle_add(self._done, widget)
        threading.Thread(target=worker, daemon=True).start()

    def _done(self, widget):
        widget.set_sensitive(True)
        self.refresh_status()

    def on_toggle_cinema(self, _):
        self.run_async("/usr/local/bin/cinema-off" if self.cinema_on else "/usr/local/bin/cinema-on", self.toggle_cinema)

    def on_toggle_sunshine(self, _):
        self.run_async("/usr/local/bin/espelho-sunshine-off" if self.sunshine_on else "/usr/local/bin/espelho-sunshine-on", self.toggle_sunshine)

    def show_info(self, _):
        ip = self.get_ip()
        try:
            df = subprocess.check_output(["df", "-h", BASE_DIR], text=True).splitlines()[1].split()
            disk = f"{df[3]} livres de {df[1]}"
        except Exception:
            disk = "indisponivel"
        msg = (
            f"Jellyfin (TV): http://{ip}:{PORT_JELLYFIN}\n"
            f"Prowlarr (Buscar): http://{ip}:{PORT_PROWLARR}\n"
            f"qBittorrent (Fila): http://{ip}:{PORT_QBIT}\n"
            f"Disco {BASE_DIR}: {disk}"
        )
        subprocess.Popen(["notify-send", "-t", "10000", "-i", "video-television", "Enderecos do Cinema TV", msg])

if __name__ == "__main__":
    CinemaTray()
    Gtk.main()
