"""Cópia segura de arquivos para diretórios organizados por categoria."""

from __future__ import annotations

import os
import shutil
import stat
from dataclasses import dataclass
from collections.abc import Callable
from pathlib import Path

from config import CATEGORIES, IGNORED_DIRECTORY_NAMES
from scanner import ScanResult, ScannedFile


class CopyOperationError(Exception):
    """Falha de cópia que mantém o destino tentado, quando conhecido."""

    def __init__(self, destination_path: Path, message: str) -> None:
        super().__init__(message)
        self.destination_path = destination_path


@dataclass(frozen=True)
class CopiedFile:
    """Registro de uma cópia concluída."""

    source_path: Path
    destination_path: Path
    size_bytes: int


@dataclass(frozen=True)
class CopyFailure:
    """Registro de uma falha sem interromper as demais cópias."""

    source_path: Path
    destination_path: Path | None
    message: str


@dataclass(frozen=True)
class OrganizationResult:
    """Resumo estruturado de uma operação de organização."""

    destination_root: Path
    copied_files: tuple[CopiedFile, ...]
    failures: tuple[CopyFailure, ...]

    @property
    def copied_count(self) -> int:
        """Quantidade de arquivos copiados com sucesso."""
        return len(self.copied_files)

    @property
    def failure_count(self) -> int:
        """Quantidade de arquivos que falharam."""
        return len(self.failures)

    @property
    def total_size_bytes(self) -> int:
        """Volume total copiado em bytes."""
        return sum(item.size_bytes for item in self.copied_files)


def get_destination_path(destination_root: Path | None = None) -> Path:
    """Retorna o destino informado ou ``~/Z_Organizados``."""
    root = destination_root if destination_root is not None else Path.home() / "Z_Organizados"
    return root.expanduser().absolute()


def _reject_symlink_components(path: Path) -> None:
    """Rejeita qualquer componente existente que seja symlink ou junction."""
    absolute_path = path.absolute()
    components = (*reversed(absolute_path.parents), absolute_path)
    for component in components:
        try:
            metadata = component.lstat()
        except FileNotFoundError:
            continue
        except OSError as error:
            raise ValueError(
                f"Não foi possível verificar o componente do destino {component}: {error}"
            ) from error
        if stat.S_ISLNK(metadata.st_mode):
            raise ValueError(f"O caminho do destino atravessa um link simbólico: {component}")
        try:
            if component.is_junction():
                raise ValueError(f"O caminho do destino atravessa uma junction: {component}")
        except OSError as error:
            raise ValueError(
                f"Não foi possível verificar o componente do destino {component}: {error}"
            ) from error


def create_category_directory(
    category: str,
    destination_root: Path | None = None,
) -> Path:
    """Cria e retorna o diretório de uma categoria aprovada."""
    if category not in CATEGORIES:
        raise ValueError(f"Categoria desconhecida: {category}")

    root = get_destination_path(destination_root)
    category_directory = root / category
    _reject_symlink_components(category_directory)
    root.mkdir(parents=True, exist_ok=True)
    category_directory.mkdir(exist_ok=True)
    return category_directory


def get_unique_destination(source: Path, category_directory: Path) -> Path:
    """Escolhe um nome livre, acrescentando ``(1)``, ``(2)`` etc."""
    candidate = category_directory / source.name
    if not os.path.lexists(candidate):
        return candidate

    number = 1
    while True:
        candidate = category_directory / f"{source.stem} ({number}){source.suffix}"
        if not os.path.lexists(candidate):
            return candidate
        number += 1


def _validate_source(scanned_file: ScannedFile) -> os.stat_result:
    """Revalida que a origem segue sendo o arquivo regular varrido."""
    source = scanned_file.path
    metadata = source.stat(follow_symlinks=False)
    if stat.S_ISLNK(metadata.st_mode):
        raise OSError(f"A origem agora é um link simbólico: {source}")
    if not stat.S_ISREG(metadata.st_mode):
        raise OSError(f"A origem não é mais um arquivo regular: {source}")
    if metadata.st_size != scanned_file.size_bytes:
        raise OSError(f"O tamanho da origem mudou desde a varredura: {source}")
    return metadata


def _same_file_state(first: os.stat_result, second: os.stat_result) -> bool:
    """Compara identidade e metadados mutáveis relevantes da origem."""
    return (
        first.st_dev,
        first.st_ino,
        first.st_size,
        first.st_mtime_ns,
    ) == (
        second.st_dev,
        second.st_ino,
        second.st_size,
        second.st_mtime_ns,
    )


