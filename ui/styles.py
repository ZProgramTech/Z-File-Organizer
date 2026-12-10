"""Estilos visuais compartilhados pela interface."""

APP_NAME = "Z | File Organizer"
WINDOW_MIN_WIDTH = 900
WINDOW_MIN_HEIGHT = 600
SIDEBAR_WIDTH = 232

COLORS = {
    "background": "#F7F7F8",
    "surface": "#FFFFFF",
    "sidebar": "#FFFFFF",
    "text": "#25252A",
    "muted": "#777780",
    "border": "#E9E9ED",
    "accent": "#C94B50",
    "accent_soft": "#FCEBEC",
    "sidebar_active": "#FCEBEC",
    "button_hover": "#B94046",
}

FONTS = {
    "family": "DejaVu Sans",
    "title": ("DejaVu Sans", 20, "bold"),
    "subtitle": ("DejaVu Sans", 10),
    "navigation": ("DejaVu Sans", 10),
    "brand": ("DejaVu Sans", 15, "bold"),
    "brand_subtitle": ("DejaVu Sans", 8),
}

NAVIGATION_ITEMS = (
    ("dashboard", "⌂", "Dashboard"),
    ("scan", "⌕", "Varredura"),
    ("organize", "▣", "Organização"),
    ("history", "◷", "Histórico"),
    ("about", "ⓘ", "Sobre"),
)

PAGE_CONTENT = {
    "dashboard": (
        "Dashboard",
        "Visão geral das atividades do organizador de arquivos.",
    ),
    "scan": (
        "Varredura",
        "Analise os arquivos da sua pasta pessoal antes de organizá-los.",
    ),
    "organize": (
        "Organização",
        "Revise os arquivos encontrados e prepare a cópia por categoria.",
    ),
    "history": (
        "Histórico",
        "Consulte os relatórios das execuções anteriores.",
    ),
    "about": (
        "Sobre",
        "Informações sobre o aplicativo.",
    ),
}
