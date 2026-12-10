"""Barra lateral fixa e navegação principal."""

import tkinter as tk
from collections.abc import Callable

from ui.styles import COLORS, FONTS, NAVIGATION_ITEMS


class Sidebar(tk.Frame):
    """Sidebar da aplicação com navegação entre as telas principais."""

    def __init__(
        self,
        master: tk.Misc,
        on_navigate: Callable[[str], None],
    ) -> None:
        super().__init__(master, bg=COLORS["sidebar"], width=232)
        self.on_navigate = on_navigate
        self.active_page: str | None = None
        self.navigation_buttons: dict[str, tk.Button] = {}

        self.grid_propagate(False)
        self._build_brand()
        self._build_navigation()
        self._build_footer()

    def _build_brand(self) -> None:
        brand_frame = tk.Frame(self, bg=COLORS["sidebar"])
        brand_frame.pack(fill="x", padx=22, pady=(28, 34))

        tk.Label(
            brand_frame,
            text="Z |",
            font=FONTS["brand"],
            fg=COLORS["accent"],
            bg=COLORS["sidebar"],
        ).pack(anchor="w")
        tk.Label(
            brand_frame,
            text="FILE ORGANIZER",
            font=FONTS["brand_subtitle"],
            fg=COLORS["muted"],
            bg=COLORS["sidebar"],
        ).pack(anchor="w", pady=(2, 0))

    def _build_navigation(self) -> None:
        navigation_frame = tk.Frame(self, bg=COLORS["sidebar"])
        navigation_frame.pack(fill="x", padx=12)

        for page_id, icon, label in NAVIGATION_ITEMS:
            button = tk.Button(
                navigation_frame,
                text=f"{icon}    {label}",
                command=lambda selected_page=page_id: self.on_navigate(selected_page),
                anchor="w",
                padx=14,
                pady=12,
                relief="flat",
                borderwidth=0,
                cursor="hand2",
                font=FONTS["navigation"],
                bg=COLORS["sidebar"],
                fg=COLORS["muted"],
                activebackground=COLORS["sidebar_active"],
                activeforeground=COLORS["accent"],
                highlightthickness=0,
            )
            button.pack(fill="x", pady=3)
            self.navigation_buttons[page_id] = button

    def _build_footer(self) -> None:
        footer = tk.Frame(self, bg=COLORS["sidebar"])
        footer.pack(side="bottom", fill="x", padx=22, pady=20)

        tk.Frame(footer, bg=COLORS["border"], height=1).pack(fill="x", pady=(0, 12))
        tk.Label(
            footer,
            text="Organização simples.\nSeus arquivos sempre preservados.",
            justify="left",
            font=(FONTS["family"], 8),
            fg=COLORS["muted"],
            bg=COLORS["sidebar"],
        ).pack(anchor="w")

    def set_active(self, page_id: str) -> None:
        """Atualiza o destaque visual da opção selecionada."""
        self.active_page = page_id
        for current_id, button in self.navigation_buttons.items():
            is_active = current_id == page_id
            button.configure(
                bg=COLORS["sidebar_active"] if is_active else COLORS["sidebar"],
                fg=COLORS["accent"] if is_active else COLORS["muted"],
                font=(FONTS["family"], 10, "bold" if is_active else "normal"),
            )

    def destroy(self) -> None:
        """Destrói a navegação e libera callbacks e referências aos botões."""
        super().destroy()
        self.on_navigate = None
        self.navigation_buttons.clear()
