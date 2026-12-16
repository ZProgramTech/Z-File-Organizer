"""Testes da tela de varredura sem analisar a HOME real."""

from __future__ import annotations

import threading
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scanner import ScanIssue, ScanResult, scan_directory
from ui.main_window import MainWindow
from ui.scan_view import ScanView


class ScanViewTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk não está disponível neste ambiente: {error}")
        self.root.withdraw()
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.directory = Path(self.temporary_directory.name)
        self.completed: list[ScanResult] = []

    def tearDown(self) -> None:
        worker = getattr(getattr(self, "view", None), "_worker", None)
        if worker is not None:
            worker.join(timeout=4)
            self.assertFalse(worker.is_alive(), "A thread de varredura deve terminar antes da raiz Tk")
        if hasattr(self, "root"):
            self.root.destroy()
        if hasattr(self, "temporary_directory"):
            self.temporary_directory.cleanup()

    def create_view(self, scan_function=None) -> ScanView:
        view = ScanView(self.root, self.completed.append, scan_function=scan_function)
        self.view = view
        view.pack(fill="both", expand=True)
        self.root.update_idletasks()
        return view

    def wait_for(self, condition, timeout: float = 4.0) -> None:
        deadline = time.monotonic() + timeout
        while not condition():
            self.root.update()
            if time.monotonic() >= deadline:
                self.fail("A operação assíncrona não terminou dentro do prazo")
            time.sleep(0.005)
        self.root.update()

    def wait_for_worker(self, view: ScanView, timeout: float = 4.0) -> None:
        worker = view._worker
        self.assertIsNotNone(worker)
        assert worker is not None
        worker.join(timeout=timeout)
        self.assertFalse(worker.is_alive(), "A thread de varredura ainda está ativa")

    def test_initial_state_identifies_home_and_does_not_start_scan(self) -> None:
        scanner = Mock()
        view = self.create_view(scanner)

        self.assertEqual(view.home_path_label.cget("text"), str(Path.home()))
        self.assertEqual(view.start_button.cget("state"), "normal")
        self.assertIn("Inicie uma varredura", view.status_label.cget("text"))
        self.assertEqual(view.progress.winfo_manager(), "")
        scanner.assert_not_called()

    def test_file_table_columns_adapt_to_narrow_and_wide_windows(self) -> None:
        (self.directory / "imagem.jpg").write_bytes(b"1234")
        result = scan_directory(self.directory)
        # 528 px reproduz a largura efetiva aproximada do Treeview na janela mínima.
        self.root.geometry("528x600")
        self.root.deiconify()
        view = ScanView(self.root, self.completed.append, initial_result=result)
        self.view = view
        view.pack(fill="both", expand=True)
        self.root.update()
        narrow_widths = [
            int(view.files_table.column(column, "width"))
            for column in ("name", "category", "extension", "size", "path")
        ]
        self.assertGreaterEqual(narrow_widths[0], 110)
        self.assertGreaterEqual(narrow_widths[1], 105)
        self.assertGreaterEqual(narrow_widths[2], 70)
        self.assertGreaterEqual(narrow_widths[3], 80)
        self.assertGreaterEqual(narrow_widths[4], 220)
        self.assertGreater(sum(narrow_widths), view.files_table.winfo_width())
        self.assertLess(view.files_table.xview()[1], 1.0)

        self.root.geometry("900x900")
        self.root.update()
        wide_widths = [
            int(view.files_table.column(column, "width"))
            for column in ("name", "category", "extension", "size", "path")
        ]
        self.assertGreater(wide_widths[0], narrow_widths[0])
        self.assertGreater(wide_widths[4], narrow_widths[4])
        self.assertLessEqual(sum(wide_widths), view.files_table.winfo_width())
        self.assertEqual(view.files_table.heading("path", "text"), "Caminho")

    def test_scan_runs_in_background_and_displays_real_file_results(self) -> None:
        (self.directory / "imagem.jpg").write_bytes(b"1234")
        (self.directory / "arquivo.pdf").write_bytes(b"123456")
        scan_thread_ids: list[int] = []
        main_thread_id = threading.get_ident()
        result_thread_ids: list[int] = []
        directory = self.directory
        scanner = Mock(
            side_effect=lambda: (scan_thread_ids.append(threading.get_ident()), scan_directory(directory))[1]
        )
        view = self.create_view(scanner)
        completed = self.completed
        view.on_result = lambda result: (result_thread_ids.append(threading.get_ident()), completed.append(result))
        view.start_scan()
        self.assertEqual(view.start_button.cget("state"), "disabled")
        self.assertEqual(view.progress.winfo_manager(), "grid")
        self.assertEqual(str(view.progress.cget("mode")), "indeterminate")
        self.wait_for(lambda: not view._scanning)
        self.wait_for_worker(view)

        self.assertEqual(view.progress.winfo_manager(), "grid")
        self.assertEqual(str(view.progress.cget("mode")), "determinate")
        self.assertEqual(float(view.progress.cget("value")), 1.0)
        self.assertEqual(float(view.progress.cget("maximum")), 1.0)
        scanner.assert_called_once_with()
        self.assertNotEqual(scan_thread_ids[0], main_thread_id)
        self.assertEqual(result_thread_ids, [main_thread_id])
        self.assertEqual(len(self.completed[0].files), 2)
        self.assertEqual(view.summary_label.cget("text").split("·")[0].strip(), "Arquivos encontrados: 2")
        self.assertIn("PDF: 1", view.category_label.cget("text"))
        self.assertIn("Imagens: 1", view.category_label.cget("text"))
        self.assertIn("10 B", view.summary_label.cget("text"))
        self.assertEqual(len(view.files_table.get_children()), 2)
        self.assertEqual(view.files_table.item(view.files_table.get_children()[0], "values")[0], "arquivo.pdf")

    def test_empty_result_and_access_issues_are_reported(self) -> None:
        result = ScanResult(
            root=self.directory,
            files=(),
            category_counts={"PDF": 0},
            total_size_bytes=0,
            unknown_extensions=(),
            issues=(ScanIssue(self.directory / "restrita", "acesso negado"),),
        )
        view = self.create_view(lambda: result)
        view.start_scan()
        self.wait_for(lambda: not view._scanning)
        self.wait_for_worker(view)

        self.assertIn("nenhum arquivo", view.status_label.cget("text"))
        self.assertIn("Arquivos encontrados: 0", view.summary_label.cget("text"))
        self.assertIn("Problemas de acesso: 1", view.summary_label.cget("text"))
        self.assertEqual(view.files_table.get_children(), ())
        self.assertEqual(str(view.progress.cget("mode")), "determinate")
        self.assertEqual(float(view.progress.cget("value")), 1.0)

    def test_scan_exception_shows_retry_and_reenables_button(self) -> None:
        def fail_scan():
            raise RuntimeError("falha temporária")

        view = self.create_view(fail_scan)
        view.start_scan()
        self.wait_for(lambda: not view._scanning)
        self.wait_for_worker(view)

        self.assertEqual(view.start_button.cget("state"), "normal")
        self.assertEqual(view.start_button.cget("text"), "Tentar novamente")
        self.assertIn("falha temporária", view.status_label.cget("text"))
        self.assertEqual(view.progress.winfo_manager(), "")

    def test_prevents_two_simultaneous_scans(self) -> None:
        entered = threading.Event()
        release = threading.Event()

        def slow_scan() -> ScanResult:
            entered.set()
            release.wait(timeout=3)
            return scan_directory(directory)

        directory = self.directory
        scanner = Mock(side_effect=slow_scan)
        view = self.create_view(scanner)
        view.start_scan()
        self.assertTrue(entered.wait(timeout=2))
        view.start_scan()
        self.assertEqual(scanner.call_count, 1)
        self.assertTrue(view._scanning)
        release.set()
        self.wait_for(lambda: not view._scanning)
        self.wait_for_worker(view)

    def test_destroy_cancels_scheduled_queue_poll(self) -> None:
        entered = threading.Event()
        release = threading.Event()

        def slow_scan() -> ScanResult:
            entered.set()
            release.wait(timeout=3)
            return scan_directory(directory)

        directory = self.directory
        view = self.create_view(slow_scan)
        view.start_scan()
        self.assertTrue(entered.wait(timeout=2))
        callback_id = view._poll_after_id
        view.destroy()
        self.assertIsNotNone(callback_id)
        self.assertIsNone(view._poll_after_id)
        self.assertTrue(view._destroyed)
        self.assertIsNone(view.on_result)
        self.assertFalse(hasattr(view, "start_button"))
        release.set()
        self.wait_for_worker(view)

    def test_result_is_preserved_when_navigating_between_pages(self) -> None:
        (self.directory / "preservado.txt").write_text("temporário", encoding="utf-8")
        with patch("ui.dashboard.list_reports", return_value=[]):
            window = MainWindow(self.root)
        directory = self.directory
        with patch("ui.scan_view.scan_directory", side_effect=lambda: scan_directory(directory)):
            window.show_page("scan")
            scan_view = window.scan_view
            assert scan_view is not None
            scan_view.start_scan()
            self.wait_for(lambda: not scan_view._scanning)
            self.wait_for_worker(scan_view)

        stored_result = window.scan_result
        self.assertIsNotNone(stored_result)
        with patch("ui.dashboard.list_reports", return_value=[]):
            window.show_page("dashboard")
        self.assertIn(
            f"Arquivos encontrados: {len(stored_result.files)}",
            window.dashboard.latest_details.cget("text"),
        )
        self.assertIs(scan_view, window.scan_view)
        window.show_page("scan")
        self.assertIs(window.scan_result, stored_result)
        self.assertIs(scan_view.result, stored_result)
        self.assertEqual(len(scan_view.files_table.get_children()), 1)


if __name__ == "__main__":
    unittest.main()
