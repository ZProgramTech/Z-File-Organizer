"""Testes do Dashboard com relatórios e arquivos temporários."""

from __future__ import annotations

import json
import tempfile
import tkinter as tk
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from organizer import CopyFailure, CopiedFile, OrganizationResult
from scanner import ScanIssue, scan_directory
from ui.dashboard import Dashboard
from ui.main_window import MainWindow
from ui.organize_view import OrganizationView


class DashboardTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk não está disponível neste ambiente: {error}")
        self.root.withdraw()
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.directory = Path(self.temporary_directory.name)
        self.navigation: list[str] = []

    def tearDown(self) -> None:
        if hasattr(self, "root"):
            self.root.destroy()
        if hasattr(self, "temporary_directory"):
            self.temporary_directory.cleanup()

    def make_report(self, name: str, *, found: int, copied: int, failures: int) -> Path:
        path = self.directory / name
        report = {
            "execution": {
                "date": name.removesuffix(".json"),
                "start_time": "09:00:00",
                "end_time": "09:01:00",
                "duration_seconds": 60,
            },
            "summary": {
                "files_found": found,
                "files_copied": copied,
                "failures": failures,
                "total_size_bytes": copied * 10,
            },
            "categories": {"PDF": copied},
            "copied_files": [],
            "errors": [],
        }
        path.write_text(json.dumps(report), encoding="utf-8")
        return path

    def show_dashboard(self) -> Dashboard:
        dashboard = Dashboard(self.root, self.navigation.append)
        dashboard.pack(fill="both", expand=True)
        self.root.update_idletasks()
        return dashboard

    def show_dashboard_at(self, width: int, height: int = 600) -> Dashboard:
        window = MainWindow(self.root)
        if window._maximize_after_id is not None:
            self.root.after_cancel(window._maximize_after_id)
            window._maximize_after_id = None
        self.root.geometry(f"{width}x{height}+0+0")
        self.root.deiconify()
        self.root.update_idletasks()
        self.root.update()
        return window.dashboard

    def test_empty_reports_show_empty_state_without_fake_numbers(self) -> None:
        with patch("ui.dashboard.list_reports", return_value=[]):
            dashboard = self.show_dashboard()

        self.assertIn("Ainda não há varreduras", dashboard.latest_details.cget("text"))
        self.assertIn("Ainda não há organizações", dashboard.organization_details.cget("text"))
        self.assertEqual(dashboard.metric_values["files_found"].cget("text"), "—")
        self.assertEqual(dashboard.activity_labels, [])

    def test_destroy_releases_widget_and_navigation_references(self) -> None:
        with patch("ui.dashboard.list_reports", return_value=[]):
            dashboard = self.show_dashboard()

        dashboard.destroy()

        self.assertIsNone(dashboard.on_navigate)
        self.assertEqual(dashboard.metric_values, {})
        self.assertEqual(dashboard.activity_labels, [])
        self.assertFalse(hasattr(dashboard, "scan_button"))

    def test_reads_valid_report_and_uses_latest_execution_only(self) -> None:
        older = self.make_report("2026-01-01.json", found=900, copied=800, failures=70)
        latest = self.make_report("2026-02-01.json", found=12, copied=10, failures=2)
        with patch("ui.dashboard.list_reports", return_value=[latest, older]):
            dashboard = self.show_dashboard()

        self.assertEqual(dashboard.metric_values["files_copied"].cget("text"), "10")
        self.assertEqual(dashboard.metric_values["failures"].cget("text"), "2")
        self.assertIn("Arquivos copiados: 10", dashboard.organization_details.cget("text"))
        self.assertIn("Data: 2026-02-01", dashboard.organization_details.cget("text"))
        self.assertEqual(dashboard.metric_values["files_found"].cget("text"), "—")

    def test_shows_at_most_five_recent_activities_in_reporter_order(self) -> None:
        reports = [
            self.make_report(f"2026-02-0{day}.json", found=day, copied=day - 1, failures=0)
            for day in range(1, 7)
        ]
        ordered = list(reversed(reports))
        with patch("ui.dashboard.list_reports", return_value=ordered):
            dashboard = self.show_dashboard()

        self.assertEqual(len(dashboard.activity_labels), 5)
        self.assertIn("2026-02-06", dashboard.activity_labels[0].cget("text"))
        self.assertNotIn("2026-02-01", " ".join(label.cget("text") for label in dashboard.activity_labels))

    def test_activity_label_configure_updates_its_wraplength(self) -> None:
        report = self.make_report("2026-02-01.json", found=4, copied=3, failures=0)
        with patch("ui.dashboard.list_reports", return_value=[report]):
            dashboard = self.show_dashboard_at(900)

        label = dashboard.activity_labels[0]
        label.configure(wraplength=520)
        width = label.winfo_width()
        label.event_generate(
            "<Configure>",
            width=width,
            height=label.winfo_height(),
        )
        self.root.update()

        self.assertEqual(int(label.cget("wraplength")), max(100, width - 16))

    def test_activity_label_does_not_reconfigure_an_unchanged_wraplength(self) -> None:
        report = self.make_report("2026-02-01.json", found=4, copied=3, failures=0)
        with patch("ui.dashboard.list_reports", return_value=[report]):
            dashboard = self.show_dashboard_at(900)

        label = dashboard.activity_labels[0]
        width = label.winfo_width()
        wraplength = max(100, width - 16)
        label.configure(wraplength=wraplength)
        event = SimpleNamespace(widget=label, width=width)
        with patch.object(label, "configure") as configure:
            Dashboard._resize_activity_label(event)

        configure.assert_not_called()

    def test_empty_activity_state_updates_its_wraplength_when_resized(self) -> None:
        with patch("ui.dashboard.list_reports", return_value=[]):
            dashboard = self.show_dashboard_at(900)

        empty_label = dashboard.recent_list.winfo_children()[0]
        empty_label.configure(wraplength=360)
        width = empty_label.winfo_width()
        empty_label.event_generate(
            "<Configure>",
            width=width,
            height=empty_label.winfo_height(),
        )
        self.root.update()

        self.assertEqual(int(empty_label.cget("wraplength")), max(100, width - 16))

    def test_skips_invalid_report_and_shows_discreet_notice(self) -> None:
        invalid = self.directory / "invalid.json"
        invalid.write_text("{ inválido", encoding="utf-8")
        valid = self.make_report("2026-03-01.json", found=3, copied=2, failures=1)
        with patch("ui.dashboard.list_reports", return_value=[invalid, valid]):
            dashboard = self.show_dashboard()

        self.assertEqual(dashboard.metric_values["files_copied"].cget("text"), "2")
        self.assertIn("relatórios foram ignorados", dashboard.notice.cget("text"))

    def test_all_invalid_reports_show_empty_state_and_warning(self) -> None:
        invalid = self.directory / "invalid.json"
        invalid.write_text("{ inválido", encoding="utf-8")
        with patch("ui.dashboard.list_reports", return_value=[invalid]):
            dashboard = self.show_dashboard()

        self.assertIn("Ainda não há varreduras", dashboard.latest_details.cget("text"))
        self.assertEqual(dashboard.metric_values["files_found"].cget("text"), "—")
        self.assertIn("não puderam ser lidos", dashboard.notice.cget("text"))

    def test_displays_independent_in_memory_scan_and_organization_results(self) -> None:
        source = self.directory / "scan"
        source.mkdir()
        (source / "imagem.jpg").write_bytes(b"1234")
        scan_result = scan_directory(source)
        scan_result = scan_result.__class__(
            scan_result.root,
            scan_result.files,
            scan_result.category_counts,
            scan_result.total_size_bytes,
            scan_result.unknown_extensions,
            (ScanIssue(source / "restrito", "acesso negado"),),
        )
        organization_result = OrganizationResult(
            self.directory / "destino",
            (CopiedFile(source / "imagem.jpg", self.directory / "destino" / "imagem.jpg", 4),),
            (CopyFailure(source / "falha.pdf", None, "falha"),),
        )
        scan_time = datetime(2026, 12, 15, 10, 0, 0)
        organization_time = datetime(2026, 12, 15, 10, 5, 0)
        with patch("ui.dashboard.list_reports", return_value=[]):
            dashboard = Dashboard(
                self.root,
                self.navigation.append,
                scan_result=scan_result,
                scan_completed_at=scan_time,
                organization_result=organization_result,
                organization_completed_at=organization_time,
            )

        self.assertIn("Arquivos encontrados: 1", dashboard.latest_details.cget("text"))
        self.assertIn("Tamanho total: 4 B", dashboard.latest_details.cget("text"))
        self.assertIn("Problemas de acesso: 1", dashboard.latest_details.cget("text"))
        self.assertIn("2026-12-15 10:00:00", dashboard.latest_details.cget("text"))
        self.assertIn("Arquivos copiados: 1", dashboard.organization_details.cget("text"))
        self.assertIn("Falhas de cópia: 1", dashboard.organization_details.cget("text"))
        self.assertIn("2026-12-15 10:05:00", dashboard.organization_details.cget("text"))

    def test_in_memory_organization_overrides_persisted_fallback(self) -> None:
        older = self.make_report("2026-01-01.json", found=5, copied=3, failures=1)
        in_memory = OrganizationResult(self.directory / "destino", (), ())
        with patch("ui.dashboard.list_reports", return_value=[older]):
            dashboard = Dashboard(
                self.root,
                self.navigation.append,
                organization_result=in_memory,
                organization_completed_at=datetime(2026, 12, 15, 11, 0, 0),
            )

        self.assertIn("Arquivos copiados: 0", dashboard.organization_details.cget("text"))
        self.assertNotIn("Data: 2026-01-01", dashboard.organization_details.cget("text"))

    def test_navigation_shortcuts_select_scan_and_history(self) -> None:
        with patch("ui.dashboard.list_reports", return_value=[]):
            dashboard = self.show_dashboard()

        dashboard.scan_button.invoke()
        dashboard.history_button.invoke()
        self.assertEqual(self.navigation, ["scan", "history"])

    def test_minimum_width_uses_narrow_column_ratio_and_keeps_metrics_in_one_row(self) -> None:
        with patch("ui.dashboard.list_reports", return_value=[]):
            dashboard = self.show_dashboard_at(900, 600)

        lower = dashboard.latest_card.master
        self.assertTrue(dashboard._narrow_layout)
        self.assertEqual(lower.grid_columnconfigure(0, "weight"), 3)
        self.assertEqual(lower.grid_columnconfigure(1, "weight"), 2)
        self.assertGreater(dashboard.latest_card.winfo_width(), dashboard.recent_list.master.winfo_width() * 0.55)

        metric_cards = [value.master for value in dashboard.metric_values.values()]
        self.assertEqual(len(metric_cards), 3)
        self.assertEqual(len({card.winfo_y() for card in metric_cards}), 1)
        ordered = sorted(metric_cards, key=lambda card: card.winfo_x())
        for left, right in zip(ordered, ordered[1:]):
            self.assertLessEqual(left.winfo_x() + left.winfo_width(), right.winfo_x())

    def test_wide_window_preserves_original_column_ratio(self) -> None:
        with patch("ui.dashboard.list_reports", return_value=[]):
            dashboard = self.show_dashboard_at(1600, 900)

        lower = dashboard.latest_card.master
        self.assertFalse(dashboard._narrow_layout)
        self.assertEqual(lower.grid_columnconfigure(0, "weight"), 1)
        self.assertEqual(lower.grid_columnconfigure(1, "weight"), 2)
        self.assertLess(dashboard.latest_card.winfo_width(), dashboard.recent_list.master.winfo_width())

    def test_column_layout_uses_hysteresis_near_the_width_threshold(self) -> None:
        with patch("ui.dashboard.list_reports", return_value=[]):
            dashboard = self.show_dashboard_at(1600, 900)

        lower = dashboard.latest_card.master
        dashboard._resize_lower_cards(SimpleNamespace(width=803, widget=lower))
        self.assertTrue(dashboard._narrow_layout)
        self.assertEqual(lower.grid_columnconfigure(0, "weight"), 3)
        dashboard._resize_lower_cards(SimpleNamespace(width=820, widget=lower))
        self.assertTrue(dashboard._narrow_layout)
        self.assertEqual(lower.grid_columnconfigure(0, "weight"), 3)
        dashboard._resize_lower_cards(SimpleNamespace(width=837, widget=lower))
        self.assertFalse(dashboard._narrow_layout)
        self.assertEqual(lower.grid_columnconfigure(0, "weight"), 1)

    def test_minimum_width_wraps_long_text_and_keeps_five_activities_and_buttons_inside_cards(self) -> None:
        reports = [
            self.make_report(
                f"2026-02-0{day}.json",
                found=987654,
                copied=876543,
                failures=123456,
            )
            for day in range(1, 6)
        ]
        with patch("ui.dashboard.list_reports", return_value=list(reversed(reports))):
            dashboard = self.show_dashboard_at(900, 600)
        self.root.update_idletasks()
        self.root.update()

        latest_card = dashboard.latest_card
        recent_card = dashboard.recent_list.master
        self.assertEqual(len(dashboard.activity_labels), 5)
        self.assertLessEqual(
            dashboard.latest_details.winfo_rootx() + dashboard.latest_details.winfo_width(),
            latest_card.winfo_rootx() + latest_card.winfo_width(),
        )
        for label in dashboard.activity_labels:
            self.assertLessEqual(
                label.winfo_rootx() + label.winfo_width(),
                recent_card.winfo_rootx() + recent_card.winfo_width(),
            )
            self.assertLessEqual(
                label.winfo_rooty() + label.winfo_height(),
                recent_card.winfo_rooty() + recent_card.winfo_height(),
            )

        actions = dashboard.scan_button.master
        details_bottom = (
            dashboard.organization_details.winfo_rooty()
            + dashboard.organization_details.winfo_height()
        )
        self.assertGreaterEqual(actions.winfo_rooty(), details_bottom)
        self.assertLessEqual(actions.winfo_rooty() - details_bottom, 24)
        self.assertLessEqual(
            dashboard.history_button.winfo_rooty() + dashboard.history_button.winfo_height(),
            latest_card.winfo_rooty() + latest_card.winfo_height(),
        )

    def test_main_window_integrates_dashboard_and_organization_page(self) -> None:
        with patch("ui.dashboard.list_reports", return_value=[]):
            window = MainWindow(self.root)

        self.assertIsInstance(window.page_area.winfo_children()[0], Dashboard)
        window.show_page("organize")
        self.assertEqual(window.current_page, "organize")
        self.assertNotIsInstance(window.page_area.winfo_children()[0], Dashboard)
        organization_view = window.page_area.winfo_children()[0]
        self.assertIsInstance(organization_view, OrganizationView)
        self.assertIn("Nenhuma varredura concluída", organization_view.summary_label.cget("text"))


if __name__ == "__main__":
    unittest.main()
