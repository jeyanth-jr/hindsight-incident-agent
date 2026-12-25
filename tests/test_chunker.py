import unittest
from datetime import datetime, timezone

from tiktoken import get_encoding

from src.chunking.chunker import chunk_document, generate_run_id
from src.chunking.models import ChunkingConfig
from src.ingestion.models import Document, Source


class ChunkerTests(unittest.TestCase):
    def make_document(
        self,
        content: str,
        url: str = "https://example.org/postmortem",
    ) -> Document:
        source = Source(
            company="Example",
            url=url,
            category="Time",
            description="",
        )
        return Document(
            source=source,
            final_url=source.url,
            fetched_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
            content=content,
            language="en",
        )

    def test_chunks_have_token_offsets_and_overlap(self):
        document = self.make_document("Incident response and recovery. " * 40)
        encoding = get_encoding("cl100k_base")
        tokens = encoding.encode(document.content, disallowed_special=())
        chunk_size = 24
        overlap = 6
        config = ChunkingConfig(chunk_size=chunk_size, overlap=overlap)

        chunks = chunk_document(document, config)

        self.assertGreater(len(chunks), 1)
        self.assertEqual(chunks[0].start_token, 0)
        self.assertEqual(chunks[-1].end_token, len(tokens))
        self.assertEqual(len({chunk.chunk_id for chunk in chunks}), len(chunks))
        for index, chunk in enumerate(chunks):
            self.assertEqual(chunk.document_id, document.document_id)
            self.assertEqual(chunk.chunk_index, index)
            self.assertEqual(
                chunk.token_count,
                len(encoding.encode(chunk.content, disallowed_special=())),
            )
            self.assertLessEqual(chunk.token_count, chunk_size)
            self.assertTrue(chunk.content)
            if index:
                self.assertEqual(
                    chunk.start_token,
                    chunks[index - 1].end_token - overlap,
                )

        self.assertEqual(
            [chunk.chunk_id for chunk in chunks],
            [
                chunk.chunk_id
                for chunk in chunk_document(document, config)
            ],
        )
        different_config = ChunkingConfig(
            chunk_size=chunk_size,
            overlap=overlap - 1,
        )
        different_overlap = chunk_document(document, different_config)
        changed_document = self.make_document(document.content + "Additional text.")
        changed_content = chunk_document(changed_document, config)
        self.assertNotEqual(chunks[0].chunk_id, different_overlap[0].chunk_id)
        self.assertNotEqual(chunks[0].chunk_id, changed_content[0].chunk_id)

    def test_token_count_matches_trimmed_chunk_content(self):
        document = self.make_document("  a b c d e f g h i j  " * 10)
        encoding = get_encoding("cl100k_base")
        config = ChunkingConfig(chunk_size=12, overlap=3)

        chunks = chunk_document(document, config)

        self.assertTrue(
            any(
                chunk.token_count != chunk.end_token - chunk.start_token
                for chunk in chunks
            )
        )
        for chunk in chunks:
            self.assertEqual(
                chunk.token_count,
                len(encoding.encode(chunk.content, disallowed_special=())),
            )

    def test_unicode_chunks_do_not_split_utf8_characters(self):
        content = "The café API 🧭 failed during recovery. " * 20
        document = self.make_document(content)
        config = ChunkingConfig(chunk_size=12, overlap=3)

        chunks = chunk_document(document, config)

        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertNotIn("\ufffd", chunk.content)
            self.assertIn(chunk.content, document.content)

    def test_rejects_budget_smaller_than_one_unicode_character(self):
        document = self.make_document("\U0001f9ed hello world today")
        for size in (1, 2):
            with self.subTest(size=size):
                with self.assertRaisesRegex(ValueError, rf"chunk_size={size} at token 0"):
                    chunk_document(
                        document,
                        ChunkingConfig(chunk_size=size, overlap=0),
                    )

        chunks = chunk_document(
            document,
            ChunkingConfig(chunk_size=3, overlap=0),
        )
        self.assertEqual(chunks[0].content, "\U0001f9ed")
        self.assertTrue(all(chunk.token_count <= 3 for chunk in chunks))

    def test_high_overlap_advances_past_unicode_boundary(self):
        document = self.make_document("\U0001f9ed hello world today")
        chunks = chunk_document(
            document,
            ChunkingConfig(chunk_size=4, overlap=3),
        )
        self.assertEqual([(c.start_token, c.end_token) for c in chunks], [(0, 4), (3, 6)])

    def test_rejects_invalid_chunk_settings(self):
        document = self.make_document("A postmortem report.")

        for chunk_size, overlap in [(0, 0), (10, -1), (10, 10)]:
            with self.subTest(chunk_size=chunk_size, overlap=overlap):
                with self.assertRaises(ValueError):
                    ChunkingConfig(chunk_size=chunk_size, overlap=overlap)

    def test_run_id_is_order_independent_and_rejects_duplicate_documents(self):
        documents = [
            self.make_document("First report.", "https://example.org/first"),
            self.make_document("Second report.", "https://example.org/second"),
        ]
        config = ChunkingConfig()

        self.assertEqual(
            generate_run_id(documents, config),
            generate_run_id(list(reversed(documents)), config),
        )
        with self.assertRaisesRegex(ValueError, "unique document_id"):
            generate_run_id([documents[0], documents[0]], config)


if __name__ == "__main__":
    unittest.main()
