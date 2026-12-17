"""Testes da tela Histórico com relatórios JSON temporários."""

from __future__ import annotations

import json
import tempfile
import tkinter as tk
import tkinter.font as tkfont
import unittest
from pathlib import Path
from types import SimpleNamespace
from tkinter import ttk
from unittest.mock import patch

from ui.history_view import HistoryView
from ui.main_window import MainWindow


class HistoryViewTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk não está disponível neste ambiente: {error}")
        self.root.withdraw()
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.directory = Path(self.temporary_directory.name)

    def tearDown(self) -> None:
        if hasattr(self, "root"):
            try:
                self.root.destroy()
            except tk.TclError:
                pass
        if hasattr(self, "temporary_directory"):
            self.temporary_directory.cleanup()

    def make_report(
        self,
        name: str,
        *,
        copied: list[dict[str, object]] | None = None,
        errors: list[dict[str, object]] | None = None,
        issues: list[dict[str, str]] | None = None,
    ) -> Path:
        report: dict[str, object] = {
            "execution": {
                "date": name.removesuffix(".json"),
                "start_time": "09:00:00",
                "end_time": "09:01:00",
                "duration_seconds": 60,
            },
            "summary": {
                "files_found": len(copied or []) + len(errors or []),
                "files_copied": len(copied or []),
                "failures": len(errors or []),
                "total_size_bytes": 42,
            },
            "categories": {"PDF": len(copied or [])},
            "copied_files": copied or [],
            "errors": errors or [],
        }
        if issues is not None:
            report["scan_issues"] = issues
        path = self.directory / name
        path.write_text(json.dumps(report, ensure_ascii=True), encoding="utf-8")
        return path

    def show_view(self) -> HistoryView:
        view = HistoryView(self.root)
        view.pack(fill="both", expand=True)
        self.root.update_idletasks()
        self.root.update()
        return view

    def show_history_window(
        self,
        geometry: str | None = None,
        reports: list[Path] | None = None,
    ) -> tuple[MainWindow, HistoryView]:
        with patch("ui.dashboard.list_reports", return_value=[]), patch(
            "ui.history_view.list_reports", return_value=reports or []
        ):
            window = MainWindow(self.root)
            window._cancel_pending_maximize(SimpleNamespace(widget=self.root))
            window.show_page("history")
        self.root.deiconify()
        if geometry is None:
            window._maximize_window()
            # O Xvfb de testes não fornece WM que aplique state("zoomed").
            self.root.geometry(
                f"{self.root.winfo_screenwidth()}x{self.root.winfo_screenheight()}+0+0"
            )
        else:
            self.root.geometry(geometry)
        self.root.update_idletasks()
        self.root.update()
        assert window.history_view is not None
        return window, window.history_view

    def details_text(self, view: HistoryView) -> str:
        return view.details.get("1.0", "end-1c")

    def test_empty_history_has_clear_empty_state(self) -> None:
        with patch("ui.history_view.list_reports", return_value=[]):
            view = self.show_view()

        self.assertEqual(view.runs.get_children(), ())
        self.assertIn("Ainda não há organizações", self.details_text(view))

    def test_lists_execution_date_time_copied_and_failure_counts(self) -> None:
        first = self.make_report("2026-01-01.json", copied=[{"source_path": "/a", "destination_path": "/b", "size_bytes": 4}])
        second = self.make_report(
            "2026-02-01.json",
            copied=[{"source_path": "/c", "destination_path": "/d", "size_bytes": 5}],
            errors=[{"source_path": "/fail", "destination_path": None, "message": "Acesso negado"}],
        )
        with patch("ui.history_view.list_reports", return_value=[second, first]):
            view = self.show_view()

        rows = view.runs.get_children()
        self.assertEqual(len(rows), 2)
        self.assertEqual(view.runs.item(rows[0], "values"), ("2026-02-01", "09:00:00 – 09:01:00", "1", "1"))
        self.assertEqual(view.runs.item(rows[1], "values")[0], "2026-01-01")

    def test_selection_loads_copied_files_failures_and_scan_access_issues(self) -> None:
        report = self.make_report(
            "2026-03-01.json",
            copied=[{"source_path": "/origem/foto.jpg", "destination_path": "/destino/Imagens/foto.jpg", "size_bytes": 12}],
            errors=[{"source_path": "/origem/bloqueado.pdf", "destination_path": None, "message": "Permissão negada"}],
            issues=[{"path": "/origem/restrita", "message": "Acesso negado na varredura"}],
        )
        with patch("ui.history_view.list_reports", return_value=[report]):
            view = self.show_view()
        view.runs.selection_set(view.runs.get_children()[0])
        self.root.update()
        content = self.details_text(view)

        for expected in (
            "Data: 2026-03-01", "Arquivos copiados: 1", "Falhas: 1", "foto.jpg",
            "Permissão negada", "Acesso negado na varredura", "PROBLEMAS DE ACESSO",
        ):
            self.assertIn(expected, content)

    def test_selection_escapes_isolated_surrogate_and_preserves_valid_unicode(self) -> None:
        report = self.make_report(
            "2026-03-surrogate.json",
            copied=[
                {
                    "source_path": "/origem/ação_📄_\udcdb.pdf",
                    "destination_path": "/destino/ação_📄_\udcdb.pdf",
                    "size_bytes": 12,
                }
            ],
        )
        with patch("ui.history_view.list_reports", return_value=[report]):
            view = self.show_view()

        view.runs.selection_set(view.runs.get_children()[0])
        self.root.update()

        content = self.details_text(view)
        self.assertIn("ação_📄_\\udcdb.pdf", content)
        self.assertEqual(str(view.details.cget("state")), "disabled")

    def test_details_fall_back_and_restore_disabled_state_after_insert_failure(self) -> None:
        with patch("ui.history_view.list_reports", return_value=[]):
            view = self.show_view()
        original_insert = view.details.insert
        insert_calls = 0

        def fail_once(*args: object) -> None:
            nonlocal insert_calls
            insert_calls += 1
            if insert_calls == 1:
                raise tk.TclError("falha simulada")
            original_insert(*args)

        with patch.object(
            view.details,
            "insert",
            side_effect=fail_once,
        ):
            view._set_details("Texto com ação e emoji 📄")

        self.assertEqual(
            self.details_text(view),
            "Não foi possível exibir os detalhes desta execução.",
        )
        self.assertEqual(str(view.details.cget("state")), "disabled")

    def test_legacy_report_without_scan_issues_remains_readable(self) -> None:
        report = self.make_report("2025-12-01.json")
        with patch("ui.history_view.list_reports", return_value=[report]):
            view = self.show_view()
        view.runs.selection_set(view.runs.get_children()[0])
        self.root.update()

        self.assertIn("Nenhum problema de acesso registrado", self.details_text(view))

    def test_invalid_report_is_skipped_and_valid_report_remains_selectable(self) -> None:
        invalid = self.directory / "invalid.json"
        invalid.write_text("{ inválido", encoding="utf-8")
        valid = self.make_report("2026-04-01.json")
        with patch("ui.history_view.list_reports", return_value=[invalid, valid]):
            view = self.show_view()

        self.assertEqual(len(view.runs.get_children()), 1)
        self.assertIn("Alguns relatórios foram ignorados", view.notice.cget("text"))
        view.runs.selection_set(view.runs.get_children()[0])
        self.root.update()
        self.assertIn("Data: 2026-04-01", self.details_text(view))

    def test_inaccessible_report_is_skipped_without_blocking_valid_report(self) -> None:
        inaccessible = self.directory / "inaccessible.json"
        valid = self.make_report("2026-05-01.json")
        original = __import__("reporter").read_report

        def read_one(path: Path):
            if path == inaccessible:
                raise PermissionError("sem acesso")
            return original(path)

        with patch("ui.history_view.list_reports", return_value=[inaccessible, valid]), patch(
            "ui.history_view.read_report", side_effect=read_one
        ):
            view = self.show_view()

        self.assertEqual(len(view.runs.get_children()), 1)
        self.assertIn("Alguns relatórios foram ignorados", view.notice.cget("text"))

    def make_long_details_report(self) -> tuple[Path, str, str, str]:
        long_path = "/origem/" + ("diretorio-muito-longo/" * 20) + "arquivo.pdf"
        error_message = "Falha ao validar permissões de leitura no arquivo " * 12
        issue_message = "O acesso ao diretório foi negado durante a varredura " * 12
        report = self.make_report(
            "2026-06-01.json",
            copied=[
                {
                    "source_path": f"{long_path}-{index:02}.pdf",
                    "destination_path": f"/destino/{long_path}-{index:02}.pdf",
                    "size_bytes": 99,
                }
                for index in range(32)
            ],
            errors=[
                {
                    "source_path": f"{long_path}-falha-{index}.pdf",
                    "destination_path": f"/destino/{long_path}-falha-{index}.pdf",
                    "message": error_message,
                }
                for index in range(3)
            ],
            issues=[
                {"path": f"{long_path}-restrito-{index}", "message": issue_message}
                for index in range(3)
            ],
        )
        return report, long_path, error_message, issue_message

    def assert_long_details_wrap_and_scroll(self, view: HistoryView, long_path: str, error_message: str, issue_message: str) -> None:
        item = view.runs.get_children()[0]
        view.runs.selection_set(item)
        self.root.update_idletasks()
        self.root.update()

        content = self.details_text(view)
        self.assertEqual(str(view.details.cget("wrap")), "word")
        self.assertIn(f"Origem: {long_path}-00.pdf", content)
        self.assertIn(f"Destino: /destino/{long_path}-00.pdf", content)
        self.assertIn(error_message, content)
        self.assertIn(issue_message, content)
        self.assertEqual(view.details.xview(), (0.0, 1.0))

        scrollbars = [
            child for child in view.details.master.winfo_children()
            if isinstance(child, ttk.Scrollbar)
        ]
        self.assertEqual(len(scrollbars), 1)
        self.assertEqual(str(scrollbars[0].cget("orient")), "vertical")
        self.assertLess(view.details.yview()[1] - view.details.yview()[0], 1.0)
        view.details.yview_moveto(1.0)
        self.root.update_idletasks()
        first, last = view.details.yview()
        self.assertGreater(first, 0.0)
        self.assertGreaterEqual(last, 0.99)

    def test_long_details_wrap_and_vertical_scroll_at_minimum_width(self) -> None:
        report, long_path, error_message, issue_message = self.make_long_details_report()
        _window, view = self.show_history_window("900x600+0+0", [report])
        self.assertTrue(view._narrow_layout)
        self.assertLess(view.list_card.winfo_y(), view.detail_card.winfo_y())
        self.assert_long_details_wrap_and_scroll(view, long_path, error_message, issue_message)

    def test_long_details_wrap_and_vertical_scroll_when_maximized(self) -> None:
        report, long_path, error_message, issue_message = self.make_long_details_report()
        _window, view = self.show_history_window(reports=[report])
        self.assertFalse(view._narrow_layout)
        self.assertEqual(view.list_card.winfo_y(), view.detail_card.winfo_y())
        self.assert_long_details_wrap_and_scroll(view, long_path, error_message, issue_message)

    def test_main_window_integrates_history_and_sidebar_navigation(self) -> None:
        with patch("ui.dashboard.list_reports", return_value=[]), patch(
            "ui.history_view.list_reports", return_value=[]
        ):
            window = MainWindow(self.root)
            window.show_page("history")

        self.assertIsInstance(window.history_view, HistoryView)
        self.assertEqual(window.current_page, "history")
        self.assertEqual(window.sidebar.active_page, "history")
        self.assertIs(window.page_area.winfo_children()[0], window.history_view)
        self.assertIsNotNone(window._maximize_after_id)
        window._cancel_pending_maximize(SimpleNamespace(widget=self.root))
        self.assertIsNone(window._maximize_after_id)

    def test_run_columns_fit_at_minimum_width_and_selection_keeps_details(self) -> None:
        report = self.make_report("2026-07-01.json")
        with patch("ui.dashboard.list_reports", return_value=[]), patch(
            "ui.history_view.list_reports", return_value=[report]
        ):
            window = MainWindow(self.root)
            window._cancel_pending_maximize(SimpleNamespace(widget=self.root))
            window.show_page("history")
        self.root.geometry("900x600+0+0")
        self.root.deiconify()
        self.root.update_idletasks()
        self.root.update()
        view = window.history_view
        assert view is not None
        self.assertTrue(view._narrow_layout)
        self.assertLess(view.list_card.winfo_y(), view.detail_card.winfo_y())

        column_widths = [
            int(view.runs.column(name, "width"))
            for name in ("date", "time", "copied", "failures")
        ]
        self.assertLessEqual(sum(column_widths), view.runs.winfo_width())
        time_width = tkfont.nametofont("TkDefaultFont", root=self.root).measure(
            "09:00:00 – 09:01:00"
        )
        self.assertGreaterEqual(column_widths[1], time_width)
        self.assertGreaterEqual(column_widths[3], 42)

        item = view.runs.get_children()[0]
        self.assertEqual(view.runs.item(item, "values"), ("2026-07-01", "09:00:00 – 09:01:00", "0", "0"))
        view.runs.selection_set(item)
        self.root.update()
        self.assertIn("Data: 2026-07-01", self.details_text(view))

    def test_run_columns_fit_when_main_window_is_maximized(self) -> None:
        _window, view = self.show_history_window()
        self.assertFalse(view._narrow_layout)
        self.assertEqual(view.list_card.winfo_y(), view.detail_card.winfo_y())

        column_widths = [
            int(view.runs.column(name, "width"))
            for name in ("date", "time", "copied", "failures")
        ]
        self.assertLessEqual(sum(column_widths), view.runs.winfo_width())
        time_width = tkfont.nametofont("TkDefaultFont", root=self.root).measure(
            "09:00:00 – 09:01:00"
        )
        self.assertGreaterEqual(column_widths[1], time_width)
        self.assertGreaterEqual(column_widths[3], 42)


if __name__ == "__main__":
    unittest.main()
