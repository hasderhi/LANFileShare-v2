#!/usr/bin/env python3
from __future__ import annotations

import errno
import io
import json
import os
import sys
import threading
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox
from pathlib import Path

import customtkinter as ctk
import segno
from PIL import Image, ImageTk

from server import DEFAULT_PORT, create_server, lan_addresses


APP_DIR = Path(__file__).resolve().parent
ASSETS_DIR = APP_DIR / "assets"

BG = ("#fafafa", "#0f0f11")
CARD = ("#ffffff", "#18181b")
BORDER = ("#e4e4e7", "#2a2a2f")
HOVER = ("#efeff1", "#222226")
TEXT = ("#18181b", "#f4f4f5")
MUTED = ("#71717a", "#8e8e98")
ACCENT = "#5457e5"
ACCENT_HOVER = "#4346cc"
GREEN = "#22c55e"
DOT_OFF = ("#c4c4cc", "#4a4a52")

START_STYLE = dict(fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#ffffff")
STOP_STYLE = dict(fg_color="transparent", hover_color=HOVER, text_color=MUTED)

THEMES = ["System", "Light", "Dark"]


def config_path() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "LANFileShare" / "config.json"


DEFAULT_CONFIG = {
    "port": DEFAULT_PORT,
    "directory": str(Path.home() / "LANFileShare"),
    "max_upload_mb": 2048,
    "theme": "System",
    "start_on_launch": False,
}


def load_config() -> dict:
    config = DEFAULT_CONFIG.copy()
    try:
        stored = json.loads(config_path().read_text(encoding="utf-8"))
        if isinstance(stored, dict):
            config.update({key: value for key, value in stored.items() if key in config})
    except (OSError, json.JSONDecodeError):
        pass
    try:
        config["port"] = int(config["port"])
        config["max_upload_mb"] = int(config["max_upload_mb"])
    except (TypeError, ValueError):
        config["port"] = DEFAULT_CONFIG["port"]
        config["max_upload_mb"] = DEFAULT_CONFIG["max_upload_mb"]
    if config["theme"] not in THEMES:
        config["theme"] = "System"
    config["directory"] = str(config["directory"])
    config["start_on_launch"] = bool(config["start_on_launch"])
    return config


def save_config(config: dict) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(config, indent=2), encoding="utf-8")
    temporary.replace(path)


def load_image(name: str) -> Image.Image | None:
    try:
        return Image.open(ASSETS_DIR / name).convert("RGBA")
    except (OSError, ValueError):
        return None


def primary_button(master, **kwargs) -> ctk.CTkButton:
    return ctk.CTkButton(master, height=44, corner_radius=12, border_width=0,
                         font=ctk.CTkFont(size=14, weight="bold"),
                         **{**START_STYLE, **kwargs})


def quiet_button(master, **kwargs) -> ctk.CTkButton:
    return ctk.CTkButton(master, height=44, corner_radius=12, border_width=1,
                         border_color=BORDER, fg_color="transparent", hover_color=HOVER,
                         text_color=TEXT, font=ctk.CTkFont(size=14), **kwargs)


