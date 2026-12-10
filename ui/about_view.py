"""Tela com informações sobre o aplicativo."""

import tkinter as tk

from ui.styles import COLORS, FONTS
from version import __version__


class AboutView(tk.Frame):
    """Apresenta a identidade, a versão e as tecnologias do aplicativo."""

    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master, bg=COLORS["background"])
        self._build_layout()

    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        card = tk.Frame(
            self,
            bg=COLORS["surface"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            padx=40,
            pady=36,
        )
        card.grid(row=0, column=0, sticky="", padx=12, pady=12)
        card.grid_columnconfigure(0, weight=1)

        self.app_name_label = tk.Label(
            card,
            text="Z | File Organizer",
            font=(FONTS["family"], 18, "bold"),
            fg=COLORS["text"],
            bg=COLORS["surface"],
        )
        self.app_name_label.grid(row=1, column=0)

        self.version_label = tk.Label(
            card,
            text=f"Versão {__version__}",
            font=FONTS["subtitle"],
            fg=COLORS["accent"],
            bg=COLORS["accent_soft"],
            padx=12,
            pady=6,
        )
        self.version_label.grid(row=2, column=0, pady=(14, 20))

        self.description_label = tk.Label(
            card,
            text="Analisa e organiza arquivos por categoria, preservando os originais.",
            font=FONTS["subtitle"],
            fg=COLORS["muted"],
            bg=COLORS["surface"],
            justify="center",
            wraplength=420,
        )
        self.description_label.grid(row=3, column=0, pady=(0, 24))

        tk.Frame(card, bg=COLORS["border"], height=1).grid(
            row=4, column=0, sticky="ew", pady=(0, 20)
        )

        tk.Label(
            card,
            text="Tecnologias",
            font=(FONTS["family"], 11, "bold"),
            fg=COLORS["text"],
            bg=COLORS["surface"],
        ).grid(row=5, column=0, pady=(0, 8))

        self.technologies_label = tk.Label(
            card,
            text="Python 3.12  ·  Tkinter",
            font=FONTS["subtitle"],
            fg=COLORS["muted"],
            bg=COLORS["surface"],
        )
        self.technologies_label.grid(row=6, column=0)
