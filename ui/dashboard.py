"""Dashboard com resumo e atividades lidos dos relatórios salvos."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from typing import Any

from reporter import list_reports, read_report
from ui.styles import COLORS, FONTS


_LATEST_CARD_MIN_WIDTH = 250
_LOWER_CARD_GUTTER = 18
_LAYOUT_HYSTERESIS = 32


class Dashboard(tk.Frame):
    """Exibe os dados da execução mais recente e relatórios recentes."""

    def __init__(
        self,
        master: tk.Misc,
        on_navigate: Callable[[str], None],
    ) -> None:
        super().__init__(master, bg=COLORS["background"])
        self.on_navigate = on_navigate
        self.metric_values: dict[str, tk.Label] = {}
        self.activity_labels: list[tk.Label] = []
        self._narrow_layout = False
        self._build_layout()
        self._load_reports()

    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        metrics = tk.Frame(self, bg=COLORS["background"])
        metrics.grid(row=0, column=0, sticky="ew", pady=(0, 18))
        for column in range(3):
            metrics.grid_columnconfigure(column, weight=1, uniform="metric")

        for column, (key, title) in enumerate(
            (("files_found", "Encontrados"), ("files_copied", "Copiados"), ("failures", "Falhas"))
        ):
            card = self._card(metrics)
            card.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 8, 8 if column < 2 else 0))
            tk.Label(
                card,
                text=title,
                font=FONTS["subtitle"],
                fg=COLORS["muted"],
                bg=COLORS["surface"],
            ).pack(anchor="w")
            value = tk.Label(
                card,
                text="—",
                font=(FONTS["family"], 24, "bold"),
                fg=COLORS["accent"] if key == "failures" else COLORS["text"],
                bg=COLORS["surface"],
            )
            value.pack(anchor="w", pady=(8, 0))
            self.metric_values[key] = value

        lower = tk.Frame(self, bg=COLORS["background"])
        lower.grid(row=1, column=0, sticky="nsew")
        lower.grid_columnconfigure(0, weight=1, uniform="lower")
        lower.grid_columnconfigure(1, weight=2, uniform="lower")
        lower.grid_rowconfigure(0, weight=1)
        lower.bind("<Configure>", self._resize_lower_cards)

        self.latest_card = self._card(lower)
        self.latest_card.grid(row=0, column=0, sticky="nsew", padx=(0, 9))
        tk.Label(
            self.latest_card,
            text="Última execução",
            font=(FONTS["family"], 12, "bold"),
            fg=COLORS["text"],
            bg=COLORS["surface"],
        ).pack(anchor="w", pady=(0, 14))
        self.latest_details = tk.Label(
            self.latest_card,
            text="",
            justify="left",
            anchor="nw",
            wraplength=240,
            font=FONTS["subtitle"],
            fg=COLORS["muted"],
            bg=COLORS["surface"],
        )
        self.latest_details.pack(fill="x", anchor="nw")
        self.latest_details.bind(
            "<Configure>",
            lambda event: event.widget.configure(wraplength=max(100, event.width - 12)),
        )

        actions = tk.Frame(self.latest_card, bg=COLORS["surface"])
        actions.pack(fill="x", pady=(18, 0))
        self.scan_button = tk.Button(
            actions,
            text="Nova varredura",
            command=lambda: self.on_navigate("scan"),
            relief="flat",
            borderwidth=0,
            padx=12,
            pady=9,
            cursor="hand2",
            font=FONTS["subtitle"],
            bg=COLORS["accent"],
            fg=COLORS["surface"],
            activebackground=COLORS["button_hover"],
            activeforeground=COLORS["surface"],
        )
        self.scan_button.pack(fill="x", pady=(0, 7))
        self.history_button = tk.Button(
            actions,
            text="Histórico",
            command=lambda: self.on_navigate("history"),
            relief="flat",
            borderwidth=0,
            padx=12,
            pady=9,
            cursor="hand2",
            font=FONTS["subtitle"],
            bg=COLORS["accent_soft"],
            fg=COLORS["accent"],
            activebackground=COLORS["sidebar_active"],
            activeforeground=COLORS["accent"],
        )
        self.history_button.pack(fill="x")

        recent_card = self._card(lower)
        recent_card.grid(row=0, column=1, sticky="nsew", padx=(9, 0))
        tk.Label(
            recent_card,
            text="Atividades recentes",
            font=(FONTS["family"], 12, "bold"),
            fg=COLORS["text"],
            bg=COLORS["surface"],
        ).pack(anchor="w", pady=(0, 12))
        self.recent_list = tk.Frame(recent_card, bg=COLORS["surface"])
        self.recent_list.pack(fill="both", expand=True)
        self.recent_list.bind("<Configure>", self._resize_activity_labels)
        self.notice = tk.Label(
            self,
            text="",
            anchor="w",
            font=(FONTS["family"], 8),
            fg=COLORS["muted"],
            bg=COLORS["background"],
        )
        self.notice.grid(row=2, column=0, sticky="ew", pady=(8, 0))

    @staticmethod
    def _card(master: tk.Misc) -> tk.Frame:
        return tk.Frame(
            master,
            bg=COLORS["surface"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            padx=18,
            pady=16,
        )

    def _resize_lower_cards(self, event: tk.Event) -> None:
        """Aumenta o espaço da última execução em janelas estreitas."""
        wide_threshold = 3 * (_LATEST_CARD_MIN_WIDTH + _LOWER_CARD_GUTTER)
        if self._narrow_layout:
            if event.width > wide_threshold + _LAYOUT_HYSTERESIS:
                self._narrow_layout = False
        elif event.width < wide_threshold:
            self._narrow_layout = True

        lower = event.widget
        lower.grid_columnconfigure(0, weight=2 if self._narrow_layout else 1)
        lower.grid_columnconfigure(1, weight=3 if self._narrow_layout else 2)

    @staticmethod
    def _time_text(execution: dict[str, Any]) -> str:
        start = execution.get("start_time")
        end = execution.get("end_time")
        if start and end:
            return f"{start} – {end}"
        if start:
            return str(start)
        if end:
            return str(end)
        return "Horário não informado"

    @staticmethod
    def _duration_text(value: Any) -> str:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return f"{value:g} s"
        return "Duração não informada"

    def _load_reports(self) -> None:
        valid_reports: list[tuple[Path, dict[str, Any]]] = []
        had_errors = False
        try:
            report_paths = list_reports()
        except Exception:
            report_paths = []
            had_errors = True

        for report_path in report_paths:
            try:
                report = read_report(report_path)
                valid_reports.append((report_path, report))
            except Exception:
                had_errors = True

        if not valid_reports:
            self.latest_details.configure(text="Ainda não há execuções registradas.\nInicie uma varredura para começar.")
            empty = tk.Label(
                self.recent_list,
                text="Nenhuma execução registrada.",
                justify="left",
                anchor="nw",
                wraplength=360,
                font=FONTS["subtitle"],
                fg=COLORS["muted"],
                bg=COLORS["surface"],
            )
            empty.pack(fill="x", anchor="nw", pady=8)
            empty.bind(
                "<Configure>",
                lambda event: event.widget.configure(wraplength=max(100, event.width - 16)),
            )
            if had_errors:
                self.notice.configure(text="Alguns relatórios não puderam ser lidos.")
            return

        latest = valid_reports[0][1]
        execution = latest["execution"]
        summary = latest["summary"]
        for key in self.metric_values:
            self.metric_values[key].configure(text=str(summary[key]))

        self.latest_details.configure(
            text=(
                f"Data: {execution['date']}\n"
                f"Horário: {self._time_text(execution)}\n"
                f"Duração: {self._duration_text(execution.get('duration_seconds'))}"
            )
        )

        for _, report in valid_reports[:5]:
            activity_execution = report["execution"]
            activity_summary = report["summary"]
            label = tk.Label(
                self.recent_list,
                text=(
                    f"{activity_execution['date']} · {self._time_text(activity_execution)}\n"
                    f"Encontrados {activity_summary['files_found']}   ·   "
                    f"Copiados {activity_summary['files_copied']}   ·   "
                    f"Falhas {activity_summary['failures']}"
                ),
                justify="left",
                anchor="w",
                wraplength=520,
                font=FONTS["subtitle"],
                fg=COLORS["text"],
                bg=COLORS["surface"],
                padx=10,
                pady=9,
            )
            label.pack(fill="x", pady=3)
            label.bind(
                "<Configure>",
                lambda event: event.widget.configure(wraplength=max(100, event.width - 16)),
            )
            self.activity_labels.append(label)

        if had_errors:
            self.notice.configure(text="Alguns relatórios foram ignorados porque não puderam ser lidos.")

    def _resize_activity_labels(self, event: tk.Event) -> None:
        wraplength = max(100, event.width - 16)
        for label in self.activity_labels:
            label.configure(wraplength=wraplength)

    def destroy(self) -> None:
        """Destrói a tela e libera referências Python a widgets já destruídos."""
        super().destroy()
        self.on_navigate = None
        self.metric_values.clear()
        self.activity_labels.clear()
        for name in (
            "latest_card",
            "latest_details",
            "scan_button",
            "history_button",
            "recent_list",
            "notice",
        ):
            self.__dict__.pop(name, None)
