"""Testes da tela de organização com arquivos e relatórios temporários."""

from __future__ import annotations

import queue
import threading
import tempfile
import time
import tkinter as tk
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

import organizer
import reporter
from organizer import OrganizationResult
from scanner import ScanIssue, ScanResult, scan_directory
from ui.main_window import MainWindow
from ui.organize_view import OrganizationOutcome, OrganizationView


class OrganizationViewTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk não está disponível neste ambiente: {error}")
        self.root_destroyed = threading.Event()
        self.root.bind(
            "<Destroy>",
            lambda event: self.root_destroyed.set() if event.widget is self.root else None,
            add="+",
        )
        self.root.withdraw()
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root_directory = Path(self.temporary_directory.name)
        self.source_directory = self.root_directory / "origem"
        self.source_directory.mkdir()
        (self.source_directory / "a.jpg").write_bytes(b"1234")
        (self.source_directory / "b.pdf").write_bytes(b"123456")
        self.destination = self.root_directory / "Z_Organizados"
        self.reports_directory = self.destination / "Relatorios"
        self.scan_result = scan_directory(self.source_directory)
        self.outcomes: list[OrganizationOutcome] = []
        self.view: OrganizationView | None = None
        self.views: list[OrganizationView] = []

    def tearDown(self) -> None:
        for view in self.views:
            if view._worker is not None:
                view._worker.join(timeout=5)
                self.assertFalse(view._worker.is_alive(), "A thread de cópia não terminou")
        if hasattr(self, "root"):
            try:
                self.root.destroy()
            except tk.TclError:
                pass
        if hasattr(self, "temporary_directory"):
            self.temporary_directory.cleanup()

    def create_view(self, result: ScanResult | None = None) -> OrganizationView:
        self.view = OrganizationView(
            self.root,
            result,
            self.outcomes.append,
            destination_root=self.destination,
            reports_directory=self.reports_directory,
        )
        self.view.pack(fill="both", expand=True)
        self.views.append(self.view)
        self.root.update_idletasks()
        return self.view

    def wait_for(self, condition, timeout: float = 5.0) -> None:
        deadline = time.monotonic() + timeout
        while not condition():
            self.root.update()
            if time.monotonic() >= deadline:
                self.fail("A operação assíncrona não terminou dentro do prazo")
            time.sleep(0.005)
        self.root.update()

    def wait_for_root_destroy(self, timeout: float = 5.0) -> None:
        """Processa eventos até o root sinalizar sua destruição, sem consultá-lo depois."""
        deadline = time.monotonic() + timeout
        while not self.root_destroyed.is_set():
            self.root.update()
            if time.monotonic() >= deadline:
                self.fail("A janela não foi destruída dentro do prazo")

    def wait_for_completion(self, view: OrganizationView) -> None:
        self.wait_for(lambda: not view.is_organizing)
        self.assertIsNotNone(view._worker)
        assert view._worker is not None
        view._worker.join(timeout=1)
        self.assertFalse(view._worker.is_alive())

    def confirm(self):
        return patch(
            "ui.organize_view.messagebox.askyesno",
            new=lambda *_args, **_kwargs: True,
        )

    def test_without_scan_guides_user_to_scan(self) -> None:
        view = self.create_view()

        self.assertIn("Nenhuma varredura concluída", view.summary_label.cget("text"))
        self.assertIn("Faça uma varredura", view.status_label.cget("text"))
        self.assertEqual(view.start_button.cget("state"), "disabled")

    def test_default_destination_is_displayed_without_edit_control(self) -> None:
        view = OrganizationView(self.root, None, self.outcomes.append)
        view.pack(fill="both", expand=True)

        self.assertEqual(view.destination_label.cget("text"), "~/Z_Organizados")
        self.assertEqual(view.destination_label.winfo_class(), "Label")
        self.view = view

    def test_empty_scan_disables_organization(self) -> None:
        empty = ScanResult(self.source_directory, (), {}, 0, (), ())
        view = self.create_view(empty)

        self.assertIn("Nenhum arquivo foi encontrado", view.status_label.cget("text"))
        self.assertEqual(view.files_table.get_children(), ())
        self.assertEqual(view.start_button.cget("state"), "disabled")

    def test_displays_summary_categories_issues_and_destination(self) -> None:
        issue = ScanIssue(self.source_directory / "restrita", "acesso negado")
        result = replace(self.scan_result, issues=(issue,))
        view = self.create_view(result)

        self.assertIn("Arquivos encontrados: 2", view.summary_label.cget("text"))
        self.assertIn("10 B", view.summary_label.cget("text"))
        self.assertIn("Imagens: 1", view.category_label.cget("text"))
        self.assertIn("PDF: 1", view.category_label.cget("text"))
        self.assertIn(str(self.destination), view.destination_label.cget("text"))
        self.assertIn(str(issue.path), view.issues_text.get("1.0", "end"))
        self.assertEqual(len(view.files_table.get_children()), 2)

    def test_file_table_columns_adapt_to_narrow_and_wide_windows(self) -> None:
        self.root.geometry("528x600")
        self.root.deiconify()
        view = self.create_view(self.scan_result)
        self.root.update()
        columns = ("name", "category", "extension", "size", "path")
        narrow_widths = [int(view.files_table.column(column, "width")) for column in columns]

        self.assertGreaterEqual(narrow_widths[0], 110)
        self.assertGreaterEqual(narrow_widths[1], 105)
        self.assertGreaterEqual(narrow_widths[2], 70)
        self.assertGreaterEqual(narrow_widths[3], 80)
        self.assertGreaterEqual(narrow_widths[4], 220)
        self.assertGreater(sum(narrow_widths), view.files_table.winfo_width())
        self.assertLess(view.files_table.xview()[1], 1.0)
        self.assertEqual(view.files_table.heading("path", "text"), "Origem")
        first_item = view.files_table.get_children()[0]
        self.assertEqual(view.files_table.item(first_item, "values")[4], str(self.source_directory / "a.jpg"))

        self.root.geometry("900x900")
        self.root.update()
        wide_widths = [int(view.files_table.column(column, "width")) for column in columns]
        self.assertGreater(wide_widths[0], narrow_widths[0])
        self.assertGreater(wide_widths[4], narrow_widths[4])
        self.assertLessEqual(sum(wide_widths), view.files_table.winfo_width())

    def test_declined_confirmation_does_not_start_copy(self) -> None:
        view = self.create_view(self.scan_result)
        with patch("ui.organize_view.messagebox.askyesno", return_value=False) as confirm:
            with patch("ui.organize_view.organize_files") as organize:
                view.start_organization()

        confirm.assert_called_once()
        confirm.reset_mock()
        organize.assert_not_called()
        self.assertFalse(view.is_organizing)

    def test_successful_copy_runs_in_worker_updates_progress_and_saves_report(self) -> None:
        view = self.create_view(self.scan_result)
        main_thread_id = threading.get_ident()
        worker_thread_ids: list[int] = []
        progress_thread_ids: list[int] = []
        progress_events: list[tuple[int, int, str | None]] = []
        original_organize = organizer.organize_files
        original_display_progress = view._display_progress

        def observed_organize(scan, destination, callback):
            worker_thread_ids.append(threading.get_ident())
            return original_organize(scan, destination, callback)

        def observed_display_progress(*args):
            progress_thread_ids.append(threading.get_ident())
            progress_events.append(args)
            return original_display_progress(*args)

        with (
            self.confirm(),
            patch("ui.organize_view.organize_files", side_effect=observed_organize),
            patch.object(view, "_display_progress", side_effect=observed_display_progress),
        ):
            view.start_organization()
            self.wait_for_completion(view)

        self.assertNotEqual(worker_thread_ids, [main_thread_id])
        self.assertTrue(worker_thread_ids)
        self.assertNotIn(main_thread_id, worker_thread_ids)
        self.assertTrue(progress_thread_ids)
        self.assertEqual(set(progress_thread_ids), {main_thread_id})
        self.assertEqual(progress_events[-1][0:2], (2, 2))
        self.assertEqual(view.organization_result.copied_count, 2)
        self.assertEqual(view.organization_result.failure_count, 0)
        self.assertEqual(view.organization_result.total_size_bytes, 10)
        self.assertTrue(view.report_path.is_file())
        self.assertIn("Relatório:", view.status_label.cget("text"))
        self.assertTrue((self.destination / "Imagens" / "a.jpg").is_file())
        self.assertTrue((self.destination / "PDF" / "b.pdf").is_file())
        self.assertTrue((self.source_directory / "a.jpg").is_file())
        self.assertEqual(len(self.outcomes), 1)

    def test_individual_copy_failure_is_reported_without_stopping_other_files(self) -> None:
        view = self.create_view(self.scan_result)
        original_copy = organizer.shutil.copy2

        def fail_first(source, destination, *args, **kwargs):
            if Path(source).name == "a.jpg":
                raise PermissionError("acesso negado no teste")
            return original_copy(source, destination, *args, **kwargs)

        with self.confirm(), patch.object(organizer.shutil, "copy2", side_effect=fail_first):
            view.start_organization()
            self.wait_for_completion(view)

        self.assertEqual(view.organization_result.copied_count, 1)
        self.assertEqual(view.organization_result.failure_count, 1)
        self.assertTrue((self.destination / "PDF" / "b.pdf").is_file())
        self.assertIn("acesso negado", view.report_path.read_text(encoding="utf-8"))

    def test_global_failure_does_not_generate_copy_report(self) -> None:
        view = self.create_view(self.scan_result)
        with self.confirm(), patch(
            "ui.organize_view.organize_files",
            side_effect=ValueError("destino não pode ser validado"),
        ), patch("ui.organize_view.save_report") as save:
            view.start_organization()
            self.wait_for_completion(view)

        save.assert_not_called()
        self.assertIsNone(view.organization_result)
        self.assertIn("destino não pode ser validado", view.fatal_error)
        self.assertIsNone(view.report_path)
        self.assertEqual(len(self.outcomes), 1)
        self.assertEqual(self.outcomes[0].fatal_error, view.fatal_error)

    def test_report_save_failure_keeps_successful_copy_result(self) -> None:
        view = self.create_view(self.scan_result)
        with self.confirm(), patch(
            "ui.organize_view.save_report", side_effect=PermissionError("relatório sem permissão")
        ):
            view.start_organization()
            self.wait_for_completion(view)

        self.assertEqual(view.organization_result.copied_count, 2)
        self.assertIsNone(view.report_path)
        self.assertIn("relatório sem permissão", view.report_error)
        self.assertIn("Falha no relatório", view.status_label.cget("text"))
        self.assertTrue((self.destination / "Imagens" / "a.jpg").is_file())

    def test_blocks_concurrent_and_repeated_organization_for_same_scan(self) -> None:
        view = self.create_view(self.scan_result)
        entered = threading.Event()
        release = threading.Event()
        outcome = OrganizationResult(self.destination, (), ())
        confirmation_count = 0

        def confirm(*_args, **_kwargs):
            """Confirma sem reter parent ou argumentos Tkinter no worker."""
            nonlocal confirmation_count
            confirmation_count += 1
            return True

        def slow_organize(*args):
            entered.set()
            release.wait(timeout=3)
            return outcome

        with patch("ui.organize_view.messagebox.askyesno", new=confirm), patch(
            "ui.organize_view.organize_files", new=slow_organize
        ):
            view.start_organization()
            self.assertTrue(entered.wait(timeout=2))
            view.start_organization()
            self.assertEqual(confirmation_count, 1)
            self.assertTrue(view.is_organizing)
            release.set()
            self.wait_for_completion(view)
            view.start_organization()

        self.assertEqual(confirmation_count, 1)
        self.assertEqual(len(self.outcomes), 1)
        self.assertEqual(view.start_button.cget("state"), "disabled")

    def test_view_destruction_clears_callback_and_waits_for_no_ui_work(self) -> None:
        view = self.create_view(self.scan_result)
        entered = threading.Event()
        release = threading.Event()

        def slow_organize(scan, destination, callback):
            callback(1, len(scan.files), scan.files[0].path)
            entered.set()
            release.wait(timeout=3)
            callback(len(scan.files), len(scan.files), scan.files[-1].path)
            return OrganizationResult(self.destination, (), ())

        with self.confirm(), patch("ui.organize_view.organize_files", side_effect=slow_organize):
            view.start_organization()
            self.assertTrue(entered.wait(timeout=2))
            view.destroy()
            self.assertTrue(view._destroyed)
            self.assertIsNone(view.on_complete)
            self.assertFalse(hasattr(view, "start_button"))
            release.set()
            self.assertIsNotNone(view._worker)
            view._worker.join(timeout=4)
            self.assertFalse(view._worker.is_alive())

    def test_main_window_shares_and_preserves_latest_scan_result(self) -> None:
        with patch("ui.dashboard.list_reports", return_value=[]):
            window = MainWindow(self.root)
        window._record_scan_result(self.scan_result)
        window.show_page("organize")
        view = window.organization_view
        self.assertIsNotNone(view)
        assert view is not None
        self.assertIs(view.scan_result, self.scan_result)

        window.show_page("scan")
        window.show_page("organize")
        self.assertIs(window.organization_view, view)
        self.assertIs(view.scan_result, self.scan_result)

        newer_result = replace(self.scan_result, issues=(ScanIssue(self.source_directory, "aviso"),))
        window._record_scan_result(newer_result)
        self.assertIs(view.scan_result, newer_result)

    def test_new_scan_preserves_last_partial_organization_in_memory(self) -> None:
        with patch("ui.dashboard.list_reports", return_value=[]):
            window = MainWindow(self.root)
        copied = organizer.CopiedFile(
            self.source_directory / "a.jpg",
            self.destination / "Imagens" / "a.jpg",
            4,
        )
        failure = organizer.CopyFailure(
            self.source_directory / "b.pdf",
            self.destination / "Documentos" / "b.pdf",
            "falha parcial",
        )
        organization = OrganizationResult(self.destination, (copied,), (failure,))
        window._record_organization_outcome(OrganizationOutcome(organization, None, "falha JSON", None))
        organization_time = window.organization_completed_at

        window._record_scan_result(self.scan_result)

        self.assertIs(window.organization_result, organization)
        self.assertEqual(window.organization_result.copied_count, 1)
        self.assertEqual(window.organization_result.failure_count, 1)
        self.assertEqual(window.organization_completed_at, organization_time)

    def test_window_close_is_deferred_until_copy_and_report_finish(self) -> None:
        with patch("ui.dashboard.list_reports", return_value=[]):
            window = MainWindow(self.root)
        window._record_scan_result(self.scan_result)
        window.show_page("organize")
        view = window.organization_view
        assert view is not None
        self.views.append(view)
        entered = threading.Event()
        release = threading.Event()

        def slow_organize(*args):
            entered.set()
            release.wait(timeout=3)
            return OrganizationResult(self.destination, (), ())

        with self.confirm(), patch(
            "ui.organize_view.organize_files", side_effect=slow_organize
        ), patch(
            "ui.organize_view.save_report", return_value=self.reports_directory / "report.json"
        ), patch("ui.main_window.messagebox.showinfo") as notice:
            view.start_organization()
            self.assertTrue(entered.wait(timeout=2))
            window._request_close()
            self.assertTrue(window._close_after_organization)
            self.assertTrue(self.root.winfo_exists())
            self.assertFalse(self.root_destroyed.is_set())
            notice.assert_called_once()
            notice.reset_mock()
            release.set()
            self.wait_for_root_destroy()
        self.assertFalse(view.is_organizing)
        self.assertIs(window.organization_result, view.organization_result)
        self.assertEqual(
            window.organization_report_path,
            self.reports_directory / "report.json",
        )


