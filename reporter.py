"""Geração, armazenamento e consulta de relatórios JSON de organização."""

from __future__ import annotations

import json
import math
import os
import stat
import tempfile
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

from organizer import OrganizationResult
from scanner import ScanResult


Report = dict[str, Any]
TimeValue = datetime | time | str | None


def _reports_directory(directory: Path | None = None) -> Path:
    """Retorna a pasta informada ou ``~/Z_Organizados/Relatorios``."""
    path = directory if directory is not None else Path.home() / "Z_Organizados" / "Relatorios"
    return path.expanduser().absolute()


def _format_date(value: date | str | None) -> str:
    """Formata a data do relatório; usa a data local atual se omitida."""
    if value is None:
        return date.today().isoformat()
    return value.isoformat() if isinstance(value, date) else value


def _format_time(value: TimeValue) -> str | None:
    """Formata horário/datetime em ISO ou preserva o texto recebido."""
    if value is None:
        return None
    if isinstance(value, datetime):
        value = value.timetz() if value.tzinfo else value.time()
    if isinstance(value, time):
        return value.isoformat(timespec="seconds")
    return value


def generate_report(
    scan_result: ScanResult,
    organization_result: OrganizationResult,
    duration_seconds: int | float,
    start_time: TimeValue = None,
    end_time: TimeValue = None,
    execution_date: date | str | None = None,
) -> Report:
    """Monta o dicionário JSON com dados reais do scanner e organizer.

    A duração é sempre recebida do coordenador; esta função não a calcula.
    """
    return {
        "execution": {
            "date": _format_date(execution_date),
            "start_time": _format_time(start_time),
            "end_time": _format_time(end_time),
            "duration_seconds": duration_seconds,
        },
        "summary": {
            "files_found": len(scan_result.files),
            "files_copied": organization_result.copied_count,
            "failures": organization_result.failure_count,
            "total_size_bytes": organization_result.total_size_bytes,
        },
        "categories": dict(scan_result.category_counts),
        "scan_issues": [
            {"path": str(item.path), "message": item.message}
            for item in scan_result.issues
        ],
        "copied_files": [
            {
                "source_path": str(item.source_path),
                "destination_path": str(item.destination_path),
                "size_bytes": item.size_bytes,
            }
            for item in organization_result.copied_files
        ],
        "errors": [
            {
                "source_path": str(item.source_path),
                "destination_path": (
                    str(item.destination_path) if item.destination_path is not None else None
                ),
                "message": item.message,
            }
            for item in organization_result.failures
        ],
    }


def save_report(report: Report, reports_directory: Path | None = None) -> Path:
    """Grava JSON UTF-8 atomicamente em um nome que ainda não existe.

    O temporário é criado na mesma pasta para que a publicação por hard link
    seja atômica e falhe se outra execução já tiver reservado o nome.
    """
    directory = _reports_directory(reports_directory)
    directory.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            errors="backslashreplace",
            newline="\n",
            prefix=".execucao_",
            suffix=".tmp",
            dir=directory,
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            # Surrogateescape paths are written as JSON-style escapes; valid Unicode
            # remains readable UTF-8 in the report.
            json.dump(report, temporary_file, ensure_ascii=False, indent=2)
            temporary_file.write("\n")
            temporary_file.flush()
            os.fsync(temporary_file.fileno())

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        sequence = 0
        while True:
            suffix = "" if sequence == 0 else f"_{sequence}"
            destination = directory / f"execucao_{timestamp}{suffix}.json"
            try:
                os.link(temporary_path, destination)
            except FileExistsError:
                sequence += 1
                continue
            return destination
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                # Mantém a exceção primária de gravação/publicação.
                pass


def list_reports(reports_directory: Path | None = None) -> list[Path]:
    """Lista arquivos JSON regulares do mais recente para o mais antigo.

    Um arquivo que não possa ser consultado é ignorado, assim como uma falha
    ao listar o diretório inteiro retorna uma lista vazia.
    """
    directory = _reports_directory(reports_directory)
    try:
        entries = directory.iterdir()
    except OSError:
        return []

    reports: list[tuple[int, str, Path]] = []
    try:
        for entry in entries:
            if entry.suffix.lower() != ".json":
                continue
            try:
                metadata = entry.stat(follow_symlinks=False)
                if not stat.S_ISREG(metadata.st_mode):
                    continue
                reports.append((metadata.st_mtime_ns, entry.name.casefold(), entry))
            except OSError:
                continue
    except OSError:
        # Se a enumeração for interrompida, preserva os itens já coletados.
        pass

    reports.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [item[2] for item in reports]