class LANFileShareApp(ctk.CTk):
    def __init__(self):
        self.config_data = load_config()
        ctk.set_appearance_mode(self.config_data["theme"])
        super().__init__(fg_color=BG)

        self.title("LANFileShare v2")
        self.geometry("380x580")
        self.resizable(False, False)

        self.server = None
        self.token: str | None = None
        self.addresses: list[str] = []
        self.selected: str = ""
        self.qr_image = None
        self._settings: ctk.CTkToplevel | None = None

        icon = load_image("icon.png")
        self._icon_photo = ImageTk.PhotoImage(icon.resize((256, 256), Image.LANCZOS)) if icon else None
        self.icon_image = (
            ctk.CTkImage(light_image=icon, dark_image=icon, size=(88, 88)) if icon else None
        )
        self._apply_icon(self)

        self._build_ui()
        self._refresh_view()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        if self.config_data["start_on_launch"]:
            self.after(350, self.start_server)

    def _apply_icon(self, window) -> None:
        if self._icon_photo is None:
            return

        def apply():
            try:
                window.iconphoto(False, self._icon_photo)
            except tk.TclError:
                pass

        apply()
        window.after(300, apply)

    def _build_ui(self) -> None:
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=28, pady=(22, 0))

        dark_ink = load_image("logo_light.png")
        light_ink = load_image("logo_dark.png")
        base = dark_ink or light_ink
        if base:
            height = 26
            width = round(base.width * height / base.height)
            self.logo_image = ctk.CTkImage(
                light_image=dark_ink or light_ink, dark_image=light_ink or dark_ink,
                size=(width, height),
            )
            ctk.CTkLabel(header, image=self.logo_image, text="").pack(side="left")
        else:
            ctk.CTkLabel(header, text="LANFileShare v2", text_color=TEXT,
                         font=ctk.CTkFont(size=18, weight="bold")).pack(side="left")

        ctk.CTkButton(
            header, text="Settings", width=76, height=32, corner_radius=8,
            fg_color="transparent", hover_color=HOVER, text_color=MUTED,
            font=ctk.CTkFont(size=13), command=self.open_settings,
        ).pack(side="right")

        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(side="bottom", fill="x", padx=28, pady=(0, 24))

        self.toggle_button = ctk.CTkButton(
            actions, text="Start server", height=46, corner_radius=12, border_width=0,
            font=ctk.CTkFont(size=14, weight="bold"), command=self.toggle_server,
            **START_STYLE,
        )
        self.toggle_button.pack(side="bottom", fill="x")

        self.link_row = ctk.CTkFrame(actions, fg_color="transparent")
        self.link_row.grid_columnconfigure((0, 1), weight=1, uniform="links")
        primary_button(self.link_row, text="Open in browser", command=self.open_interface).grid(
            row=0, column=0, sticky="ew", padx=(0, 5))
        self.copy_button = quiet_button(self.link_row, text="Copy link", command=self.copy_link)
        self.copy_button.grid(row=0, column=1, sticky="ew", padx=(5, 0))

        self.stage = ctk.CTkFrame(self, width=244, height=244, corner_radius=22,
                                  fg_color=CARD, border_width=1, border_color=BORDER)
        self.stage.pack(pady=(34, 22))
        self.stage.pack_propagate(False)
        self.stage_label = ctk.CTkLabel(self.stage, text="", image=self.icon_image)
        self.stage_label.place(relx=0.5, rely=0.5, anchor="center")

        status = ctk.CTkFrame(self, fg_color="transparent")
        status.pack()
        self.status_dot = ctk.CTkFrame(status, width=9, height=9, corner_radius=5, fg_color=DOT_OFF)
        self.status_dot.pack(side="left")
        self.status_label = ctk.CTkLabel(status, text="Stopped", text_color=TEXT,
                                         font=ctk.CTkFont(size=17, weight="bold"))
        self.status_label.pack(side="left", padx=(8, 0))

        self.address_label = ctk.CTkLabel(self, text="", text_color=MUTED, font=ctk.CTkFont(size=13))
        self.address_menu = ctk.CTkOptionMenu(
            self, values=[""], width=220, height=30, corner_radius=8,
            fg_color=HOVER, button_color=HOVER, button_hover_color=BORDER,
            text_color=MUTED, dropdown_text_color=TEXT, font=ctk.CTkFont(size=13),
            command=self._select_address,
        )

    def _refresh_view(self) -> None:
        running = self.server is not None
        self.status_dot.configure(fg_color=GREEN if running else DOT_OFF)
        self.status_label.configure(text="Running" if running else "Stopped")
        self.address_label.pack_forget()
        self.address_menu.pack_forget()
        self.link_row.pack_forget()

        if running:
            port = self.server.server_port
            entries = [f"{ip}:{port}" for ip in self.addresses]
            if len(entries) > 1:
                self.address_menu.configure(values=entries)
                self.address_menu.set(f"{self.selected}:{port}")
                self.address_menu.pack(pady=(8, 0))
            else:
                self.address_label.configure(text=entries[0])
                self.address_label.pack(pady=(6, 0))
            self._show_qr()
            self.toggle_button.configure(text="Stop server", **STOP_STYLE)
            self.link_row.pack(side="bottom", fill="x", pady=(0, 8))
        else:
            self.stage.configure(fg_color=CARD)
            self.stage_label.configure(image=self.icon_image)
            self.qr_image = None
            self.toggle_button.configure(text="Start server", **START_STYLE)

    def _show_qr(self) -> None:
        qr = segno.make(self._link(), error="m")
        buffer = io.BytesIO()
        qr.save(buffer, kind="png", scale=12, border=0, dark="#111111", light="#ffffff")
        buffer.seek(0)
        image = Image.open(buffer).convert("RGB")
        self.qr_image = ctk.CTkImage(light_image=image, dark_image=image, size=(200, 200))
        self.stage.configure(fg_color="#ffffff")
        self.stage_label.configure(image=self.qr_image)

    def _link(self) -> str:
        return f"http://{self.selected}:{self.server.server_port}/#token={self.token}"

    def _select_address(self, value: str) -> None:
        self.selected = value.rsplit(":", 1)[0]
        self._show_qr()

    def toggle_server(self) -> None:
        if self.server is None:
            self.start_server()
        else:
            self.stop_server()

    def start_server(self) -> None:
        if self.server is not None:
            return
        try:
            port = int(self.config_data["port"])
            server, token = create_server(
                port=port,
                directory=self.config_data["directory"],
                max_upload_mb=int(self.config_data["max_upload_mb"]),
                verbose=False,
            )
        except OSError as error:
            if error.errno == errno.EADDRINUSE or getattr(error, "winerror", None) == 10048:
                message = f"Port {self.config_data['port']} is already in use. Choose another port in Settings."
            else:
                message = str(error)
            messagebox.showerror("Could not start the server", message, parent=self)
            return
        except ValueError as error:
            messagebox.showerror("Could not start the server", str(error), parent=self)
            return

        self.server = server
        self.token = token
        self.addresses = lan_addresses() or ["127.0.0.1"]
        self.selected = self.addresses[0]
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.5},
                         daemon=True).start()
        self._refresh_view()

    def stop_server(self) -> None:
        server, self.server = self.server, None
        self.token = None
        self.addresses = []
        if server is not None:
            try:
                server.shutdown()
                server.server_close()
            except Exception:
                pass
        self._refresh_view()

    def open_interface(self) -> None:
        if self.server is not None:
            webbrowser.open(self._link())

    def copy_link(self) -> None:
        if self.server is None:
            return
        self.clipboard_clear()
        self.clipboard_append(self._link())
        self.update()
        self.copy_button.configure(text="Copied")
        self.after(1400, lambda: self.copy_button.configure(text="Copy link"))

    def open_settings(self) -> None:
        if self._settings is not None and self._settings.winfo_exists():
            self._settings.lift()
            self._settings.focus()
            return

        dialog = ctk.CTkToplevel(self, fg_color=BG)
        self._settings = dialog
        dialog.title("Settings")
        dialog.geometry("400x510")
        dialog.resizable(False, False)
        dialog.transient(self)
        self._apply_icon(dialog)

        def grab():
            try:
                dialog.grab_set()
                dialog.focus()
            except tk.TclError:
                pass
        dialog.after(200, grab)

        buttons = ctk.CTkFrame(dialog, fg_color="transparent")
        buttons.pack(side="bottom", fill="x", padx=28, pady=(0, 24))
        body = ctk.CTkFrame(dialog, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=28, pady=(14, 0))

        def caption(text):
            ctk.CTkLabel(body, text=text, text_color=MUTED, anchor="w",
                         font=ctk.CTkFont(size=12)).pack(fill="x", pady=(14, 5))

        def make_entry(parent, value):
            entry = ctk.CTkEntry(parent, height=38, corner_radius=10, border_color=BORDER,
                                 fg_color=CARD, text_color=TEXT)
            entry.insert(0, str(value))
            return entry

        caption("Port")
        port_entry = make_entry(body, self.config_data["port"])
        port_entry.pack(fill="x")

        caption("Shared folder")
        folder_row = ctk.CTkFrame(body, fg_color="transparent")
        folder_row.pack(fill="x")
        folder_entry = make_entry(folder_row, self.config_data["directory"])
        folder_entry.pack(side="left", fill="x", expand=True)

        def browse():
            selected = filedialog.askdirectory(
                parent=dialog, initialdir=folder_entry.get() or str(Path.home()))
            if selected:
                folder_entry.delete(0, "end")
                folder_entry.insert(0, selected)

        ctk.CTkButton(folder_row, text="Browse", width=76, height=38, corner_radius=10,
                      border_width=1, border_color=BORDER, fg_color="transparent",
                      hover_color=HOVER, text_color=TEXT, command=browse).pack(side="left", padx=(8, 0))

        caption("Maximum upload size (MiB)")
        limit_entry = make_entry(body, self.config_data["max_upload_mb"])
        limit_entry.pack(fill="x")

        caption("Appearance")
        theme_var = tk.StringVar(value=self.config_data["theme"])
        ctk.CTkSegmentedButton(
            body, values=THEMES, variable=theme_var, height=34,
            selected_color=ACCENT, selected_hover_color=ACCENT_HOVER,
            unselected_color=HOVER, unselected_hover_color=BORDER,
            text_color=TEXT, fg_color=HOVER,
        ).pack(fill="x")

        start_var = tk.BooleanVar(value=self.config_data["start_on_launch"])
        ctk.CTkSwitch(body, text="Start server on launch", variable=start_var,
                      progress_color=ACCENT, text_color=TEXT).pack(anchor="w", pady=(22, 0))

        def save():
            try:
                port = int(port_entry.get())
                max_upload = int(limit_entry.get())
                directory = folder_entry.get().strip()
                if not 1 <= port <= 65535:
                    raise ValueError("Port must be between 1 and 65535.")
                if max_upload < 1:
                    raise ValueError("Maximum upload size must be at least 1 MiB.")
                if not directory:
                    raise ValueError("Choose a shared folder.")
                directory = str(Path(directory).expanduser())
                Path(directory).mkdir(parents=True, exist_ok=True)
                updated = {
                    "port": port,
                    "directory": directory,
                    "max_upload_mb": max_upload,
                    "theme": theme_var.get(),
                    "start_on_launch": bool(start_var.get()),
                }
                save_config(updated)
            except (ValueError, OSError) as error:
                messagebox.showerror("Invalid settings", str(error), parent=dialog)
                return

            previous = self.config_data
            self.config_data = updated
            ctk.set_appearance_mode(updated["theme"])
            dialog.destroy()
            changed = any(previous[key] != updated[key] for key in ("port", "directory", "max_upload_mb"))
            if self.server is not None and changed:
                self.stop_server()
                self.start_server()

        quiet_button(buttons, text="Cancel", width=100, command=dialog.destroy).pack(side="right")
        primary_button(buttons, text="Save", width=120, command=save).pack(side="right", padx=(0, 9))

    def _on_close(self) -> None:
        if self.server is not None:
            self.stop_server()
        self.destroy()