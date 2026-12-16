"""Testes do sistema de relatórios usando somente diretórios temporários."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import reporter
from organizer import CopyFailure, CopiedFile, OrganizationResult
from reporter import generate_report, list_reports, read_report, save_report
from scanner import ScanIssue, ScanResult, scan_directory


class FixedDateTime(datetime):
    """Relógio fixo para testar nomes de relatório sem depender do horário."""

    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 2, 14, 0, 0, tzinfo=tz)


class ReporterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.source_root = self.root / "origem"
        self.source_root.mkdir()
        self.reports_directory = self.root / "Z_Organizados" / "Relatorios"

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def build_results(self):
        """Cria resultados reais com dados de arquivos temporários."""
        (self.source_root / "imagem.jpg").write_bytes(b"1234")
        (self.source_root / "documento.pdf").write_bytes(b"123456")
        (self.source_root / "sem_extensao").write_bytes(b"123")
        scanned = scan_directory(self.source_root)
        copied = tuple(
            CopiedFile(
                item.path,
                self.root / "organizados" / item.category / item.path.name,
                item.size_bytes,
            )
            for item in scanned.files[:2]
        )
        failed = CopyFailure(
            self.source_root / "restrito.txt",
            self.root / "organizados" / "Documentos" / "restrito.txt",
            "Permissão negada – acesso não autorizado",
        )
        organized = OrganizationResult(self.root / "organizados", copied, (failed,))
        return scanned, organized

    def build_report(self, duration: int | float = 12.5):
        scanned, organized = self.build_results()
        return generate_report(
            scanned,
            organized,
            duration,
            start_time="14:00:00",
            end_time="14:00:12",
            execution_date="2026-12-02",
        )

    def test_generates_report_from_scanner_and_organizer_results(self) -> None:
        report = self.build_report()
        self.assertEqual(report["summary"]["files_found"], 3)
        self.assertEqual(report["summary"]["files_copied"], 2)
        self.assertEqual(report["summary"]["failures"], 1)

    def test_records_scan_access_issues(self) -> None:
        scanned, organized = self.build_results()
        issue = ScanIssue(self.source_root / "restrito", "acesso negado")
        scanned_with_issue = ScanResult(
            scanned.root,
            scanned.files,
            scanned.category_counts,
            scanned.total_size_bytes,
            scanned.unknown_extensions,
            (issue,),
        )

        report = generate_report(scanned_with_issue, organized, 1)

        self.assertEqual(report["scan_issues"], [{"path": str(issue.path), "message": issue.message}])

    def test_report_has_expected_json_structure(self) -> None:
        report = self.build_report()
        self.assertEqual(
            set(report), {"execution", "summary", "categories", "scan_issues", "copied_files", "errors"}
        )
        self.assertEqual(
            set(report["execution"]),
            {"date", "start_time", "end_time", "duration_seconds"},
        )
        self.assertEqual(
            set(report["summary"]),
            {"files_found", "files_copied", "failures", "total_size_bytes"},
        )
        self.assertEqual(len(report["copied_files"]), 2)
        self.assertEqual(len(report["errors"]), 1)

    def test_counts_files_found(self) -> None:
        self.assertEqual(self.build_report()["summary"]["files_found"], 3)

    def test_counts_files_copied(self) -> None:
        self.assertEqual(self.build_report()["summary"]["files_copied"], 2)

    def test_counts_failures(self) -> None:
        self.assertEqual(self.build_report()["summary"]["failures"], 1)

    def test_calculates_copied_volume_from_organizer_result(self) -> None:
        self.assertEqual(self.build_report()["summary"]["total_size_bytes"], 10)

    def test_records_duration_received_without_recalculating(self) -> None:
        report = self.build_report(987.25)
        self.assertEqual(report["execution"]["duration_seconds"], 987.25)

    def test_saves_json_and_creates_directory(self) -> None:
        report = self.build_report()
        saved_path = save_report(report, self.reports_directory)
        self.assertTrue(saved_path.is_file())
        self.assertEqual(saved_path.parent, self.reports_directory)
        self.assertEqual(json.loads(saved_path.read_text(encoding="utf-8")), report)

    def test_reads_report(self) -> None:
        report = self.build_report()
        saved_path = save_report(report, self.reports_directory)
        self.assertEqual(read_report(saved_path), report)

    def test_reads_legacy_report_without_scan_issues(self) -> None:
        report = self.build_report()
        report.pop("scan_issues")
        saved_path = save_report(report, self.reports_directory)

        self.assertEqual(read_report(saved_path), report)

    def test_read_report_rejects_incompatible_top_level_field_types(self) -> None:
        report = self.build_report()
        invalid_values = {
            "execution": "isto não é um objeto",
            "summary": [],
            "categories": [],
            "copied_files": {},
            "errors": {},
            "scan_issues": {},
        }
        self.reports_directory.mkdir(parents=True)
        for field, value in invalid_values.items():
            with self.subTest(field=field):
                invalid_report = dict(report)
                invalid_report[field] = value
                report_path = self.reports_directory / f"invalid_{field}.json"
                report_path.write_text(json.dumps(invalid_report), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, field):
                    read_report(report_path)

    def test_read_report_rejects_invalid_scan_issues(self) -> None:
        cases = (
            ("not_object", ["issue"], "objeto/dicionário"),
            ("missing_path", [{"message": "acesso negado"}], "path"),
            ("empty_message", [{"path": "/origem", "message": " "}], "message"),
        )
        self.reports_directory.mkdir(parents=True)
        for name, value, message in cases:
            with self.subTest(name=name):
                report = self.build_report()
                report["scan_issues"] = value
                report_path = self.reports_directory / f"invalid_scan_issues_{name}.json"
                report_path.write_text(json.dumps(report), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, message):
                    read_report(report_path)

    def test_read_report_rejects_invalid_internal_value_types_and_ranges(self) -> None:
        base_report = self.build_report()
        invalid_cases = [
            ("duration_text", ("execution", "duration_seconds"), "uma hora"),
            ("duration_negative", ("execution", "duration_seconds"), -1),
            ("duration_boolean", ("execution", "duration_seconds"), True),
            ("duration_infinite", ("execution", "duration_seconds"), float("inf")),
            ("date_type", ("execution", "date"), None),
            ("start_time_type", ("execution", "start_time"), 5),
            ("files_found_negative", ("summary", "files_found"), -10),
            ("files_copied_boolean", ("summary", "files_copied"), True),
            ("failures_text", ("summary", "failures"), "um"),
            ("total_size_negative", ("summary", "total_size_bytes"), -1),
            ("category_text", ("categories", "PDF"), "muitos"),
            ("category_boolean", ("categories", "PDF"), False),
            ("copied_source_type", ("copied_files", 0, "source_path"), 123),
            ("copied_destination_empty", ("copied_files", 0, "destination_path"), " "),
            ("copied_size_text", ("copied_files", 0, "size_bytes"), "grande"),
            ("copied_size_negative", ("copied_files", 0, "size_bytes"), -1),
            ("error_source_type", ("errors", 0, "source_path"), []),
            ("error_destination_type", ("errors", 0, "destination_path"), 123),
            ("error_message_type", ("errors", 0, "message"), []),
            ("error_message_empty", ("errors", 0, "message"), ""),
        ]
        self.reports_directory.mkdir(parents=True)
        for name, keys, value in invalid_cases:
            with self.subTest(case=name):
                report = json.loads(json.dumps(base_report))
                target = report
                for key in keys[:-1]:
                    target = target[key]
                target[keys[-1]] = value
                report_path = self.reports_directory / f"{name}.json"
                report_path.write_text(json.dumps(report), encoding="utf-8")
                with self.assertRaises(ValueError):
                    read_report(report_path)

    def test_read_report_accepts_valid_internal_values(self) -> None:
        report = self.build_report()
        report["execution"]["duration_seconds"] = 0.0
        report["execution"]["start_time"] = None
        report["summary"]["files_found"] = 0
        report["categories"]["PDF"] = 0
        report["errors"][0]["destination_path"] = None
        self.reports_directory.mkdir(parents=True)
        report_path = self.reports_directory / "valid_internal_values.json"
        report_path.write_text(json.dumps(report), encoding="utf-8")
        self.assertEqual(read_report(report_path), report)

    def test_read_report_rejects_missing_copied_file_or_error_fields(self) -> None:
        report = self.build_report()
        del report["copied_files"][0]["source_path"]
        self.reports_directory.mkdir(parents=True)
        copied_path = self.reports_directory / "missing_copied_field.json"
        copied_path.write_text(json.dumps(report), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "copied_files.*source_path"):
            read_report(copied_path)

        report = self.build_report()
        del report["errors"][0]["message"]
        error_path = self.reports_directory / "missing_error_field.json"
        error_path.write_text(json.dumps(report), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "errors.*message"):
            read_report(error_path)

    def test_read_report_rejects_missing_execution_required_field(self) -> None:
        report = self.build_report()
        del report["execution"]["date"]
        self.reports_directory.mkdir(parents=True)
        report_path = self.reports_directory / "missing_execution_field.json"
        report_path.write_text(json.dumps(report), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "execution.*date"):
            read_report(report_path)

    def test_read_report_rejects_missing_summary_required_field(self) -> None:
        report = self.build_report()
        del report["summary"]["files_found"]
        self.reports_directory.mkdir(parents=True)
        report_path = self.reports_directory / "missing_summary_field.json"
        report_path.write_text(json.dumps(report), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "summary.*files_found"):
            read_report(report_path)

    def test_lists_json_reports_and_ignores_other_extensions(self) -> None:
        self.reports_directory.mkdir(parents=True)
        report_a = self.reports_directory / "a.json"
        report_b = self.reports_directory / "b.JSON"
        ignored = self.reports_directory / "not_a_report.txt"
        report_a.write_text("{}", encoding="utf-8")
        report_b.write_text("{}", encoding="utf-8")
        ignored.write_text("{}", encoding="utf-8")
        self.assertCountEqual(list_reports(self.reports_directory), [report_a, report_b])

    def test_listing_continues_when_one_json_is_inaccessible(self) -> None:
        self.reports_directory.mkdir(parents=True)
        inaccessible = self.reports_directory / "bloqueado.json"
        accessible = self.reports_directory / "acessivel.json"
        inaccessible.write_text("{}", encoding="utf-8")
        accessible.write_text("{}", encoding="utf-8")
        original_stat = Path.stat

        def deny_one_report(path: Path, *args, **kwargs):
            if path == inaccessible:
                raise PermissionError("arquivo inacessível no teste")
            return original_stat(path, *args, **kwargs)

        with patch.object(Path, "stat", deny_one_report):
            self.assertEqual(list_reports(self.reports_directory), [accessible])

    def test_lists_reports_newest_first(self) -> None:
        self.reports_directory.mkdir(parents=True)
        older = self.reports_directory / "older.json"
        newer = self.reports_directory / "newer.json"
        older.write_text("{}", encoding="utf-8")
        newer.write_text("{}", encoding="utf-8")
        os.utime(older, ns=(1_000, 1_000))
        os.utime(newer, ns=(2_000, 2_000))
        self.assertEqual(list_reports(self.reports_directory), [newer, older])

    def test_preserves_unicode_characters(self) -> None:
        source, organized = self.build_results()
        item = source.files[0]
        copied = CopiedFile(
            item.path,
            self.root / "organizados" / "Imagens" / "ação_日本.jpg",
            item.size_bytes,
        )
        unicode_organized = OrganizationResult(
            organized.destination_root,
            (copied,),
            organized.failures,
        )
        report = generate_report(source, unicode_organized, 1, execution_date="2026-12-02")
        saved_path = save_report(report, self.reports_directory)
        raw = saved_path.read_text(encoding="utf-8")
        self.assertIn("ação_日本.jpg", raw)
        self.assertIn("Permissão negada – acesso não autorizado", raw)
        self.assertEqual(read_report(saved_path), report)

    def test_saves_and_reads_paths_with_non_utf8_filesystem_bytes(self) -> None:
        source, organized = self.build_results()
        invalid_name = "arquivo_" + bytes([0xDB]).decode("utf-8", errors="surrogateescape") + ".jpg"
        source_path = self.source_root / invalid_name
        copied = CopiedFile(source_path, self.root / "organizados" / invalid_name, 4)
        result = OrganizationResult(organized.destination_root, (copied,), ())
        report = generate_report(source, result, 1)

        saved_path = save_report(report, self.reports_directory)

        self.assertIn("\\udcdb", saved_path.read_text(encoding="utf-8").lower())
        self.assertEqual(read_report(saved_path)["copied_files"][0]["source_path"], str(source_path))

    def test_does_not_overwrite_existing_report_name(self) -> None:
        self.reports_directory.mkdir(parents=True)
        existing = self.reports_directory / "execucao_20261202_140000.json"
        existing.write_text("arquivo anterior", encoding="utf-8")
        with patch.object(reporter, "datetime", FixedDateTime):
            saved_path = save_report(self.build_report(), self.reports_directory)
        self.assertEqual(saved_path.name, "execucao_20261202_140000_1.json")
        self.assertEqual(existing.read_text(encoding="utf-8"), "arquivo anterior")

    def test_invalid_json_raises_clear_value_error(self) -> None:
        self.reports_directory.mkdir(parents=True)
        invalid = self.reports_directory / "invalid.json"
        invalid.write_text("{ inválido", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "JSON inválido"):
            read_report(invalid)

    def test_missing_report_raises_file_not_found(self) -> None:
        missing = self.reports_directory / "ausente.json"
        with self.assertRaisesRegex(FileNotFoundError, "não existe"):
            read_report(missing)

    def test_read_error_is_reported(self) -> None:
        self.reports_directory.mkdir(parents=True)
        report_path = self.reports_directory / "bloqueado.json"
        report_path.write_text("{}", encoding="utf-8")
        original_open = Path.open

        def denied_open(path: Path, *args, **kwargs):
            if path == report_path:
                raise PermissionError("acesso negado no teste")
            return original_open(path, *args, **kwargs)

        with patch.object(Path, "open", denied_open):
            with self.assertRaisesRegex(OSError, "acesso negado"):
                read_report(report_path)

    def test_removes_temporary_file_when_saving_fails(self) -> None:
        report = self.build_report()
        with patch.object(reporter.json, "dump", side_effect=TypeError("falha simulada")):
            with self.assertRaisesRegex(TypeError, "falha simulada"):
                save_report(report, self.reports_directory)
        self.assertEqual(list(self.reports_directory.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
