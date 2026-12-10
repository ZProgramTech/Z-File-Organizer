"""Configuração central do projeto Z | File Organizer."""

from __future__ import annotations

from types import MappingProxyType
from typing import Final, Mapping


CATEGORIES: Final[tuple[str, ...]] = (
    "Imagens",
    "Vídeos",
    "Áudio",
    "PDF",
    "Documentos",
    "Planilhas",
    "Apresentações",
    "Compactados",
    "ISO",
    "Executáveis",
    "Outros",
    "Sem extensão",
)

_EXTENSION_GROUPS: Final[dict[str, tuple[str, ...]]] = {
    "Imagens": ("bmp", "gif", "heic", "jpeg", "jpg", "png", "svg", "tif", "tiff", "webp"),
    "Vídeos": ("3gp", "avi", "flv", "m4v", "mkv", "mov", "mp4", "mpeg", "mpg", "webm", "wmv"),
    "Áudio": ("aac", "flac", "m4a", "mp3", "ogg", "opus", "wav", "wma"),
    "PDF": ("pdf",),
    "Documentos": ("doc", "docx", "md", "odt", "rtf", "tex", "txt"),
    "Planilhas": ("csv", "ods", "tsv", "xls", "xlsx"),
    "Apresentações": ("odp", "ppt", "pptx"),
    "Compactados": ("7z", "bz2", "gz", "rar", "tar", "tgz", "xz", "zip"),
    "ISO": ("iso",),
    "Executáveis": ("appimage", "apk", "bin", "deb", "exe", "msi", "rpm", "sh"),
}

EXTENSION_CATEGORIES: Final[Mapping[str, str]] = MappingProxyType(
    {
        extension: category
        for category, extensions in _EXTENSION_GROUPS.items()
        for extension in extensions
    }
)

IGNORED_DIRECTORY_NAMES: Final[frozenset[str]] = frozenset(
    {".cache", ".config", ".local", ".git", "node_modules", "venv", ".venv", "Z_Organizados"}
)