class OrganizationWorkerTests(unittest.TestCase):
    """Testa o worker e o Reporter sem exigir uma raiz Tk."""

    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root_directory = Path(self.temporary_directory.name)
        self.source_directory = self.root_directory / "origem"
        self.source_directory.mkdir()
        (self.source_directory / "a.jpg").write_bytes(b"1234")
        (self.source_directory / "b.pdf").write_bytes(b"123456")
        self.destination = self.root_directory / "Z_Organizados"
        self.reports_directory = self.destination / "Relatorios"
        self.scan_result = scan_directory(self.source_directory)

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_progress_queue_keeps_only_the_latest_update(self) -> None:
        messages: queue.Queue[tuple[str, object]] = queue.Queue(maxsize=2)
        OrganizationView._publish_progress(messages, 1, 2, self.source_directory / "a.jpg")
        OrganizationView._publish_progress(messages, 2, 2, self.source_directory / "b.pdf")

        self.assertEqual(messages.qsize(), 1)
        kind, payload = messages.get_nowait()
        self.assertEqual(kind, "progress")
        self.assertEqual(payload, (2, 2, str(self.source_directory / "b.pdf")))

    def run_worker(self) -> tuple[list[tuple[str, object]], int, int]:
        messages: queue.Queue[tuple[str, object]] = queue.Queue()
        main_thread_id = threading.get_ident()
        worker = threading.Thread(
            target=OrganizationView._run_organization,
            args=(self.scan_result, self.destination, self.reports_directory, messages),
        )
        worker.start()
        events: list[tuple[str, object]] = []
        while not events or events[-1][0] != "done":
            events.append(messages.get(timeout=4))
        worker.join(timeout=1)
        self.assertFalse(worker.is_alive())
        assert worker.ident is not None
        return events, main_thread_id, worker.ident

    def test_worker_copies_and_saves_report_from_secondary_thread(self) -> None:
        issue = ScanIssue(self.source_directory / "restrita", "acesso negado")
        self.scan_result = replace(self.scan_result, issues=(issue,))
        events, main_thread_id, worker_thread_id = self.run_worker()
        progress = [payload for kind, payload in events if kind == "progress"]
        outcome = events[-1][1]
        self.assertIsInstance(outcome, OrganizationOutcome)
        assert isinstance(outcome, OrganizationOutcome)

        self.assertTrue(progress)
        self.assertEqual(progress[-1][0:2], (2, 2))
        self.assertNotEqual(worker_thread_id, main_thread_id)
        self.assertIsNotNone(outcome.result)
        self.assertIsNotNone(outcome.report_path)
        self.assertEqual(outcome.result.copied_count, 2)
        self.assertTrue(outcome.report_path.is_file())
        self.assertEqual(
            reporter.read_report(outcome.report_path)["scan_issues"],
            [{"path": str(issue.path), "message": issue.message}],
        )

    def test_worker_global_failure_does_not_save_report(self) -> None:
        with patch("ui.organize_view.organize_files", side_effect=ValueError("destino inválido")):
            events, _, _ = self.run_worker()

        outcome = events[-1][1]
        self.assertIsInstance(outcome, OrganizationOutcome)
        assert isinstance(outcome, OrganizationOutcome)
        self.assertIsNone(outcome.result)
        self.assertIsNone(outcome.report_path)
        self.assertIsNotNone(outcome.fatal_error)
        self.assertIn("destino inválido", outcome.fatal_error)
        self.assertFalse(self.reports_directory.exists())

    def test_worker_report_save_failure_retains_copy_result(self) -> None:
        with patch(
            "ui.organize_view.save_report", side_effect=PermissionError("sem permissão")
        ):
            events, _, _ = self.run_worker()

        outcome = events[-1][1]
        self.assertIsInstance(outcome, OrganizationOutcome)
        assert isinstance(outcome, OrganizationOutcome)
        self.assertIsNotNone(outcome.result)
        self.assertEqual(outcome.result.copied_count, 2)
        self.assertIsNone(outcome.report_path)
        self.assertIsNotNone(outcome.report_error)
        self.assertIn("sem permissão", outcome.report_error)
        self.assertTrue((self.destination / "Imagens" / "a.jpg").is_file())


if __name__ == "__main__":
    unittest.main()
