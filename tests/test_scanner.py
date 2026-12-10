"""Testes do motor de varredura usando apenas arquivos temporários."""

from __future__ import annotations

import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scanner import classify_extension, scan_directory


class ScannerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def make_file(self, relative_path: str, content: bytes = b"test") -> Path:
        """Cria arquivo descartável dentro da pasta temporária do teste."""
        path = self.root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def test_classifies_image(self) -> None:
        self.make_file("foto.png")
        result = scan_directory(self.root)
        self.assertEqual(result.files[0].category, "Imagens")
        self.assertEqual(result.category_counts["Imagens"], 1)

    def test_classifies_pdf(self) -> None:
        self.make_file("arquivo.pdf")
        self.assertEqual(scan_directory(self.root).files[0].category, "PDF")

    def test_classifies_iso(self) -> None:
        self.make_file("imagem.iso")
        self.assertEqual(scan_directory(self.root).files[0].category, "ISO")

    def test_identifies_file_without_extension(self) -> None:
        self.make_file("LEIA-ME")
        result = scan_directory(self.root)
        self.assertIsNone(result.files[0].extension)
        self.assertEqual(result.files[0].category, "Sem extensão")
        self.assertEqual(len(result.no_extension_files), 1)

    def test_identifies_unknown_extension(self) -> None:
        self.make_file("dados.xyzq")
        result = scan_directory(self.root)
        self.assertEqual(result.files[0].category, "Outros")
        self.assertEqual(result.unknown_extensions, ("xyzq",))

    def test_extension_matching_is_case_insensitive(self) -> None:
        self.make_file("FOTO.JpG")
        result = scan_directory(self.root)
        self.assertEqual(result.files[0].extension, "jpg")
        self.assertEqual(result.files[0].category, "Imagens")
        self.assertEqual(classify_extension(".PDF"), "PDF")

    def test_ignores_hidden_directories_and_files(self) -> None:
        self.make_file(".privado/segredo.pdf")
        self.make_file(".arquivo")
        self.make_file("visivel.txt")
        result = scan_directory(self.root)
        self.assertEqual([file.path.name for file in result.files], ["visivel.txt"])

    def test_ignores_technical_directories(self) -> None:
        for name in (".cache", ".config", ".local", ".git", "node_modules", "venv", ".venv", "Z_Organizados"):
            self.make_file(f"{name}/ignorado.pdf")
        self.make_file("documentos/visivel.pdf")
        result = scan_directory(self.root)
        self.assertEqual(len(result.files), 1)
        self.assertEqual(result.files[0].path.name, "visivel.pdf")

    def test_ignores_python_virtual_environments_and_scans_other_directories(self) -> None:
        self.make_file("venv/lib/python/site-packages/ignorado.py")
        self.make_file(".venv/lib/python/site-packages/oculto.py")
        visible = self.make_file("projetos/visivel.py")

        result = scan_directory(self.root)

        self.assertEqual([item.path for item in result.files], [visible])
        self.assertEqual(result.category_counts["Outros"], 1)

    def test_does_not_follow_symbolic_links(self) -> None:
        target = self.root / "alvo"
        target.mkdir()
        (target / "real.txt").write_text("temporário", encoding="utf-8")
        link = self.root / "atalho"
        try:
            link.symlink_to(target, target_is_directory=True)
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"Links simbólicos indisponíveis: {error}")
        result = scan_directory(self.root)
        self.assertEqual(len(result.files), 1)
        self.assertEqual(result.files[0].path.name, "real.txt")

    def test_permission_error_does_not_stop_other_directories(self) -> None:
        denied = self.root / "bloqueada"
        denied.mkdir()
        self.make_file("ok/visivel.txt")
        original_iterdir = Path.iterdir

        def guarded_iterdir(path: Path):
            if path == denied:
                raise PermissionError("acesso negado no teste")
            return original_iterdir(path)

        with patch.object(Path, "iterdir", guarded_iterdir):
            result = scan_directory(self.root)
        self.assertEqual([file.path.name for file in result.files], ["visivel.txt"])
        self.assertTrue(any(issue.path == denied for issue in result.issues))

    def test_ignores_windows_hidden_file_attribute(self) -> None:
        hidden_file = self.make_file("janela.txt")
        self.make_file("visivel.txt")
        original_stat = Path.stat

        def mocked_stat(path: Path, *, follow_symlinks: bool = True):
            if path == hidden_file:
                return SimpleNamespace(
                    st_mode=stat.S_IFREG | 0o600,
                    st_size=4,
                    st_file_attributes=0x2,
                )
            return original_stat(path, follow_symlinks=follow_symlinks)

        with patch.object(Path, "stat", mocked_stat):
            result = scan_directory(self.root)
        self.assertEqual([file.path.name for file in result.files], ["visivel.txt"])

    def test_ignores_windows_hidden_directory_attribute(self) -> None:
        hidden_directory = self.root / "pasta_oculta"
        hidden_directory.mkdir()
        (hidden_directory / "segredo.pdf").write_bytes(b"test")
        self.make_file("visivel.pdf")
        original_stat = Path.stat

        def mocked_stat(path: Path, *, follow_symlinks: bool = True):
            if path == hidden_directory:
                return SimpleNamespace(
                    st_mode=stat.S_IFDIR | 0o700,
                    st_size=0,
                    st_file_attributes=0x2,
                )
            return original_stat(path, follow_symlinks=follow_symlinks)

        with patch.object(Path, "stat", mocked_stat):
            result = scan_directory(self.root)
        self.assertEqual([file.path.name for file in result.files], ["visivel.pdf"])

    def test_counts_and_total_size(self) -> None:
        self.make_file("a.png", b"123")
        self.make_file("b.pdf", b"12345")
        result = scan_directory(self.root)
        self.assertEqual(result.total_size_bytes, 8)
        self.assertEqual(result.category_counts["Imagens"], 1)
        self.assertEqual(result.category_counts["PDF"], 1)


if __name__ == "__main__":
    unittest.main()
