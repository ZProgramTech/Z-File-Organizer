"""Consulta os relatórios JSON de organizações anteriores."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import Any

from reporter import list_reports, read_report
from ui.styles import COLORS, FONTS


_RUN_COLUMN_LAYOUT = (
    ("date", "Data", 0.20, 42, "w"),
    ("time", "Horário", 0.40, 48, "w"),
    ("copied", "Copiados", 0.20, 48, "e"),
    ("failures", "Falhas", 0.20, 42, "e"),
)
_NARROW_LAYOUT_THRESHOLD = 760


class HistoryView(tk.Frame):
    """Lista execuções anteriores e carrega detalhes sob demanda."""

    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master, bg=COLORS["background"])
        self._entries: dict[str, tuple[Path, dict[str, Any]]] = {}
        self._destroyed = False
        self._narrow_layout: bool | None = None
        self._build_layout()
        self.refresh()

    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        columns = tk.Frame(self, bg=COLORS["background"])
        columns.grid(row=0, column=0, sticky="nsew")
        columns.grid_columnconfigure(0, weight=1, minsize=250)
        columns.grid_columnconfigure(1, weight=1, minsize=230)
        columns.grid_rowconfigure(0, weight=1)

        self.list_card = self._card(columns)
        self.list_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.list_card.grid_columnconfigure(0, weight=1)
        self.list_card.grid_rowconfigure(1, weight=1)
        heading = tk.Frame(self.list_card, bg=COLORS["surface"])
        heading.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        heading.grid_columnconfigure(0, weight=1)
        tk.Label(
            heading, text="Execuções", font=(FONTS["family"], 12, "bold"),
            fg=COLORS["text"], bg=COLORS["surface"],
        ).grid(row=0, column=0, sticky="w")
        self.refresh_button = tk.Button(
            heading, text="Atualizar", command=self.refresh, relief="flat", borderwidth=0,
            padx=9, pady=5, cursor="hand2", font=FONTS["subtitle"],
            bg=COLORS["accent_soft"], fg=COLORS["accent"],
            activebackground=COLORS["sidebar_active"], activeforeground=COLORS["accent"],
        )
        self.refresh_button.grid(row=0, column=1, sticky="e")

        list_frame = tk.Frame(self.list_card, bg=COLORS["surface"])
        list_frame.grid(row=1, column=0, sticky="nsew")
        list_frame.grid_columnconfigure(0, weight=1)
        list_frame.grid_rowconfigure(0, weight=1)
        self.runs = ttk.Treeview(
            list_frame,
            columns=("date", "time", "copied", "failures"),
            show="headings", selectmode="browse",
        )
        for name, title, _ratio, min_width, anchor in _RUN_COLUMN_LAYOUT:
            self.runs.heading(name, text=title)
            self.runs.column(name, width=min_width, minwidth=min_width, anchor=anchor, stretch=True)
        self.runs.bind("<Configure>", self._resize_run_columns, add="+")
        run_scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.runs.yview)
        self.runs.configure(yscrollcommand=run_scroll.set)
        self.runs.grid(row=0, column=0, sticky="nsew")
        run_scroll.grid(row=0, column=1, sticky="ns")
        self.runs.bind("<<TreeviewSelect>>", self._selection_changed)

        self.detail_card = self._card(columns)
        self.detail_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self.detail_card.grid_columnconfigure(0, weight=1)
        self.detail_card.grid_rowconfigure(1, weight=1)
        tk.Label(
            self.detail_card, text="Detalhes da execução", font=(FONTS["family"], 12, "bold"),
            fg=COLORS["text"], bg=COLORS["surface"],
        ).grid(row=0, column=0, sticky="w", pady=(0, 10))

        detail_frame = tk.Frame(self.detail_card, bg=COLORS["surface"])
        detail_frame.grid(row=1, column=0, sticky="nsew")
        detail_frame.grid_columnconfigure(0, weight=1)
        detail_frame.grid_rowconfigure(0, weight=1)
        self.details = tk.Text(
            detail_frame, width=1, height=1, wrap="word", state="disabled", relief="flat", borderwidth=0,
            padx=8, pady=8, font=FONTS["subtitle"], fg=COLORS["text"],
            bg=COLORS["surface"],
        )
        vertical = ttk.Scrollbar(detail_frame, orient="vertical", command=self.details.yview)
        self.details.configure(yscrollcommand=vertical.set)
        self.details.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")

        columns.bind("<Configure>", self._resize_layout, add="+")

        self.notice = tk.Label(
            self, text="", anchor="w", justify="left", wraplength=800,
            font=(FONTS["family"], 8), fg=COLORS["muted"], bg=COLORS["background"],
        )
        self.notice.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        self.notice.bind(
            "<Configure>",
            lambda event: event.widget.configure(wraplength=max(120, event.width - 8)),
        )

    @staticmethod
    def _card(master: tk.Misc) -> tk.Frame:
        return tk.Frame(
            master, bg=COLORS["surface"], highlightthickness=1,
            highlightbackground=COLORS["border"], padx=14, pady=12,
        )

    def refresh(self) -> None:
        """Atualiza os resumos e descarta o cache de detalhes anterior."""
        if self._destroyed:
            return
        for item in self.runs.get_children():
            self.runs.delete(item)
        self._entries.clear()
        self._set_details("Selecione uma execução para consultar os detalhes.")
        self.notice.configure(text="")
        try:
            paths = list_reports()
        except Exception:
            paths = []
            had_errors = True
        else:
            had_errors = False

        for index, path in enumerate(paths):
            try:
                report = read_report(path)
                execution = report["execution"]
                summary = report["summary"]
                compact = {
                    "date": execution["date"],
                    "start_time": execution["start_time"],
                    "end_time": execution["end_time"],
                    "files_copied": summary["files_copied"],
                    "failures": summary["failures"],
                }
            except Exception:
                had_errors = True
                continue
            item_id = f"run-{index}"
            self._entries[item_id] = (Path(path), compact)
            self.runs.insert(
                "", "end", iid=item_id,
                values=(compact["date"], self._time_text(compact), compact["files_copied"], compact["failures"]),
            )

        if not self._entries:
            message = "Ainda não há organizações registradas."
            if had_errors:
                message = "Nenhum relatório válido foi encontrado. Alguns arquivos não puderam ser lidos."
            self._set_details(message)
        elif had_errors:
            self.notice.configure(text="Alguns relatórios foram ignorados porque não puderam ser lidos.")

    @staticmethod
    def _time_text(execution: dict[str, Any]) -> str:
        start, end = execution.get("start_time"), execution.get("end_time")
        if start and end:
            return f"{start} – {end}"
        if start:
            return str(start)
        if end:
            return str(end)
        return "Não informado"

    def _resize_run_columns(self, event: tk.Event) -> None:
        """Dimensiona as quatro colunas para caber na largura disponível."""
        available = max(1, event.width - 2)
        widths = [
            max(min_width, int(available * ratio))
            for _name, _title, ratio, min_width, _anchor in _RUN_COLUMN_LAYOUT
        ]
        extra = max(0, available - sum(widths))
        widths[1] += extra
        for (name, _title, _ratio, _min_width, _anchor), width in zip(
            _RUN_COLUMN_LAYOUT, widths
        ):
            self.runs.column(name, width=width)

    def _resize_layout(self, event: tk.Event) -> None:
        """Empilha lista e detalhes quando falta largura para ler a tabela."""
        narrow = event.width < _NARROW_LAYOUT_THRESHOLD
        if narrow == self._narrow_layout:
            return
        self._narrow_layout = narrow
        columns = event.widget
        if narrow:
            columns.grid_columnconfigure(0, weight=1, minsize=0)
            columns.grid_columnconfigure(1, weight=0, minsize=0)
            columns.grid_rowconfigure(0, weight=2)
            columns.grid_rowconfigure(1, weight=3)
            self.list_card.grid_configure(row=0, column=0, padx=0, pady=(0, 8))
            self.detail_card.grid_configure(row=1, column=0, padx=0, pady=(8, 0))
        else:
            columns.grid_columnconfigure(0, weight=1, minsize=250)
            columns.grid_columnconfigure(1, weight=1, minsize=230)
            columns.grid_rowconfigure(0, weight=1)
            columns.grid_rowconfigure(1, weight=0)
            self.list_card.grid_configure(row=0, column=0, padx=(0, 8), pady=0)
            self.detail_card.grid_configure(row=0, column=1, padx=(8, 0), pady=0)

    def _selection_changed(self, _event: tk.Event | None = None) -> None:
        selection = self.runs.selection()
        if not selection:
            return
        entry = self._entries.get(selection[0])
        if entry is None:
            return
        path, compact = entry
        try:
            report = read_report(path)
        except Exception:
            self._set_details("Este relatório não pôde ser lido.")
            self.notice.configure(text="O relatório selecionado pode ter sido removido ou alterado.")
            return
        self.notice.configure(text="")
        self._set_details(self._format_details(report))

    def _format_details(self, report: dict[str, Any]) -> str:
        execution = report["execution"]
        summary = report["summary"]
        lines = [
            f"Data: {execution['date']}",
            f"Horário: {self._time_text(execution)}",
            f"Arquivos copiados: {summary['files_copied']}",
            f"Falhas: {summary['failures']}",
            "",
            "ARQUIVOS COPIADOS",
        ]
        copied = report.get("copied_files", [])
        if copied:
            for file in copied:
                lines.extend((f"Origem: {file['source_path']}", f"Destino: {file['destination_path']}", ""))
        else:
            lines.append("Nenhum arquivo copiado.")

        lines.extend(("", "FALHAS DE CÓPIA"))
        errors = report.get("errors", [])
        if errors:
            for error in errors:
                lines.append(f"Origem: {error['source_path']}")
                if error.get("destination_path"):
                    lines.append(f"Destino: {error['destination_path']}")
                lines.extend((f"Motivo: {error['message']}", ""))
        else:
            lines.append("Nenhuma falha de cópia.")

        lines.extend(("", "PROBLEMAS DE ACESSO NA VARREDURA"))
        issues = report.get("scan_issues", [])
        if issues:
            for issue in issues:
                lines.extend((f"Caminho: {issue['path']}", f"Motivo: {issue['message']}", ""))
        else:
            lines.append("Nenhum problema de acesso registrado.")
        return "\n".join(lines)

    def _set_details(self, text: str) -> None:
        safe_characters: list[str] = []
        index = 0
        while index < len(text):
            codepoint = ord(text[index])
            if 0xD800 <= codepoint <= 0xDBFF and index + 1 < len(text):
                next_codepoint = ord(text[index + 1])
                if 0xDC00 <= next_codepoint <= 0xDFFF:
                    scalar = 0x10000 + ((codepoint - 0xD800) << 10) + (next_codepoint - 0xDC00)
                    safe_characters.append(chr(scalar))
                    index += 2
                    continue
            if 0xD800 <= codepoint <= 0xDFFF:
                safe_characters.append(f"\\u{codepoint:04x}")
            else:
                safe_characters.append(text[index])
            index += 1

        fallback = "Não foi possível exibir os detalhes desta execução."
        try:
            self.details.configure(state="normal")
            try:
                self.details.delete("1.0", "end")
                self.details.insert("1.0", "".join(safe_characters))
                self.details.xview_moveto(0)
                self.details.yview_moveto(0)
            except (tk.TclError, UnicodeError):
                self.details.delete("1.0", "end")
                self.details.insert("1.0", fallback)
                self.details.xview_moveto(0)
                self.details.yview_moveto(0)
        except (tk.TclError, UnicodeError):
            # Tenta deixar uma mensagem útil mesmo se a primeira apresentação falhar.
            try:
                self.details.configure(state="normal")
                self.details.delete("1.0", "end")
                self.details.insert("1.0", fallback)
            except (tk.TclError, UnicodeError):
                pass
        finally:
            try:
                self.details.configure(state="disabled")
            except tk.TclError:
                pass

    def destroy(self) -> None:
        self._destroyed = True
        self._entries.clear()
        super().destroy()
