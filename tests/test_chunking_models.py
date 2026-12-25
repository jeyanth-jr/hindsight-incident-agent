import unittest
from datetime import datetime, timezone

from pydantic import ValidationError

from src.chunking.models import (
    ChunkedDocument,
    ChunkingConfig,
    ChunkManifest,
    ChunkManifestEntry,
)
from src.ingestion.models import Chunk


DOCUMENT_ID = "a" * 64
CONTENT_HASH = "b" * 64
RUN_ID = "c" * 64


class ChunkingModelTests(unittest.TestCase):
    def make_chunk(self, **overrides) -> Chunk:
        values = {
            "chunk_id": "d" * 64,
            "document_id": DOCUMENT_ID,
            "chunk_index": 0,
            "content": "Incident details",
            "token_count": 2,
            "start_token": 0,
            "end_token": 2,
        }
        values.update(overrides)
        return Chunk(**values)

    def make_entry(self, **overrides) -> ChunkManifestEntry:
        values = {
            "document_id": DOCUMENT_ID,
            "content_hash": CONTENT_HASH,
            "chunk_count": 1,
            "filename": f"{DOCUMENT_ID}.json",
        }
        values.update(overrides)
        return ChunkManifestEntry(**values)

    def make_manifest(self, **overrides) -> ChunkManifest:
        values = {
            "run_id": RUN_ID,
            "split": "train",
            "config": {
                "tokenizer": "cl100k_base",
                "chunk_size": 400,
                "overlap": 60,
                "chunker_version": "1",
            },
            "document_count": 1,
            "chunk_count": 1,
            "total_tokens": 2,
            "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "documents": [self.make_entry()],
        }
        values.update(overrides)
        return ChunkManifest(**values)

    def test_validates_chunking_config(self):
        config = ChunkingConfig()
        self.assertEqual(config.chunk_size, 400)
        with self.assertRaises(ValidationError):
            config.chunk_size = 100

        invalid_configs = [
            {"chunk_size": 0},
            {"chunk_size": -1},
            {"overlap": -1},
            {"overlap": 400},
            {"tokenizer": "  "},
            {"chunker_version": ""},
        ]
        for changes in invalid_configs:
            values = {
                "tokenizer": "cl100k_base",
                "chunk_size": 400,
                "overlap": 60,
                "chunker_version": "1",
            }
            values.update(changes)
            with self.subTest(changes=changes):
                with self.assertRaises(ValidationError):
                    ChunkingConfig(**values)

    def test_validates_chunked_document_contents(self):
        document = ChunkedDocument(
            document_id=DOCUMENT_ID,
            content_hash=CONTENT_HASH,
            chunks=[self.make_chunk()],
        )
        self.assertEqual(len(document.chunks), 1)

        invalid_values = [
            {"chunks": []},
            {"chunks": [self.make_chunk(document_id="e" * 64)]},
            {"chunks": [self.make_chunk(chunk_index=1)]},
            {"chunks": [self.make_chunk(chunk_id="not-a-digest")]},
            {
                "chunks": [
                    self.make_chunk(chunk_id="d" * 64),
                    self.make_chunk(chunk_id="d" * 64, chunk_index=1),
                ]
            },
            {"chunks": [self.make_chunk(token_count=0)]},
            {"chunks": [self.make_chunk(start_token=-1)]},
            {"chunks": [self.make_chunk(end_token=0)]},
        ]
        for changes in invalid_values:
            values = {
                "document_id": DOCUMENT_ID,
                "content_hash": CONTENT_HASH,
                **changes,
            }
            with self.subTest(changes=changes):
                with self.assertRaises(ValidationError):
                    ChunkedDocument(**values)

    def test_validates_manifest_entries(self):
        self.make_entry()

        for changes in (
            {"document_id": "not-a-digest"},
            {"content_hash": "not-a-digest"},
            {"chunk_count": 0},
            {"filename": ""},
            {"filename": "../document.json"},
            {"filename": r"folder\document.json"},
        ):
            values = {
                "document_id": DOCUMENT_ID,
                "content_hash": CONTENT_HASH,
                "chunk_count": 1,
                "filename": f"{DOCUMENT_ID}.json",
            }
            values.update(changes)
            with self.subTest(changes=changes):
                with self.assertRaises(ValidationError):
                    ChunkManifestEntry(**values)

    def test_validates_manifest_consistency(self):
        self.make_manifest()

        invalid_manifests = [
            {"document_count": 0},
            {"chunk_count": 2},
            {"total_tokens": 0},
            {"run_id": "invalid"},
            {"split": "  "},
            {
                "documents": [self.make_entry(), self.make_entry()],
                "document_count": 2,
                "chunk_count": 2,
            },
            {
                "documents": [],
                "document_count": 0,
                "chunk_count": 0,
                "total_tokens": 1,
            },
        ]
        for changes in invalid_manifests:
            values = {
                "run_id": RUN_ID,
                "split": "train",
                "config": {
                    "tokenizer": "cl100k_base",
                    "chunk_size": 400,
                    "overlap": 60,
                    "chunker_version": "1",
                },
                "document_count": 1,
                "chunk_count": 1,
                "total_tokens": 2,
                "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
                "documents": [self.make_entry()],
            }
            values.update(changes)
            with self.subTest(changes=changes):
                with self.assertRaises(ValidationError):
                    ChunkManifest(**values)


if __name__ == "__main__":
    unittest.main()
