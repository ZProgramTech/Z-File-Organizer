"""Testes do organizer usando exclusivamente arquivos temporários."""

from __future__ import annotations

import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import organizer
from organizer import (
    copy_file,
    create_category_directory,
    get_destination_path,
    get_unique_destination,
    organize_files,
)
from scanner import ScanResult, ScannedFile, scan_directory


class OrganizerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.source_root = self.root / "origem"
        self.source_root.mkdir()
        self.destination = self.root / "Z_Organizados"

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def make_file(self, name: str, data: bytes = b"conteudo temporario") -> Path:
        path = self.source_root / name
        path.write_bytes(data)
        return path

    def scan_sources(self):
        return scan_directory(self.source_root)

    def create_windows_junction(self, junction: Path, target: Path) -> None:
        command = subprocess.list2cmdline(["mklink", "/J", str(junction), str(target)])
        result = subprocess.run(
            ["cmd.exe", "/d", "/c", command],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            self.fail(
                "Não foi possível criar junction real no Windows: "
                f"{result.stdout.strip()} {result.stderr.strip()}"
            )

    def test_creates_destination_automatically(self) -> None:
        self.make_file("foto.jpg")
        result = organize_files(self.scan_sources(), self.destination)
        self.assertTrue(self.destination.is_dir())
        self.assertEqual(result.copied_count, 1)

    def test_creates_category_directory(self) -> None:
        directory = create_category_directory("Imagens", self.destination)
        self.assertEqual(directory, self.destination / "Imagens")
        self.assertTrue(directory.is_dir())

    def test_copies_file_contents_to_its_category(self) -> None:
        source = self.make_file("foto.jpg", b"bytes temporarios")
        result = organize_files(self.scan_sources(), self.destination)
        copied = result.copied_files[0]
        self.assertEqual(copied.destination_path, self.destination / "Imagens" / "foto.jpg")
        self.assertEqual(copied.destination_path.read_bytes(), b"bytes temporarios")
        self.assertEqual(copied.source_path, source)

    def test_preserves_original_file(self) -> None:
        source = self.make_file("documento.pdf", b"original intacto")
        organize_files(self.scan_sources(), self.destination)
        self.assertTrue(source.exists())
        self.assertEqual(source.read_bytes(), b"original intacto")

    def test_renames_duplicate_files(self) -> None:
        self.make_file("foto.jpg", b"origem")
        category = self.destination / "Imagens"
        category.mkdir(parents=True)
        (category / "foto.jpg").write_bytes(b"existente")
        result = organize_files(self.scan_sources(), self.destination)
        self.assertEqual(result.copied_files[0].destination_path.name, "foto (1).jpg")

    def test_never_overwrites_existing_files(self) -> None:
        self.make_file("foto.jpg", b"origem")
        category = self.destination / "Imagens"
        category.mkdir(parents=True)
        existing = category / "foto.jpg"
        existing.write_bytes(b"nao sobrescrever")
        result = organize_files(self.scan_sources(), self.destination)
        self.assertEqual(existing.read_bytes(), b"nao sobrescrever")
        self.assertTrue((category / "foto (1).jpg").exists())
        self.assertEqual(result.failure_count, 0)

    def test_permission_error_is_recorded(self) -> None:
        self.make_file("bloqueado.pdf")
        with patch.object(organizer.shutil, "copy2", side_effect=PermissionError("acesso negado")):
            result = organize_files(self.scan_sources(), self.destination)
        self.assertEqual(result.failure_count, 1)
        self.assertIn("acesso negado", result.failures[0].message)

    def test_continues_after_a_copy_failure(self) -> None:
        self.make_file("a.pdf", b"falhar")
        self.make_file("b.pdf", b"copiar")
        original_copy2 = organizer.shutil.copy2

        def fail_first(source, destination, *args, **kwargs):
            if Path(source).name == "a.pdf":
                raise PermissionError("falha simulada")
            return original_copy2(source, destination, *args, **kwargs)

        with patch.object(organizer.shutil, "copy2", side_effect=fail_first):
            result = organize_files(self.scan_sources(), self.destination)
        self.assertEqual(result.failure_count, 1)
        self.assertEqual(result.copied_count, 1)
        self.assertTrue((self.destination / "PDF" / "b.pdf").exists())

    def test_removes_partial_copy_after_failure(self) -> None:
        self.make_file("parcial.pdf", b"origem")

        def create_partial_then_fail(source, destination, *args, **kwargs):
            Path(destination).write_bytes(b"parcial")
            raise OSError("falha apos escrita parcial")

        with patch.object(organizer.shutil, "copy2", side_effect=create_partial_then_fail):
            result = organize_files(self.scan_sources(), self.destination)
        self.assertEqual(result.failure_count, 1)
        self.assertEqual(
            result.failures[0].destination_path,
            self.destination / "PDF" / "parcial.pdf",
        )
        self.assertEqual(list((self.destination / "PDF").iterdir()), [])

    def test_rejects_source_changed_after_scan(self) -> None:
        source = self.make_file("alterado.pdf", b"antes")
        scan = self.scan_sources()
        source.write_bytes(b"conteudo alterado depois da varredura")
        result = organize_files(scan, self.destination)
        self.assertEqual(result.copied_count, 0)
        self.assertEqual(result.failure_count, 1)
        self.assertIn("tamanho", result.failures[0].message)
        self.assertFalse((self.destination / "PDF" / "alterado.pdf").exists())

    def test_rejects_copy_into_the_source_directory(self) -> None:
        self.make_file("same.pdf")
        scanned_file = self.scan_sources().files[0]
        with self.assertRaises(ValueError):
            copy_file(scanned_file, self.source_root)
        self.assertEqual([path.name for path in self.source_root.iterdir()], ["same.pdf"])

    def test_does_not_copy_symbolic_links(self) -> None:
        target = self.make_file("alvo.pdf")
        link = self.source_root / "atalho.pdf"
        try:
            link.symlink_to(target)
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"Links simbólicos indisponíveis: {error}")
        item = ScannedFile(link, "pdf", "PDF", target.stat().st_size)
        scan = ScanResult(self.source_root, (item,), {}, item.size_bytes, (), ())
        result = organize_files(scan, self.destination)
        self.assertEqual(result.failure_count, 1)
        self.assertFalse((self.destination / "PDF" / "atalho.pdf").exists())

    def test_does_not_process_files_already_in_destination(self) -> None:
        self.make_file("origem.pdf")
        existing_inside = self.destination / "PDF" / "anterior.pdf"
        existing_inside.parent.mkdir(parents=True)
        existing_inside.write_bytes(b"destino")
        scanned_inside = ScannedFile(existing_inside, "pdf", "PDF", 7)
        outside_files = self.scan_sources().files
        scan = ScanResult(
            self.source_root,
            (*outside_files, scanned_inside),
            {},
            sum(item.size_bytes for item in outside_files) + scanned_inside.size_bytes,
            (),
            (),
        )
        result = organize_files(scan, self.destination)
        self.assertEqual(result.copied_count, 1)
        self.assertEqual(result.failure_count, 0)
        self.assertEqual(existing_inside.read_bytes(), b"destino")

    def test_reports_counts_paths_and_total_bytes(self) -> None:
        first = self.make_file("imagem.jpg", b"1234")
        second = self.make_file("texto.txt", b"123456")
        result = organize_files(self.scan_sources(), self.destination)
        self.assertEqual(result.copied_count, 2)
        self.assertEqual(result.failure_count, 0)
        self.assertEqual(result.total_size_bytes, 10)
        self.assertEqual({item.source_path for item in result.copied_files}, {first, second})
        self.assertTrue(all(item.destination_path.exists() for item in result.copied_files))

    def test_progress_callback_reports_count_total_path_and_calling_thread(self) -> None:
        self.make_file("a.txt", b"a")
        self.make_file("b.jpg", b"bb")
        self.make_file("c.pdf", b"ccc")
        scan = self.scan_sources()
        events: list[tuple[int, int, Path | None, int]] = []
        calling_thread = threading.get_ident()

        def report_progress(processed: int, total: int, path: Path | None) -> None:
            events.append((processed, total, path, threading.get_ident()))

        result = organize_files(scan, self.destination, report_progress)

        self.assertEqual([event[0] for event in events], [1, 2, 3])
        self.assertEqual([event[1] for event in events], [3, 3, 3])
        self.assertEqual([event[2] for event in events], [item.path for item in scan.files])
        self.assertEqual([event[3] for event in events], [calling_thread] * 3)
        self.assertTrue(all(event[0] <= event[1] for event in events))
        self.assertEqual(result.copied_count, 3)

    def test_progress_callback_counts_individual_copy_failures(self) -> None:
        self.make_file("a.pdf")
        self.make_file("b.pdf")
        events: list[tuple[int, int, Path | None]] = []
        original_copy2 = organizer.shutil.copy2

        def fail_first(source, destination, *args, **kwargs):
            if Path(source).name == "a.pdf":
                raise PermissionError("falha simulada")
            return original_copy2(source, destination, *args, **kwargs)

        with patch.object(organizer.shutil, "copy2", side_effect=fail_first):
            result = organize_files(
                self.scan_sources(),
                self.destination,
                lambda processed, total, path: events.append((processed, total, path)),
            )

        self.assertEqual([(processed, total) for processed, total, _ in events], [(1, 2), (2, 2)])
        self.assertEqual([path.name for _, _, path in events if path is not None], ["a.pdf", "b.pdf"])
        self.assertEqual(result.failure_count, 1)
        self.assertEqual(result.copied_count, 1)

    def test_progress_callback_counts_files_ignored_in_destination(self) -> None:
        self.make_file("origem.pdf")
        existing_inside = self.destination / "PDF" / "anterior.pdf"
        existing_inside.parent.mkdir(parents=True)
        existing_inside.write_bytes(b"destino")
        scan = self.scan_sources()
        ignored_item = ScannedFile(existing_inside, "pdf", "PDF", existing_inside.stat().st_size)
        scan = ScanResult(
            scan.root,
            (*scan.files, ignored_item),
            scan.category_counts,
            scan.total_size_bytes + ignored_item.size_bytes,
            scan.unknown_extensions,
            scan.issues,
        )
        events: list[tuple[int, int, Path | None]] = []

        result = organize_files(
            scan,
            self.destination,
            lambda processed, total, path: events.append((processed, total, path)),
        )

        self.assertEqual([(processed, total) for processed, total, _ in events], [(1, 2), (2, 2)])
        self.assertEqual(events[-1][2], existing_inside)
        self.assertEqual(result.copied_count, 1)
        self.assertEqual(result.failure_count, 0)
        self.assertEqual(existing_inside.read_bytes(), b"destino")

    def test_missing_progress_callback_preserves_default_destination_compatibility(self) -> None:
        self.make_file("compatibilidade.pdf")
        with patch.object(organizer.Path, "home", return_value=self.root):
            result = organize_files(self.scan_sources())

        self.assertEqual(result.destination_root, self.root / "Z_Organizados")
        self.assertEqual(result.copied_count, 1)
        self.assertTrue((result.destination_root / "PDF" / "compatibilidade.pdf").is_file())

    def test_empty_result_does_not_call_progress_callback(self) -> None:
        events: list[tuple[int, int, Path | None]] = []

        result = organize_files(
            self.scan_sources(),
            self.destination,
            lambda processed, total, path: events.append((processed, total, path)),
        )

        self.assertEqual(events, [])
        self.assertEqual(result.copied_count, 0)
        self.assertEqual(result.failure_count, 0)

    def test_progress_callback_exception_does_not_become_copy_failure(self) -> None:
        source = self.make_file("callback.pdf", b"original")

        def failing_callback(processed: int, total: int, path: Path | None) -> None:
            raise RuntimeError("falha no callback")

        result = organize_files(self.scan_sources(), self.destination, failing_callback)

        self.assertEqual(result.copied_count, 1)
        self.assertEqual(result.failure_count, 0)
        self.assertEqual(source.read_bytes(), b"original")
        self.assertEqual(
            (self.destination / "PDF" / "callback.pdf").read_bytes(),
            b"original",
        )

    def test_get_unique_destination_uses_incrementing_suffix(self) -> None:
        category = self.destination / "Imagens"
        category.mkdir(parents=True)
        (category / "foto.jpg").touch()
        (category / "foto (1).jpg").touch()
        self.assertEqual(get_unique_destination(Path("foto.jpg"), category), category / "foto (2).jpg")

    def test_rejects_custom_destination_inside_source_tree(self) -> None:
        self.make_file("foto.jpg")
        nested_destination = self.source_root / "saida_personalizada"
        with self.assertRaisesRegex(ValueError, "dentro da árvore de origem"):
            organize_files(self.scan_sources(), nested_destination)
        self.assertFalse(nested_destination.exists())

    def test_allows_destination_outside_source_tree(self) -> None:
        self.make_file("foto.jpg")
        result = organize_files(self.scan_sources(), self.destination)
        self.assertEqual(result.copied_count, 1)
        self.assertTrue((self.destination / "Imagens" / "foto.jpg").is_file())

    def test_allows_official_default_destination_inside_scanned_home(self) -> None:
        self.make_file("foto.jpg")
        scan = self.scan_sources()
        with patch.object(organizer.Path, "home", return_value=self.source_root):
            result = organize_files(scan)
        self.assertEqual(result.destination_root, self.source_root / "Z_Organizados")
        self.assertEqual(result.copied_count, 1)
        self.assertTrue((self.source_root / "Z_Organizados" / "Imagens" / "foto.jpg").is_file())

    def test_rejects_symbolic_link_destination(self) -> None:
        self.make_file("foto.jpg")
        actual_destination = self.root / "destino_real"
        actual_destination.mkdir()
        linked_destination = self.root / "destino_link"
        try:
            linked_destination.symlink_to(actual_destination, target_is_directory=True)
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"Links simbólicos indisponíveis: {error}")
        with self.assertRaisesRegex(ValueError, "link simbólico"):
            organize_files(self.scan_sources(), linked_destination)
        self.assertEqual(list(actual_destination.iterdir()), [])

    def test_rejects_mocked_junction_as_destination(self) -> None:
        self.make_file("foto.jpg")
        junction = self.root / "destino_junction"
        junction.mkdir()
        original_is_junction = Path.is_junction

        def mocked_is_junction(path: Path) -> bool:
            return path == junction or original_is_junction(path)

        with patch.object(Path, "is_junction", mocked_is_junction):
            with self.assertRaisesRegex(ValueError, "junction"):
                organize_files(self.scan_sources(), junction)

        self.assertEqual(list(junction.iterdir()), [])

    def test_rejects_mocked_intermediate_junction_in_destination(self) -> None:
        self.make_file("foto.jpg")
        junction = self.root / "atalho_intermediario"
        junction.mkdir()
        nested_destination = junction / "destino"
        original_is_junction = Path.is_junction

        def mocked_is_junction(path: Path) -> bool:
            return path == junction or original_is_junction(path)

        with patch.object(Path, "is_junction", mocked_is_junction):
            with self.assertRaisesRegex(ValueError, "junction"):
                organize_files(self.scan_sources(), nested_destination)

        self.assertFalse(nested_destination.exists())
        self.assertEqual(list(junction.iterdir()), [])

    def test_create_category_directory_rejects_mocked_junction(self) -> None:
        category_root = self.destination
        category_root.mkdir()
        junction = category_root / "Imagens"
        junction.mkdir()
        original_is_junction = Path.is_junction

        def mocked_is_junction(path: Path) -> bool:
            return path == junction or original_is_junction(path)

        with patch.object(Path, "is_junction", mocked_is_junction):
            with self.assertRaisesRegex(ValueError, "junction"):
                create_category_directory("Imagens", category_root)

        self.assertEqual(list(junction.iterdir()), [])

    @unittest.skipUnless(os.name == "nt", "junction real requer Windows")
    def test_windows_rejects_real_junction_as_destination(self) -> None:
        self.make_file("foto.jpg")
        actual_destination = self.root / "destino_real"
        actual_destination.mkdir()
        junction = self.root / "destino_junction"
        self.create_windows_junction(junction, actual_destination)
        try:
            with self.assertRaisesRegex(ValueError, "junction"):
                organize_files(self.scan_sources(), junction)
        finally:
            junction.rmdir()

        self.assertEqual(list(actual_destination.iterdir()), [])

    @unittest.skipUnless(os.name == "nt", "junction real requer Windows")
    def test_windows_rejects_real_intermediate_junction_in_destination(self) -> None:
        self.make_file("foto.jpg")
        actual_parent = self.root / "diretorio_real"
        actual_parent.mkdir()
        junction = self.root / "atalho_intermediario"
        self.create_windows_junction(junction, actual_parent)
        nested_destination = junction / "destino"
        try:
            with self.assertRaisesRegex(ValueError, "junction"):
                organize_files(self.scan_sources(), nested_destination)
        finally:
            junction.rmdir()

        self.assertFalse((actual_parent / "destino").exists())
        self.assertEqual(list(actual_parent.iterdir()), [])

    @unittest.skipUnless(os.name == "nt", "junction real requer Windows")
    def test_windows_create_category_directory_rejects_real_junction(self) -> None:
        category_root = self.destination
        category_root.mkdir()
        actual_category = self.root / "categoria_real"
        actual_category.mkdir()
        junction = category_root / "Imagens"
        self.create_windows_junction(junction, actual_category)
        try:
            with self.assertRaisesRegex(ValueError, "junction"):
                create_category_directory("Imagens", category_root)
        finally:
            junction.rmdir()

        self.assertEqual(list(actual_category.iterdir()), [])

    def test_fails_closed_when_source_resolution_fails(self) -> None:
        self.make_file("foto.jpg")
        scan = self.scan_sources()
        original_resolve = Path.resolve

        def fail_source_resolution(path: Path, *args, **kwargs):
            if path == self.source_root:
                raise OSError("falha simulada ao resolver origem")
            return original_resolve(path, *args, **kwargs)

        with patch.object(Path, "resolve", fail_source_resolution):
            with self.assertRaisesRegex(ValueError, "Não foi possível verificar"):
                organize_files(scan, self.destination)
        self.assertFalse(self.destination.exists())

    def test_fails_closed_when_destination_resolution_fails(self) -> None:
        self.make_file("foto.jpg")
        scan = self.scan_sources()
        original_resolve = Path.resolve

        def fail_destination_resolution(path: Path, *args, **kwargs):
            if path == self.destination:
                raise OSError("falha simulada ao resolver destino")
            return original_resolve(path, *args, **kwargs)

        with patch.object(Path, "resolve", fail_destination_resolution):
            with self.assertRaisesRegex(ValueError, "Não foi possível verificar"):
                organize_files(scan, self.destination)
        self.assertFalse(self.destination.exists())

    def test_rejects_intermediate_symbolic_link_in_destination(self) -> None:
        self.make_file("foto.jpg")
        real_directory = self.root / "diretorio_real"
        real_directory.mkdir()
        symbolic_parent = self.root / "atalho_intermediario"
        try:
            symbolic_parent.symlink_to(real_directory, target_is_directory=True)
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"Links simbólicos indisponíveis: {error}")
        nested_destination = symbolic_parent / "destino"
        with self.assertRaisesRegex(ValueError, "link simbólico"):
            organize_files(self.scan_sources(), nested_destination)
        self.assertFalse((real_directory / "destino").exists())

    def test_preserves_official_and_external_destination_behavior(self) -> None:
        self.make_file("foto.jpg")
        scan = self.scan_sources()
        external_result = organize_files(scan, self.destination)
        self.assertEqual(external_result.copied_count, 1)
        with patch.object(organizer.Path, "home", return_value=self.source_root):
            official_result = organize_files(scan)
        self.assertEqual(official_result.copied_count, 1)
        self.assertTrue(
            (self.source_root / "Z_Organizados" / "Imagens" / "foto.jpg").is_file()
        )

    def test_default_destination_is_under_home(self) -> None:
        self.assertEqual(get_destination_path(), Path.home() / "Z_Organizados")


if __name__ == "__main__":
    unittest.main()
