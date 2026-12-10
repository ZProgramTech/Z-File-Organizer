"""Testes da tela Sobre e de sua integração à navegação."""

from __future__ import annotations

import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import version
from ui.about_view import AboutView
from ui.dashboard import Dashboard
from ui.history_view import HistoryView
from ui.main_window import MainWindow
from ui.organize_view import OrganizationView
from ui.scan_view import ScanView


class AboutViewTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk não está disponível neste ambiente: {error}")
        self.root.withdraw()
        self.window: MainWindow | None = None

    def tearDown(self) -> None:
        if hasattr(self, "root"):
            if self.window is not None and self.window._maximize_after_id is not None:
                self.window._cancel_pending_maximize(SimpleNamespace(widget=self.root))
            self.root.destroy()

    def create_window(self) -> MainWindow:
        window = MainWindow(self.root)
        self.window = window
        return window

    def test_about_view_displays_content_and_central_version(self) -> None:
        view = AboutView(self.root)
        view.pack(fill="both", expand=True)

        self.assertEqual(view.app_name_label.cget("text"), "Z | File Organizer")
        self.assertEqual(
            view.version_label.cget("text"),
            f"Versão {version.__version__}",
        )
        self.assertEqual(
            view.description_label.cget("text"),
            "Analisa e organiza arquivos por categoria, preservando os originais.",
        )
        technologies = view.technologies_label.cget("text")
        self.assertIn("Python 3.12", technologies)
        self.assertIn("Tkinter", technologies)

    def test_sidebar_opens_about_view(self) -> None:
        with patch("ui.dashboard.list_reports", return_value=[]):
            window = self.create_window()
            window.sidebar.navigation_buttons["about"].invoke()

        self.assertEqual(window.current_page, "about")
        self.assertEqual(window.sidebar.active_page, "about")
        self.assertIsInstance(window.about_view, AboutView)
        self.assertIs(window.page_area.winfo_children()[0], window.about_view)

    def test_sidebar_navigates_from_about_to_existing_pages(self) -> None:
        expected_views = {
            "dashboard": Dashboard,
            "scan": ScanView,
            "organize": OrganizationView,
            "history": HistoryView,
        }
        with patch("ui.dashboard.list_reports", return_value=[]), patch(
            "ui.history_view.list_reports", return_value=[]
        ):
            window = self.create_window()
            window.sidebar.navigation_buttons["about"].invoke()
            self.assertEqual(window.current_page, "about")
            self.assertEqual(window.sidebar.active_page, "about")

            for page_id, expected_view in expected_views.items():
                window.sidebar.navigation_buttons[page_id].invoke()
                displayed_widgets = [
                    widget
                    for widget in window.page_area.winfo_children()
                    if widget.winfo_manager() == "grid"
                ]

                self.assertEqual(window.current_page, page_id)
                self.assertEqual(window.sidebar.active_page, page_id)
                self.assertEqual(len(displayed_widgets), 1)
                self.assertIsInstance(displayed_widgets[0], expected_view)


if __name__ == "__main__":
    unittest.main()
