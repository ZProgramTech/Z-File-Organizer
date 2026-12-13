"""Varredura segura de arquivos e classificação por extensão."""

from __future__ import annotations

import stat
from dataclasses import dataclass
from pathlib import Path

from config import CATEGORIES, EXTENSION_CATEGORIES, IGNORED_DIRECTORY_NAMES


@dataclass(frozen=True)
class ScannedFile:
    """Metadados de um arquivo encontrado, sem ler seu conteúdo."""

    path: Path
    extension: str | None
    category: str
    size_bytes: int


@dataclass(frozen=True)
class ScanIssue:
    """Erro de acesso encontrado durante a varredura."""

    path: Path
    message: str


@dataclass(frozen=True)
class ScanResult:
    """Resultado estruturado de uma varredura."""

    root: Path
    files: tuple[ScannedFile, ...]
    category_counts: dict[str, int]
    total_size_bytes: int
    unknown_extensions: tuple[str, ...]
    issues: tuple[ScanIssue, ...]

    @property
    def no_extension_files(self) -> tuple[ScannedFile, ...]:
        """Retorna os arquivos encontrados sem extensão."""
        return tuple(file for file in self.files if file.extension is None)


def identify_extension(path: Path) -> str | None:
    """Retorna a extensão normalizada, ou None quando não houver extensão."""
    suffix = path.suffix
    return suffix[1:].lower() if suffix else None


def classify_extension(extension: str | None) -> str:
    """Classifica uma extensão; valores não reconhecidos ficam em Outros."""
    if extension is None or not extension:
        return "Sem extensão"
    return EXTENSION_CATEGORIES.get(extension.lower().lstrip("."), "Outros")


def _is_hidden(path: Path, file_attributes: int = 0) -> bool:
    """Identifica nomes ocultos no Unix e FILE_ATTRIBUTE_HIDDEN no Windows.

    ``file_attributes`` vem do mesmo resultado ``stat`` usado pela varredura;
    assim, a função não precisa fazer chamadas adicionais ao sistema.
    """
    hidden_attribute = getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 0x2)
    return path.name.startswith(".") or bool(file_attributes & hidden_attribute)


def scan_directory(root: Path | None = None) -> ScanResult:
    """Varre recursivamente um diretório, usando HOME quando omitido.

    Links simbólicos, arquivos ocultos e diretórios técnicos são ignorados.
    Erros pontuais de acesso são registrados em ``issues`` e não interrompem
    a leitura das demais pastas. Nenhum conteúdo de arquivo é aberto.
    """
    scan_root = (root if root is not None else Path.home()).expanduser().absolute()
    found: list[ScannedFile] = []
    issues: list[ScanIssue] = []
    counts = {category: 0 for category in CATEGORIES}
    extensions_seen: set[str] = set()
    visited_paths: set[Path] = set()

    try:
        root_info = scan_root.stat(follow_symlinks=False)
        if stat.S_ISLNK(root_info.st_mode):
            issues.append(ScanIssue(scan_root, "Diretório raiz é link simbólico; ignorado."))
            return _build_result(scan_root, found, counts, extensions_seen, issues)
        if scan_root.is_junction():
            issues.append(ScanIssue(scan_root, "Diretório raiz é junction; ignorado."))
            return _build_result(scan_root, found, counts, extensions_seen, issues)
        if not stat.S_ISDIR(root_info.st_mode):
            issues.append(ScanIssue(scan_root, "Diretório raiz inexistente ou inacessível."))
            return _build_result(scan_root, found, counts, extensions_seen, issues)
    except OSError as error:
        issues.append(ScanIssue(scan_root, str(error)))
        return _build_result(scan_root, found, counts, extensions_seen, issues)

    pending = [scan_root]
    while pending:
        directory = pending.pop()
        try:
            children = sorted(directory.iterdir(), key=lambda item: item.name.casefold(), reverse=True)
        except OSError as error:
            issues.append(ScanIssue(directory, str(error)))
            continue

        for child in children:
            if child.name.startswith("."):
                continue
            try:
                info = child.stat(follow_symlinks=False)
                if stat.S_ISLNK(info.st_mode):
                    continue
                if child.is_junction():
                    continue
                if _is_hidden(child, getattr(info, "st_file_attributes", 0)):
                    continue
                if stat.S_ISDIR(info.st_mode):
                    if child.name in IGNORED_DIRECTORY_NAMES:
                        continue
                    pending.append(child)
                    continue
                if not stat.S_ISREG(info.st_mode):
                    continue
                identity = child.absolute()
                if identity in visited_paths:
                    continue
                visited_paths.add(identity)
                extension = identify_extension(child)
                category = classify_extension(extension)
                found.append(ScannedFile(child, extension, category, info.st_size))
                counts[category] += 1
                if extension and category == "Outros":
                    extensions_seen.add(extension)
            except OSError as error:
                issues.append(ScanIssue(child, str(error)))

    found.sort(key=lambda item: str(item.path).casefold())
    return _build_result(scan_root, found, counts, extensions_seen, issues)


def _build_result(
    root: Path,
    files: list[ScannedFile],
    counts: dict[str, int],
    unknown_extensions: set[str],
    issues: list[ScanIssue],
) -> ScanResult:
    """Monta o resultado imutável e ordena os metadados auxiliares."""
    return ScanResult(
        root=root,
        files=tuple(files),
        category_counts=dict(counts),
        total_size_bytes=sum(file.size_bytes for file in files),
        unknown_extensions=tuple(sorted(unknown_extensions)),
        issues=tuple(issues),
    )