def _reserve_destination(source: Path, category_directory: Path) -> tuple[Path, tuple[int, int]]:
    """Reserva atomicamente um nome livre para impedir sobrescritas."""
    number = 0
    while True:
        if number == 0:
            candidate = category_directory / source.name
        else:
            candidate = category_directory / f"{source.stem} ({number}){source.suffix}"
        try:
            descriptor = os.open(candidate, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            number += 1
            continue
        try:
            metadata = os.fstat(descriptor)
            return candidate, (metadata.st_dev, metadata.st_ino)
        finally:
            os.close(descriptor)


def _remove_reserved_destination(path: Path, identity: tuple[int, int]) -> None:
    """Remove somente o arquivo reservado por esta operação."""
    try:
        metadata = path.stat(follow_symlinks=False)
        if (metadata.st_dev, metadata.st_ino) == identity:
            path.unlink()
    except FileNotFoundError:
        pass


def copy_file(scanned_file: ScannedFile, category_directory: Path) -> CopiedFile:
    """Copia um arquivo revalidado sem sobrescrever e preservando metadados.

    Em falha, remove somente o arquivo reservado pela chamada atual e propaga
    o erro para que ``organize_files`` possa registrá-lo.
    """
    source = scanned_file.path
    initial_metadata = _validate_source(scanned_file)
    category_directory = category_directory.expanduser().absolute()
    if category_directory.resolve(strict=False) == source.parent.resolve(strict=False):
        raise ValueError("O diretório de destino não pode ser a própria pasta de origem.")
    destination, reserved_identity = _reserve_destination(source, category_directory)

    try:
        # Revalida após reservar o destino e imediatamente antes de copiar.
        before_copy = _validate_source(scanned_file)
        if not _same_file_state(initial_metadata, before_copy):
            raise OSError(f"A origem mudou antes da cópia: {source}")
        shutil.copy2(source, destination)
        after_copy = _validate_source(scanned_file)
        if not _same_file_state(before_copy, after_copy):
            raise OSError(f"A origem mudou durante a cópia: {source}")
        copied_size = destination.stat(follow_symlinks=False).st_size
        return CopiedFile(source, destination, copied_size)
    except Exception as error:
        try:
            _remove_reserved_destination(destination, reserved_identity)
        except OSError as cleanup_error:
            raise CopyOperationError(
                destination,
                f"{error}; também não foi possível remover a cópia parcial: {cleanup_error}",
            ) from error
        raise CopyOperationError(destination, str(error)) from error


def _validate_destination(scan_root: Path, destination_root: Path) -> None:
    """Rejeita destinos inseguros; falhas de resolução bloqueiam a operação."""
    _reject_symlink_components(destination_root)
    try:
        source_tree = scan_root.resolve(strict=False)
        destination = destination_root.resolve(strict=False)
        is_inside_source = destination.is_relative_to(source_tree)
    except (OSError, RuntimeError, ValueError) as error:
        raise ValueError(
            "Não foi possível verificar a relação entre a origem e o destino."
        ) from error

    official_excluded_destination = source_tree / "Z_Organizados"
    is_official_excluded = (
        "Z_Organizados" in IGNORED_DIRECTORY_NAMES
        and destination == official_excluded_destination
    )
    if is_inside_source and not is_official_excluded:
        raise ValueError(
            "O destino personalizado está dentro da árvore de origem; "
            "use um destino externo ou a pasta oficial Z_Organizados na raiz."
        )


def _is_inside(path: Path, directory: Path) -> bool:
    """Verifica contenção; falhas de resolução bloqueiam a organização."""
    try:
        resolved_path = path.resolve(strict=False)
        resolved_directory = directory.resolve(strict=False)
        return resolved_path.is_relative_to(resolved_directory)
    except (OSError, RuntimeError, ValueError) as error:
        raise ValueError(
            f"Não foi possível verificar a relação entre {path} e {directory}."
        ) from error


def organize_files(
    scan_result: ScanResult,
    destination_root: Path | None = None,
    progress_callback: Callable[[int, int, Path | None], None] | None = None,
) -> OrganizationResult:
    """Copia os arquivos encontrados para subpastas por categoria.

    Arquivos já dentro do destino são ignorados. Cada erro é registrado e o
    processamento continua com o próximo item do resultado da varredura.
    O callback opcional recebe (processados, total, caminho) após cada item;
    exceções do callback são ignoradas para não interferir na cópia.
    """
    root = get_destination_path(destination_root)
    _validate_destination(scan_result.root, root)
    copied: list[CopiedFile] = []
    failures: list[CopyFailure] = []

    total_files = len(scan_result.files)
    for processed_count, scanned_file in enumerate(scan_result.files, start=1):
        try:
            if _is_inside(scanned_file.path, root):
                continue
            destination_hint = root / scanned_file.category / scanned_file.path.name
            try:
                category_directory = create_category_directory(scanned_file.category, root)
                copied.append(copy_file(scanned_file, category_directory))
            except CopyOperationError as error:
                failures.append(
                    CopyFailure(scanned_file.path, error.destination_path, str(error))
                )
            except (OSError, ValueError, shutil.Error) as error:
                failures.append(CopyFailure(scanned_file.path, destination_hint, str(error)))
        finally:
            if progress_callback is not None:
                try:
                    progress_callback(processed_count, total_files, scanned_file.path)
                except Exception:
                    # Progresso é observacional e não deve alterar o resultado da cópia.
                    pass

    return OrganizationResult(root, tuple(copied), tuple(failures))
