"""Janela principal e composição da interface gráfica."""

import sys
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox

from ui.about_view import AboutView
from ui.dashboard import Dashboard
from ui.history_view import HistoryView
from ui.organize_view import OrganizationOutcome, OrganizationView
from ui.scan_view import ScanView
from ui.sidebar import Sidebar
from ui.styles import (
    APP_NAME,
    COLORS,
    FONTS,
    PAGE_CONTENT,
    SIDEBAR_WIDTH,
    WINDOW_MIN_HEIGHT,
    WINDOW_MIN_WIDTH,
)
from organizer import OrganizationResult
from scanner import ScanResult


class MainWindow:
    """Monta a janela principal do Z | File Organizer."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.current_page = "dashboard"
        self.scan_result: ScanResult | None = None
        self.scan_completed_at: datetime | None = None
        self.scan_view: ScanView | None = None
        self.organization_view: OrganizationView | None = None
        self.history_view: HistoryView | None = None
        self.about_view: AboutView | None = None
        self.organization_result: OrganizationResult | None = None
        self.organization_completed_at: datetime | None = None
        self.organization_report_path: Path | None = None
        self.organization_report_error: str | None = None
        self.organization_error: str | None = None
        self._close_after_organization = False
        self._maximize_after_id: str | None = None
        self._configure_window()
        self._build_layout()
        self.show_page(self.current_page)
        self._maximize_after_id = self.root.after(100, self._maximize_window)
        self.root.bind("<Destroy>", self._cancel_pending_maximize, add="+")
        self.root.protocol("WM_DELETE_WINDOW", self._request_close)

    def _request_close(self) -> None:
        """Adia o fechamento até cópia e relatório terminarem."""
        if self.organization_view is not None and self.organization_view.is_organizing:
            if not self._close_after_organization:
                self._close_after_organization = True
                messagebox.showinfo(
                    "Organização em andamento",
                    "A janela será fechada quando a cópia e o relatório terminarem.",
                    parent=self.root,
                )
            return
        self.root.destroy()

    def _configure_window(self) -> None:
        self.root.title(APP_NAME)
        self.root.configure(bg=COLORS["background"])
        self.root.minsize(WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT)
        icons_directory = Path(__file__).resolve().parent.parent / "assets" / "icons"
        icon_images = [
            tk.PhotoImage(file=str(icons_directory / f"icon-{size}.png"))
            for size in (128, 256, 512)
        ]
        self.root.iconphoto(True, *icon_images)
        self.root._z_icon_images = icon_images
        if sys.platform == "win32":
            try:
                self.root.iconbitmap(str(icons_directory / "icon.ico"))
            except (tk.TclError, OSError):
                pass

    def _maximize_window(self) -> None:
        """Maximiza a janela com alternativas para diferentes sistemas."""
        self._maximize_after_id = None
        try:
            self.root.state("zoomed")
            return
        except tk.TclError:
            pass

        try:
            self.root.attributes("-zoomed", True)
            return
        except tk.TclError:
            pass

        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        self.root.geometry(f"{screen_width}x{screen_height}+0+0")

    def _cancel_pending_maximize(self, event: tk.Event) -> None:
        if event.widget is self.root and self._maximize_after_id is not None:
            try:
                self.root.after_cancel(self._maximize_after_id)
            except tk.TclError:
                pass
            self._maximize_after_id = None

    def _build_layout(self) -> None:
        self.root.grid_columnconfigure(0, minsize=SIDEBAR_WIDTH)
        self.root.grid_columnconfigure(1, minsize=1)
        self.root.grid_columnconfigure(2, weight=1)
        self.root.grid_rowconfigure(0, weight=1)

        self.sidebar = Sidebar(self.root, self.show_page)
        self.sidebar.grid(row=0, column=0, sticky="nsew")

        separator = tk.Frame(self.root, bg=COLORS["border"], width=1)
        separator.grid(row=0, column=1, sticky="ns")

        self.content = tk.Frame(self.root, bg=COLORS["background"])
        self.content.grid(row=0, column=2, sticky="nsew")
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(1, weight=1)

        self.header = tk.Frame(self.content, bg=COLORS["background"])
        self.header.grid(row=0, column=0, sticky="ew", padx=42, pady=(34, 22))
        self.header.grid_columnconfigure(0, weight=1)

        self.page_title = tk.Label(
            self.header,
            text="",
            font=FONTS["title"],
            fg=COLORS["text"],
            bg=COLORS["background"],
        )
        self.page_title.grid(row=0, column=0, sticky="w")

        self.page_description = tk.Label(
            self.header,
            text="",
            font=FONTS["subtitle"],
            fg=COLORS["muted"],
            bg=COLORS["background"],
        )
        self.page_description.grid(row=1, column=0, sticky="w", pady=(7, 0))

        self.page_area = tk.Frame(self.content, bg=COLORS["background"])
        self.page_area.grid(row=1, column=0, sticky="nsew", padx=42, pady=(0, 36))
        self.page_area.grid_columnconfigure(0, weight=1)
        self.page_area.grid_rowconfigure(0, weight=1)

    def show_page(self, page_id: str) -> None:
        """Exibe o cabeçalho e o espaço de conteúdo da tela selecionada."""
        if page_id not in PAGE_CONTENT:
            return

        self.current_page = page_id
        title, description = PAGE_CONTENT[page_id]
        self.page_title.configure(text=title)
        self.page_description.configure(text=description)
        self.sidebar.set_active(page_id)

        for widget in self.page_area.winfo_children():
            if any(
                widget is view
                for view in (self.scan_view, self.organization_view, self.history_view, self.about_view)
            ):
                widget.grid_remove()
            else:
                widget.destroy()

        if page_id == "dashboard":
            self.dashboard = Dashboard(
                self.page_area,
                self.show_page,
                scan_result=self.scan_result,
                scan_completed_at=self.scan_completed_at,
                organization_result=self.organization_result,
                organization_completed_at=self.organization_completed_at,
            )
            self.dashboard.grid(row=0, column=0, sticky="nsew")
            return

        if page_id == "scan":
            if self.scan_view is None:
                self.scan_view = ScanView(
                    self.page_area,
                    on_result=self._record_scan_result,
                    initial_result=self.scan_result,
                )
            self.scan_view.grid(row=0, column=0, sticky="nsew")
            return

        if page_id == "organize":
            if self.organization_view is None:
                self.organization_view = OrganizationView(
                    self.page_area,
                    self.scan_result,
                    self._record_organization_outcome,
                )
            elif not self.organization_view.is_organizing:
                self.organization_view.set_scan_result(self.scan_result)
            self.organization_view.grid(row=0, column=0, sticky="nsew")
            return

        if page_id == "history":
            if self.history_view is None:
                self.history_view = HistoryView(self.page_area)
            else:
                self.history_view.refresh()
            self.history_view.grid(row=0, column=0, sticky="nsew")
            return

        if page_id == "about":
            if self.about_view is None:
                self.about_view = AboutView(self.page_area)
            self.about_view.grid(row=0, column=0, sticky="nsew")
            return

        placeholder = tk.Frame(
            self.page_area,
            bg=COLORS["surface"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        placeholder.grid(row=0, column=0, sticky="nsew")
        placeholder.grid_columnconfigure(0, weight=1)
        placeholder.grid_rowconfigure(0, weight=1)

        tk.Label(
            placeholder,
            text=title,
            font=(FONTS["family"], 15, "bold"),
            fg=COLORS["text"],
            bg=COLORS["surface"],
        ).grid(row=0, column=0, pady=(0, 6))

        tk.Label(
            placeholder,
            text="Esta área será implementada na próxima etapa.",
            font=FONTS["subtitle"],
            fg=COLORS["muted"],
            bg=COLORS["surface"],
        ).grid(row=1, column=0, pady=(0, 0))

    def _record_scan_result(self, result: ScanResult) -> None:
        """Guarda o último resultado concluído para as próximas etapas."""
        self.scan_result = result
        self.scan_completed_at = datetime.now()
        if self.organization_view is not None:
            self.organization_view.set_scan_result(result)

    def _record_organization_outcome(self, outcome: OrganizationOutcome) -> None:
        """Guarda o resultado e o estado do relatório da organização."""
        if outcome.result is not None:
            self.organization_result = outcome.result
            self.organization_completed_at = datetime.now()
        self.organization_report_path = outcome.report_path
        self.organization_report_error = outcome.report_error
        self.organization_error = outcome.fatal_error
        if self._close_after_organization:
            self.root.after_idle(self.root.destroy)
