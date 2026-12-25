import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import ValidationError

from src.chunking.models import (
    ChunkedDocument,
    ChunkManifest,
    ChunkManifestEntry,
    ChunkingConfig,
)
from src.ingestion.models import Chunk
from src.storage import (
    load_chunked_document,
    load_manifest,
    save_chunked_document,
    save_manifest,
)


DOCUMENT_ID = "a" * 64


class ChunkingStorageTests(unittest.TestCase):
    def make_chunked_document(self) -> ChunkedDocument:
        return ChunkedDocument(
            document_id=DOCUMENT_ID,
            content_hash="b" * 64,
            chunks=[
                Chunk(
                    chunk_id="d" * 64,
                    document_id=DOCUMENT_ID,
                    chunk_index=0,
                    content="Résumé 🧭",
                    token_count=2,
                    start_token=0,
                    end_token=2,
                )
            ],
        )

    def make_manifest(self) -> ChunkManifest:
        return ChunkManifest(
            run_id="c" * 64,
            split="train",
            config=ChunkingConfig(),
            document_count=1,
            chunk_count=1,
            total_tokens=2,
            created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
            documents=[
                ChunkManifestEntry(
                    document_id=DOCUMENT_ID,
                    content_hash="b" * 64,
                    chunk_count=1,
                    filename=f"{DOCUMENT_ID}.json",
                )
            ],
        )

    def test_round_trips_with_utf8_and_deterministic_paths(self):
        document = self.make_chunked_document()
        manifest = self.make_manifest()

        with TemporaryDirectory() as temporary_directory:
            run_dir = Path(temporary_directory) / "nested" / "run"
            save_chunked_document(run_dir, document)
            save_manifest(run_dir, manifest)

            document_path = run_dir / f"{DOCUMENT_ID}.json"
            manifest_path = run_dir / "manifest.json"
            self.assertTrue(document_path.is_file())
            self.assertIn("Résumé 🧭", document_path.read_text(encoding="utf-8"))
            self.assertEqual(load_chunked_document(document_path), document)
            self.assertEqual(load_manifest(manifest_path), manifest)

    def test_rejects_corrupt_json_and_invalid_utf8_with_chained_errors(self):
        with TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "manifest.json"
            path.write_text("{", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "Invalid chunk manifest") as caught:
                load_manifest(path)
            self.assertIsInstance(caught.exception.__cause__, ValidationError)

            path.write_bytes(b"\xff")
            with self.assertRaisesRegex(ValueError, "Invalid UTF-8") as caught:
                load_manifest(path)
            self.assertIsInstance(caught.exception.__cause__, UnicodeDecodeError)

    def test_rejects_chunk_document_with_mismatched_filename(self):
        document = self.make_chunked_document()

        with TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "other.json"
            path.write_text(document.model_dump_json(), encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "filename does not match"):
                load_chunked_document(path)

    def test_read_errors_preserve_the_original_exception(self):
        with TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "missing.json"

            with self.assertRaisesRegex(OSError, "Could not read chunk manifest") as caught:
                load_manifest(path)
            self.assertIsInstance(caught.exception.__cause__, FileNotFoundError)


if __name__ == "__main__":
    unittest.main()
