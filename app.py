"""Ponto de entrada do Z | File Organizer."""

import tkinter as tk

from ui.main_window import MainWindow


def main() -> None:
    root = tk.Tk(className="ZFileOrganizer")
    MainWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
