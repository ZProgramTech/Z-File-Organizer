"""Revisão e execução assíncrona da organização dos arquivos varridos."""

from __future__ import annotations

import queue
import threading
import time
import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any

from organizer import OrganizationResult, get_destination_path, organize_files
from reporter import Report, generate_report, save_report
from scanner import ScanResult, ScannedFile
from ui.scan_view import ScanView, _FILE_TABLE_COLUMNS, _resize_file_table
from ui.styles import COLORS, FONTS


@dataclass(frozen=True)
class OrganizationOutcome:
    """Resultado terminal enviado do worker para a thread Tk principal."""

    result: OrganizationResult | None
    report_path: Path | None
    report_error: str | None
    fatal_error: str | None


class OrganizationView(tk.Frame):
    """Apresenta a revisão e executa uma organização por resultado de scan."""

    _BATCH_SIZE = 200

    def __init__(
        self,
        master: tk.Misc,
        scan_result: ScanResult | None,
        on_complete: Callable[[OrganizationOutcome], None],
        destination_root: Path | None = None,
        reports_directory: Path | None = None,
    ) -> None:
        super().__init__(master, bg=COLORS["background"])
        self.scan_result = scan_result
        self.on_complete: Callable[[OrganizationOutcome], None] | None = on_complete
        self.destination_root = get_destination_path(destination_root)
        self.destination_display = (
            "~/Z_Organizados" if destination_root is None else str(self.destination_root)
        )
        self.reports_directory = reports_directory
        self.organization_result: OrganizationResult | None = None
        self.report_path: Path | None = None
        self.report_error: str | None = None
        self.fatal_error: str | None = None

        # Um progresso consolidado mais a mensagem terminal também cabem se a tela for destruída.
        self._messages: queue.Queue[tuple[str, Any]] = queue.Queue(maxsize=2)
        self._worker: threading.Thread | None = None
        self._organizing = False
        self._destroyed = False
        self._attempted_scan_result: ScanResult | None = None
        self._pending_outcome: OrganizationOutcome | None = None
        self._poll_after_id: str | None = None
        self._batch_after_id: str | None = None
        self._pending_files: tuple[ScannedFile, ...] = ()
        self._file_index = 0
        self._preview_loaded = True

        self._build_layout()
        self._render_scan_result()

    @property
    def is_organizing(self) -> bool:
        return self._organizing

    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        summary_card = tk.Frame(
            self,
            bg=COLORS["surface"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            padx=18,
            pady=14,
        )
        summary_card.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        summary_card.grid_columnconfigure(0, weight=1)
        tk.Label(
            summary_card,
            text="Destino da organização",
            font=(FONTS["family"], 11, "bold"),
            fg=COLORS["text"],
            bg=COLORS["surface"],
        ).grid(row=0, column=0, sticky="w")
        self.destination_label = tk.Label(
            summary_card,
            text=self.destination_display,
            anchor="w",
            justify="left",
            wraplength=760,
            font=FONTS["subtitle"],
            fg=COLORS["muted"],
            bg=COLORS["surface"],
        )
        self.destination_label.grid(row=1, column=0, sticky="ew", pady=(4, 10))
        self.destination_label.bind(
            "<Configure>",
            lambda event: event.widget.configure(wraplength=max(120, event.width - 8)),
        )
        self.summary_label = tk.Label(
            summary_card,
            text="",
            anchor="w",
            justify="left",
            wraplength=760,
            font=FONTS["subtitle"],
            fg=COLORS["text"],
            bg=COLORS["surface"],
        )
        self.summary_label.grid(row=2, column=0, sticky="ew")
        self.summary_label.bind(
            "<Configure>",
            lambda event: event.widget.configure(wraplength=max(120, event.width - 8)),
        )
        self.category_label = tk.Label(
            summary_card,
            text="",
            anchor="w",
            justify="left",
            wraplength=760,
            font=(FONTS["family"], 9),
            fg=COLORS["muted"],
            bg=COLORS["surface"],
        )
        self.category_label.grid(row=3, column=0, sticky="ew", pady=(5, 0))
        self.category_label.bind(
            "<Configure>",
            lambda event: event.widget.configure(wraplength=max(120, event.width - 8)),
        )

        self.issues_card = tk.Frame(
            self,
            bg=COLORS["surface"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            padx=12,
            pady=8,
        )
        self.issues_card.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        self.issues_card.grid_columnconfigure(0, weight=1)
        tk.Label(
            self.issues_card,
            text="Problemas encontrados durante a varredura",
            anchor="w",
            font=(FONTS["family"], 9, "bold"),
            fg=COLORS["text"],
            bg=COLORS["surface"],
        ).grid(row=0, column=0, sticky="ew", pady=(0, 4))
        self.issues_text = tk.Text(
            self.issues_card,
            height=3,
            wrap="word",
            state="disabled",
            font=(FONTS["family"], 9),
            fg=COLORS["muted"],
            bg=COLORS["surface"],
            relief="flat",
            highlightthickness=0,
        )
        self.issues_text.grid(row=1, column=0, sticky="ew")
        self.issues_scrollbar = ttk.Scrollbar(
            self.issues_card,
            orient="vertical",
            command=self.issues_text.yview,
        )
        self.issues_scrollbar.grid(row=1, column=1, sticky="ns")
        self.issues_text.configure(yscrollcommand=self.issues_scrollbar.set)

        table_card = tk.Frame(
            self,
            bg=COLORS["surface"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            padx=8,
            pady=8,
        )
        table_card.grid(row=2, column=0, sticky="nsew", pady=(0, 10))
        table_card.grid_columnconfigure(0, weight=1)
        table_card.grid_rowconfigure(0, weight=1)
        columns = ("name", "category", "extension", "size", "path")
        self.files_table = ttk.Treeview(table_card, columns=columns, show="headings")
        for column, width, _weight in _FILE_TABLE_COLUMNS:
            title = "Origem" if column == "path" else {
                "name": "Nome",
                "category": "Categoria",
                "extension": "Extensão",
                "size": "Tamanho",
            }[column]
            self.files_table.heading(column, text=title)
            self.files_table.column(column, width=width, minwidth=width, stretch=False)
        self.files_table.bind("<Configure>", _resize_file_table, add="+")
        vertical = ttk.Scrollbar(table_card, orient="vertical", command=self.files_table.yview)
        horizontal = ttk.Scrollbar(table_card, orient="horizontal", command=self.files_table.xview)
        self.files_table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.files_table.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")

        controls = tk.Frame(self, bg=COLORS["background"])
        controls.grid(row=3, column=0, sticky="ew")
        controls.grid_columnconfigure(1, weight=1)
        self.start_button = tk.Button(
            controls,
            text="Confirmar e organizar",
            command=self.start_organization,
            relief="flat",
            borderwidth=0,
            padx=16,
            pady=9,
            cursor="hand2",
            font=FONTS["subtitle"],
            bg=COLORS["accent"],
            fg=COLORS["surface"],
            activebackground=COLORS["button_hover"],
            activeforeground=COLORS["surface"],
        )
        self.start_button.grid(row=0, column=0, sticky="w")
        self.progress = ttk.Progressbar(controls, mode="determinate", length=180, maximum=1)
        self.progress.grid(row=0, column=1, sticky="e", padx=(16, 0))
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
        self.status_label.grid(row=4, column=0, sticky="ew", pady=(7, 0))
        self.status_label.bind(
            "<Configure>",
            lambda event: event.widget.configure(wraplength=max(120, event.width - 8)),
        )

    def set_scan_result(self, scan_result: ScanResult | None) -> None:
        """Atualiza a revisão sem trocar o snapshot usado por um worker ativo."""
        if self._organizing:
            return
        if scan_result is self.scan_result:
            return
        self.scan_result = scan_result
        self._attempted_scan_result = None
        self._pending_outcome = None
        self.organization_result = None
        self.report_path = None
        self.report_error = None
        self.fatal_error = None
        self._render_scan_result()

    def _render_scan_result(self) -> None:
        if self._batch_after_id is not None:
            try:
                self.after_cancel(self._batch_after_id)
            except tk.TclError:
                pass
            self._batch_after_id = None
        self.files_table.delete(*self.files_table.get_children())
        self._pending_files = ()
        self._file_index = 0
        self._preview_loaded = False
        self.progress.configure(maximum=1, value=0)
        self._set_issues_text("")
        result = self.scan_result
        if result is None:
            self.summary_label.configure(text="Nenhuma varredura concluída.")
            self.category_label.configure(text="")
            self._preview_loaded = True
            self.issues_card.grid_remove()
            self._update_start_state()
            return

        self.summary_label.configure(
            text=(
                f"Arquivos encontrados: {len(result.files)}    ·    "
                f"Tamanho total: {ScanView._format_size(result.total_size_bytes)}    ·    "
                f"Problemas de acesso: {len(result.issues)}"
            )
        )
        categories = [
            f"{category}: {count}"
            for category, count in result.category_counts.items()
            if count
        ]
        self.category_label.configure(
            text="Categorias: " + ("    ·    ".join(categories) if categories else "nenhuma")
        )
        if result.issues:
            self._set_issues_text(
                "\n".join(f"{issue.path}: {issue.message}" for issue in result.issues)
            )
            self.issues_card.grid()
        else:
            self.issues_card.grid_remove()
        self._pending_files = result.files
        self._load_file_batch()
        self._update_start_state()

    def _set_issues_text(self, text: str) -> None:
        self.issues_text.configure(state="normal")
        self.issues_text.delete("1.0", "end")
        if text:
            self.issues_text.insert("1.0", text)
        self.issues_text.configure(state="disabled")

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
        else:
            self._preview_loaded = True
            self._update_start_state()

    def _update_start_state(self) -> None:
        result = self.scan_result
        if result is None:
            self.status_label.configure(text="Faça uma varredura antes de organizar arquivos.")
            self.start_button.configure(state="disabled", text="Aguardando varredura")
        elif not result.files:
            self.status_label.configure(text="Nenhum arquivo foi encontrado; não há nada para organizar.")
            self.start_button.configure(state="disabled", text="Nenhum arquivo para organizar")
        elif self._attempted_scan_result is result:
            self.status_label.configure(
                text="Esta varredura já foi usada. Faça uma nova varredura para organizar novamente."
            )
            self.start_button.configure(state="disabled", text="Nova varredura necessária")
        elif not self._preview_loaded:
            self.status_label.configure(text="Carregando a lista completa para revisão…")
            self.start_button.configure(state="disabled", text="Carregando arquivos")
        else:
            self.status_label.configure(text="Revise os arquivos e confirme para iniciar a cópia.")
            self.start_button.configure(state="normal", text="Confirmar e organizar")

    @staticmethod
    def _format_size(size_bytes: int) -> str:
        return ScanView._format_size(size_bytes)

    @staticmethod
    def _file_values(item: ScannedFile) -> tuple[str, str, str, str, str]:
        return (
            item.path.name,
            item.category,
            item.extension or "—",
            OrganizationView._format_size(item.size_bytes),
            str(item.path),
        )

    def start_organization(self) -> None:
        """Confirma e inicia uma única operação para a varredura atual."""
        result = self.scan_result
        if (
            self._destroyed
            or self._organizing
            or result is None
            or not result.files
            or not self._preview_loaded
            or self._attempted_scan_result is result
        ):
            return
        confirmed = messagebox.askyesno(
            "Confirmar organização",
            f"Copiar {len(result.files)} arquivos para:\n{self.destination_display}?",
            parent=self.winfo_toplevel(),
            default=messagebox.NO,
        )
        if not confirmed:
            return

        self._attempted_scan_result = result
        self._organizing = True
        self._pending_outcome = None
        self._messages = queue.Queue(maxsize=2)
        total = len(result.files)
        self.progress.configure(maximum=total, value=0)
        self.start_button.configure(state="disabled", text="Organização em andamento")
        self.status_label.configure(text=f"Organizando 0 de {total} arquivos…")
        self._worker = threading.Thread(
            target=OrganizationView._run_organization,
            args=(result, self.destination_root, self.reports_directory, self._messages),
            daemon=False,
            name="z-file-organization",
        )
        self._worker.start()
        self._schedule_poll()

    @staticmethod
    def _publish_progress(
        messages: queue.Queue[tuple[str, Any]],
        processed: int,
        total: int,
        path: Path | None,
    ) -> None:
        """Coalesce progresso na fila sem acessar Tk nem bloquear o worker."""
        event = ("progress", (processed, total, str(path) if path is not None else None))
        try:
            previous = messages.get_nowait()
        except queue.Empty:
            previous = None
        if previous is not None and previous[0] != "progress":
            try:
                messages.put_nowait(previous)
            except queue.Full:
                pass
            return
        try:
            messages.put_nowait(event)
        except queue.Full:
            # A thread principal consumiu o item antes desta nova publicação.
            pass

    @staticmethod
    def _run_organization(
        scan_result: ScanResult,
        destination_root: Path,
        reports_directory: Path | None,
        messages: queue.Queue[tuple[str, Any]],
    ) -> None:
        """Executa cópia e relatório sem reter a tela ou widgets Tk."""
        started_at = datetime.now()
        started_clock = time.monotonic()

        try:
            result = organize_files(
                scan_result,
                destination_root,
                lambda processed, total, path: OrganizationView._publish_progress(
                    messages, processed, total, path
                ),
            )
        except Exception as error:
            messages.put(
                ("done", OrganizationOutcome(None, None, None, str(error)))
            )
            return

        ended_at = datetime.now()
        duration = max(0.0, time.monotonic() - started_clock)
        try:
            report: Report = generate_report(
                scan_result,
                result,
                duration,
                start_time=started_at,
                end_time=ended_at,
                execution_date=started_at.date(),
            )
        except Exception as error:
            outcome = OrganizationOutcome(result, None, f"Não foi possível gerar o relatório: {error}", None)
        else:
            try:
                report_path = save_report(report, reports_directory)
            except Exception as error:
                outcome = OrganizationOutcome(
                    result,
                    None,
                    f"Não foi possível salvar o relatório: {error}",
                    None,
                )
            else:
                outcome = OrganizationOutcome(result, report_path, None, None)
        messages.put(("done", outcome))

    def _schedule_poll(self, delay_ms: int = 50) -> None:
        if not self._destroyed and self._poll_after_id is None:
            self._poll_after_id = self.after(delay_ms, self._poll_messages)

    def _poll_messages(self) -> None:
        self._poll_after_id = None
        if self._destroyed:
            return
        if self._pending_outcome is not None:
            if self._worker is not None and self._worker.is_alive():
                self._schedule_poll(10)
                return
            self._finish_organization(self._pending_outcome)
            return
        try:
            kind, payload = self._messages.get_nowait()
        except queue.Empty:
            if self._organizing:
                self._schedule_poll()
            return

        if kind == "progress":
            self._display_progress(*payload)
            self._schedule_poll()
        else:
            self._pending_outcome = payload
            self._schedule_poll(10)

    def _display_progress(self, processed: int, total: int, path: str | None) -> None:
        self.progress.configure(maximum=max(total, 1), value=processed)
        filename = Path(path).name if path else ""
        suffix = f" — {filename}" if filename else ""
        self.status_label.configure(text=f"Organizando {processed} de {total} arquivos{suffix}")

    def _finish_organization(self, outcome: OrganizationOutcome) -> None:
        self._pending_outcome = None
        self._organizing = False
        self.progress.stop()
        self.organization_result = outcome.result
        self.report_path = outcome.report_path
        self.report_error = outcome.report_error
        self.fatal_error = outcome.fatal_error

        if outcome.fatal_error is not None:
            self.summary_label.configure(text="A organização não foi concluída.")
            self.status_label.configure(
                text=(
                    f"Falha operacional: {outcome.fatal_error}\n"
                    "A operação pode ter realizado cópias parciais; não foi gerado relatório. "
                    "Faça uma nova varredura antes de tentar novamente."
                )
            )
        else:
            assert outcome.result is not None
            result = outcome.result
            self.summary_label.configure(
                text=(
                    f"Copiados: {result.copied_count}    ·    "
                    f"Falhas: {result.failure_count}    ·    "
                    f"Volume copiado: {self._format_size(result.total_size_bytes)}"
                )
            )
            report_status = (
                f"Relatório: {outcome.report_path}"
                if outcome.report_path is not None
                else f"Falha no relatório: {outcome.report_error}"
            )
            self.status_label.configure(
                text=f"Organização concluída. Destino: {result.destination_root}\n{report_status}"
            )
        self.start_button.configure(state="disabled", text="Nova varredura necessária")
        if self.on_complete is not None:
            self.on_complete(outcome)

    def destroy(self) -> None:
        """Cancela callbacks da tela e libera referências aos widgets."""
        if self._destroyed:
            return
        self._destroyed = True
        for callback_id in (self._poll_after_id, self._batch_after_id):
            if callback_id is not None:
                try:
                    self.after_cancel(callback_id)
                except tk.TclError:
                    pass
        self._poll_after_id = None
        self._batch_after_id = None
        super().destroy()
        self.on_complete = None
        for name in (
            "destination_label",
            "summary_label",
            "category_label",
            "issues_card",
            "issues_text",
            "issues_scrollbar",
            "files_table",
            "start_button",
            "progress",
            "status_label",
        ):
            self.__dict__.pop(name, None)