def read_report(report_path: Path) -> Report:
    """Carrega um relatório JSON e valida sua estrutura de topo."""
    path = Path(report_path).expanduser()
    try:
        metadata = path.stat(follow_symlinks=False)
    except FileNotFoundError as error:
        raise FileNotFoundError(f"O relatório não existe: {path}") from error
    except OSError as error:
        raise OSError(f"Não foi possível acessar o relatório {path}: {error}") from error
    if not stat.S_ISREG(metadata.st_mode):
        raise ValueError(f"O caminho não aponta para um arquivo regular: {path}")

    try:
        with path.open("r", encoding="utf-8") as source:
            data = json.load(source)
    except json.JSONDecodeError as error:
        raise ValueError(f"O relatório contém JSON inválido: {path}") from error
    except OSError as error:
        raise OSError(f"Não foi possível ler o relatório {path}: {error}") from error

    if not isinstance(data, dict):
        raise ValueError(f"A estrutura do relatório deve ser um objeto JSON: {path}")

    required_top_level = {"execution", "summary", "categories", "copied_files", "errors"}
    missing_top_level = required_top_level - data.keys()
    if missing_top_level:
        field = sorted(missing_top_level)[0]
        raise ValueError(f"Campo obrigatório ausente no relatório: {field}")

    object_fields = ("execution", "summary", "categories")
    for field in object_fields:
        if not isinstance(data[field], dict):
            raise ValueError(f"O campo {field!r} deve ser um objeto/dicionário")
    for field in ("copied_files", "errors"):
        if not isinstance(data[field], list):
            raise ValueError(f"O campo {field!r} deve ser uma lista")
    if "scan_issues" in data and not isinstance(data["scan_issues"], list):
        raise ValueError("O campo 'scan_issues' deve ser uma lista")

    required_nested_fields = {
        "execution": {"date", "start_time", "end_time", "duration_seconds"},
        "summary": {"files_found", "files_copied", "failures", "total_size_bytes"},
    }
    for section, required_fields in required_nested_fields.items():
        missing_fields = required_fields - data[section].keys()
        if missing_fields:
            field = sorted(missing_fields)[0]
            raise ValueError(f"Campo obrigatório ausente em {section}: {field}")

    required_item_fields = {
        "copied_files": {"source_path", "destination_path", "size_bytes"},
        "errors": {"source_path", "destination_path", "message"},
    }
    for section, required_fields in required_item_fields.items():
        for index, item in enumerate(data[section]):
            if not isinstance(item, dict):
                raise ValueError(f"Cada item de {section} deve ser um objeto/dicionário (índice {index})")
            missing_fields = required_fields - item.keys()
            if missing_fields:
                field = sorted(missing_fields)[0]
                raise ValueError(f"Campo obrigatório ausente em {section}[{index}]: {field}")

    execution = data["execution"]
    if not isinstance(execution["date"], str):
        raise ValueError("O campo execution.date deve ser uma string")
    for field in ("start_time", "end_time"):
        if execution[field] is not None and not isinstance(execution[field], str):
            raise ValueError(f"O campo execution.{field} deve ser uma string ou null")
    duration = execution["duration_seconds"]
    if (
        isinstance(duration, bool)
        or not isinstance(duration, (int, float))
        or (isinstance(duration, float) and not math.isfinite(duration))
        or duration < 0
    ):
        raise ValueError("O campo execution.duration_seconds deve ser numérico, finito e não negativo")

    for field in required_nested_fields["summary"]:
        value = data["summary"][field]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"O campo summary.{field} deve ser um inteiro não negativo")

    for category, count in data["categories"].items():
        if not isinstance(category, str):
            raise ValueError("As chaves de categories devem ser strings")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError(f"O valor de categories.{category} deve ser um inteiro não negativo")

    for index, item in enumerate(data["copied_files"]):
        for field in ("source_path", "destination_path"):
            if not isinstance(item[field], str) or not item[field].strip():
                raise ValueError(f"O campo copied_files[{index}].{field} deve ser uma string não vazia")
        size = item["size_bytes"]
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise ValueError(f"O campo copied_files[{index}].size_bytes deve ser um inteiro não negativo")

    for index, item in enumerate(data["errors"]):
        if not isinstance(item["source_path"], str) or not item["source_path"].strip():
            raise ValueError(f"O campo errors[{index}].source_path deve ser uma string não vazia")
        destination = item["destination_path"]
        if destination is not None and not isinstance(destination, str):
            raise ValueError(f"O campo errors[{index}].destination_path deve ser uma string ou null")
        if not isinstance(item["message"], str) or not item["message"].strip():
            raise ValueError(f"O campo errors[{index}].message deve ser uma string não vazia")

    for index, item in enumerate(data.get("scan_issues", [])):
        if not isinstance(item, dict):
            raise ValueError(f"Cada item de scan_issues deve ser um objeto/dicionário (índice {index})")
        for field in ("path", "message"):
            if field not in item:
                raise ValueError(f"Campo obrigatório ausente em scan_issues[{index}]: {field}")
            if not isinstance(item[field], str) or not item[field].strip():
                raise ValueError(f"O campo scan_issues[{index}].{field} deve ser uma string não vazia")

    return data
