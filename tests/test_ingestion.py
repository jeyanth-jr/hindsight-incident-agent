import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import requests

from src.ingestion.discover import extract_sources, save_sources
from src.ingestion.extract import detect_language, extract_content, fetch_html, load_sources
from src.ingestion.models import Document, ExtractionFailure, FetchMetadata, Source
from src.ingestion.storage import save_document, save_failures, save_raw


class IngestionTests(unittest.TestCase):
    def setUp(self):
        self.source = Source(company="A", url="https://example.org", category="Time", description="")
        self.fields = dict(source=self.source, final_url="https://example.org/a",
                           fetched_at="2026-01-01T00:00:00Z")

    def test_discovery_roundtrip(self):
        rows = extract_sources("## Time\n[A](https://example.org).\n[B](https://example.org).\n## Analysis\n[C](https://x.org).")
        self.assertEqual(rows, [self.source])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sources.json"
            save_sources(rows, path)
            self.assertEqual(load_sources(path), rows)

    def test_validation(self):
        for change in [dict(company=" "), dict(url="oops"), dict(category="unknown")]:
            with self.assertRaises(ValueError):
                Source(**(self.source.model_dump() | change))
        for change in [dict(language="ko"), dict(content=" "), dict(fetched_at="2026-01-01T00:00:00")]:
            with self.assertRaises(ValueError):
                Document(**(dict(self.fields, language="en", content="Report") | change))

    @patch("src.ingestion.extract.requests.get")
    def test_fetch(self, get):
        r = requests.Response()
        get.return_value = r
        r.status_code = 200
        r.headers["Content-Type"] = "Text/HTML; charset=utf-8"
        self.assertIs(fetch_html(self.source.url), r)
        for media in ["application/pdf", ""]:
            r.headers["Content-Type"] = media
            with self.assertRaises(ValueError):
                fetch_html(self.source.url)
        for status in [404, 503]:
            r.status_code = status
            with self.assertRaises(RuntimeError):
                fetch_html(self.source.url)
        for error in [requests.Timeout(), requests.ConnectionError()]:
            get.side_effect = error
            with self.assertRaises(RuntimeError):
                fetch_html(self.source.url)

    def test_empty(self):
        self.assertIsNone(extract_content(b"<html></html>"))
        with self.assertRaises(TypeError):
            extract_content("decoded")

    def test_language(self):
        self.assertEqual(detect_language("The database became unavailable after a network failure."), "en")
        self.assertEqual(detect_language("La base de datos estuvo fuera de servicio durante la mayor parte del fin de semana."), "es")

    def test_storage(self):
        doc = Document(**self.fields, content="Service restored", language="en")
        changed = Document(**self.fields, content="New text", language="en")
        self.assertEqual(doc.document_id, changed.document_id)
        self.assertNotEqual(doc.content_hash, changed.content_hash)
        self.assertEqual(doc.word_count, 2)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta = FetchMetadata(**self.fields)
            save_raw(root, meta, b"raw")
            save_document(root, doc)
            save_failures(root, [ExtractionFailure(url=self.source.url, stage="extract", reason="empty")])
            self.assertEqual((root / "raw" / f"{doc.document_id}.html").read_bytes(), b"raw")
            self.assertEqual(FetchMetadata.model_validate_json((root / "raw" / f"{doc.document_id}.json").read_bytes()), meta)
            self.assertEqual(Document.model_validate_json((root / "processed" / f"{doc.document_id}.json").read_bytes()), doc)
            self.assertIn("empty", (root / "failures.json").read_text())
