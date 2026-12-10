"""Tela de varredura e pré-visualização dos arquivos encontrados."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import ttk
from typing import Any

from scanner import ScanResult, ScannedFile, scan_directory
from ui.styles import COLORS, FONTS


_FILE_TABLE_COLUMNS = (
    ("name", 110, 0.38),
    ("category", 105, 0.08),
    ("extension", 70, 0.04),
    ("size", 80, 0.08),
    ("path", 220, 0.42),
)


def _resize_file_table(event: tk.Event) -> None:
    """Distribui a largura real da tabela entre os campos mais úteis."""
    table = event.widget
    available_width = max(0, event.width - 4)
    minimum_width = sum(minimum for _, minimum, _ in _FILE_TABLE_COLUMNS)
    if available_width <= minimum_width:
        return

    extra_width = available_width - minimum_width
    widths = {
        column: minimum + int(extra_width * weight)
        for column, minimum, weight in _FILE_TABLE_COLUMNS
    }
    # Absorve arredondamentos na coluna de caminho, a segunda mais importante.
    widths["path"] += available_width - sum(widths.values())
    for column, width in widths.items():
        table.column(column, width=width)


class ScanView(tk.Frame):
    """Executa o scanner em segundo plano e apresenta seu resultado."""

    _BATCH_SIZE = 200

    def __init__(
        self,
        master: tk.Misc,
        on_result: Callable[[ScanResult], None],
        initial_result: ScanResult | None = None,
        scan_function: Callable[[], ScanResult] | None = None,
    ) -> None:
        super().__init__(master, bg=COLORS["background"])
        self.on_result: Callable[[ScanResult], None] | None = on_result
        self.scan_function = scan_function or scan_directory
        self.result = initial_result
        self._messages: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._worker: threading.Thread | None = None
        self._scanning = False
        self._destroyed = False
        self._poll_after_id: str | None = None
        self._batch_after_id: str | None = None
        self._pending_files: tuple[ScannedFile, ...] = ()
        self._file_index = 0

        self._build_layout()
        if initial_result is None:
            self._show_initial_state()
        else:
            self._show_result(initial_result)

    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        intro = tk.Frame(
            self,
            bg=COLORS["surface"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            padx=20,
            pady=16,
        )
        intro.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        intro.grid_columnconfigure(0, weight=1)

        tk.Label(
            intro,
            text="Pasta analisada",
            font=(FONTS["family"], 11, "bold"),
            fg=COLORS["text"],
            bg=COLORS["surface"],
        ).grid(row=0, column=0, sticky="w")
        self.home_path_label = tk.Label(
            intro,
            text=str(Path.home()),
            font=FONTS["subtitle"],
            fg=COLORS["muted"],
            bg=COLORS["surface"],
            anchor="w",
            justify="left",
            wraplength=700,
        )
        self.home_path_label.grid(row=1, column=0, sticky="ew", pady=(5, 0))
        self.home_path_label.bind(
            "<Configure>",
            lambda event: event.widget.configure(wraplength=max(120, event.width - 8)),
        )

        controls = tk.Frame(self, bg=COLORS["background"])
        controls.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        controls.grid_columnconfigure(1, weight=1)
        self.start_button = tk.Button(
            controls,
            text="Iniciar varredura",
            command=self.start_scan,
            relief="flat",
            borderwidth=0,
            padx=16,
            pady=10,
            cursor="hand2",
            font=FONTS["subtitle"],
            bg=COLORS["accent"],
            fg=COLORS["surface"],
            activebackground=COLORS["button_hover"],
            activeforeground=COLORS["surface"],
        )
        self.start_button.grid(row=0, column=0, sticky="w")
        self.progress = ttk.Progressbar(controls, mode="indeterminate", length=150)
        self.progress.grid(row=0, column=1, sticky="e", padx=(16, 0))
        self.progress.grid_remove()
        self.status_label = tk.Label(
            self,
            text="",
            anchor="w",
            justify="left",
            wraplength=760,
            font=FONTS["subtitle"],
            fg=COLORS["muted"],
            bg=COLORS["background"],
        )
        self.status_label.grid(row=3, column=0, sticky="ew", pady=(8, 0))

        self.results_area = tk.Frame(self, bg=COLORS["background"])
        self.results_area.grid(row=2, column=0, sticky="nsew")
        self.results_area.grid_columnconfigure(0, weight=1)
        self.results_area.grid_rowconfigure(1, weight=1)

        self.summary_card = tk.Frame(
            self.results_area,
            bg=COLORS["surface"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            padx=16,
            pady=12,
        )
        self.summary_card.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        self.summary_card.grid_columnconfigure(0, weight=1)
        self.summary_label = tk.Label(
            self.summary_card,
            text="",
            justify="left",
            anchor="w",
            font=FONTS["subtitle"],
            fg=COLORS["text"],
            bg=COLORS["surface"],
        )
        self.summary_label.grid(row=0, column=0, sticky="ew")
        self.category_label = tk.Label(
            self.summary_card,
            text="",
            justify="left",
            anchor="w",
            wraplength=760,
            font=(FONTS["family"], 9),
            fg=COLORS["muted"],
            bg=COLORS["surface"],
        )
        self.category_label.grid(row=1, column=0, sticky="ew", pady=(7, 0))
        self.category_label.bind(
            "<Configure>",
            lambda event: event.widget.configure(wraplength=max(120, event.width - 12)),
        )

        table_card = tk.Frame(
            self.results_area,
            bg=COLORS["surface"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            padx=8,
            pady=8,
        )
        table_card.grid(row=1, column=0, sticky="nsew")
        table_card.grid_columnconfigure(0, weight=1)
        table_card.grid_rowconfigure(0, weight=1)
        columns = ("name", "category", "extension", "size", "path")
        self.files_table = ttk.Treeview(table_card, columns=columns, show="headings")
        column_titles = {
            "name": "Nome",
            "category": "Categoria",
            "extension": "Extensão",
            "size": "Tamanho",
            "path": "Caminho",
        }
        for column, width, _weight in _FILE_TABLE_COLUMNS:
            self.files_table.heading(column, text=column_titles[column])
            self.files_table.column(column, width=width, minwidth=width, stretch=False)
        self.files_table.bind("<Configure>", _resize_file_table, add="+")
        vertical = ttk.Scrollbar(table_card, orient="vertical", command=self.files_table.yview)
        horizontal = ttk.Scrollbar(table_card, orient="horizontal", command=self.files_table.xview)
        self.files_table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.files_table.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        self.results_area.grid_remove()

    def _show_initial_state(self) -> None:
        self.status_label.configure(
            text="Inicie uma varredura para consultar os arquivos da sua pasta pessoal."
        )

    def start_scan(self) -> None:
        """Inicia no máximo uma varredura e agenda a consulta da fila."""
        if self._scanning or self._destroyed:
            return
        self._scanning = True
        self.start_button.configure(state="disabled")
        self.status_label.configure(text="Varredura em andamento. Você pode continuar usando a janela.")
        self.progress.configure(mode="indeterminate", value=0)
        self.progress.grid()
        self.progress.start(12)
        self._worker = threading.Thread(
            target=ScanView._run_scan,
            args=(self.scan_function, self._messages),
            daemon=True,
            name="z-file-scan",
        )
        self._worker.start()
        self._schedule_poll()

    @staticmethod
    def _run_scan(
        scan_function: Callable[[], ScanResult],
        messages: queue.Queue[tuple[str, Any]],
    ) -> None:
        """Executa o scanner sem manter referência à tela ou a widgets Tk."""
        try:
            result = scan_function()
        except Exception as error:
            messages.put(("error", str(error)))
        else:
            messages.put(("result", result))

    def _schedule_poll(self) -> None:
        if not self._destroyed and self._poll_after_id is None:
            self._poll_after_id = self.after(50, self._poll_messages)

    def _poll_messages(self) -> None:
        self._poll_after_id = None
        if self._destroyed:
            return
        try:
            kind, payload = self._messages.get_nowait()
        except queue.Empty:
            if self._scanning:
                self._schedule_poll()
            return

        self._scanning = False
        self.progress.stop()
        self.start_button.configure(state="normal")
        if kind == "error":
            self.progress.grid_remove()
            self.start_button.configure(text="Tentar novamente")
            self.status_label.configure(
                text=f"Não foi possível concluir a varredura: {payload}"
            )
        else:
            self.progress.configure(mode="determinate", maximum=1, value=1)
            self.result = payload
            self.on_result(payload)
            self.start_button.configure(text="Iniciar nova varredura")
            self._show_result(payload)

        # Ignora eventual mensagem residual se uma função de scanner customizada
        # publicar incorretamente mais de um resultado para a mesma execução.
        while True:
            try:
                self._messages.get_nowait()
            except queue.Empty:
                break

    def _show_result(self, result: ScanResult) -> None:
        self.results_area.grid()
        self.summary_label.configure(
            text=(
                f"Arquivos encontrados: {len(result.files)}    ·    "
                f"Tamanho total: {self._format_size(result.total_size_bytes)}    ·    "
                f"Problemas de acesso: {len(result.issues)}"
            )
        )
        used_categories = [
            f"{category}: {count}"
            for category, count in result.category_counts.items()
            if count
        ]
        self.category_label.configure(
            text="Categorias: " + ("    ·    ".join(used_categories) if used_categories else "nenhuma")
        )
        self.status_label.configure(
            text=(
                "Varredura concluída."
                if result.files
                else "Varredura concluída; nenhum arquivo foi encontrado."
            )
        )
        self._pending_files = result.files
        self._file_index = 0
        self.files_table.delete(*self.files_table.get_children())
        self._load_file_batch()

    @staticmethod
    def _format_size(size_bytes: int) -> str:
        value = float(size_bytes)
        for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
            if value < 1024 or unit == "TiB":
                return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
            value /= 1024
        return f"{value:.1f} TiB"

    @staticmethod
    def _file_values(item: ScannedFile) -> tuple[str, str, str, str, str]:
        return (
            item.path.name,
            item.category,
            item.extension or "—",
            ScanView._format_size(item.size_bytes),
            str(item.path),
        )

    def _load_file_batch(self) -> None:
        self._batch_after_id = None
        if self._destroyed:
            return
        end = min(self._file_index + self._BATCH_SIZE, len(self._pending_files))
        for item in self._pending_files[self._file_index:end]:
            self.files_table.insert("", "end", values=self._file_values(item))
        self._file_index = end
        if self._file_index < len(self._pending_files):
            self._batch_after_id = self.after(1, self._load_file_batch)

    def destroy(self) -> None:
        """Cancela callbacks e desfaz referências que formam ciclos com widgets."""
        if self._destroyed:
            return
        self._destroyed = True
        was_scanning = self._scanning
        self._scanning = False
        if was_scanning:
            try:
                self.progress.stop()
            except tk.TclError:
                pass
        for callback_id in (self._poll_after_id, self._batch_after_id):
            if callback_id is not None:
                try:
                    self.after_cancel(callback_id)
                except tk.TclError:
                    pass
        self._poll_after_id = None
        self._batch_after_id = None
        super().destroy()
        self.on_result = None
        for name in (
            "home_path_label",
            "start_button",
            "progress",
            "status_label",
            "results_area",
            "summary_card",
            "summary_label",
            "category_label",
            "files_table",
        ):
            self.__dict__.pop(name, None)
