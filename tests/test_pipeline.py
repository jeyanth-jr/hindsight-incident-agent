import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from src.ingestion.models import Source
from src.ingestion.pipeline import PipelineSummary, run_pipeline


class PipelineTests(unittest.TestCase):
    def write_sources(self, path: Path, count: int) -> None:
        sources = [
            Source(
                company=f"Company {index}",
                url=f"https://example.org/{index}",
                category="Time",
                description="",
            )
            for index in range(count)
        ]
        path.write_text(
            json.dumps([source.model_dump(mode="json") for source in sources]),
            encoding="utf-8",
        )

    def test_stops_after_accepted_limit(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source_path = root / "sources.json"
            self.write_sources(source_path, 25)

            with (
                patch(
                    "src.ingestion.pipeline.fetch_html",
                    return_value=SimpleNamespace(
                        url="https://example.org/final",
                        content=b"<html>report</html>",
                    ),
                ) as fetch_html,
                patch(
                    "src.ingestion.pipeline.extract_content",
                    side_effect=[
                        f"An incident report number {index}."
                        for index in range(25)
                    ],
                ),
                patch("src.ingestion.pipeline.detect_language", return_value="en"),
                patch("src.ingestion.pipeline.save_raw") as save_raw,
                patch("src.ingestion.pipeline.save_document") as save_document,
                patch("src.ingestion.pipeline.save_failures") as save_failures,
            ):
                summary = run_pipeline(
                    source_path=source_path,
                    data_root=root / "output",
                    accepted_limit=20,
                )

            self.assertEqual(
                summary,
                PipelineSummary(
                    attempted=20,
                    accepted=20,
                    duplicates=0,
                    skipped=0,
                    failed=0,
                ),
            )
            self.assertEqual(fetch_html.call_count, 20)
            self.assertEqual(save_raw.call_count, 20)
            self.assertEqual(save_document.call_count, 20)
            save_failures.assert_called_once()
            self.assertEqual(save_failures.call_args.args[1], [])

    def test_skips_and_records_per_source_failures(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source_path = root / "sources.json"
            self.write_sources(source_path, 3)

            with (
                patch(
                    "src.ingestion.pipeline.fetch_html",
                    side_effect=[
                        SimpleNamespace(
                            url="https://example.org/final",
                            content=b"<html/>",
                        ),
                        SimpleNamespace(
                            url="https://example.org/final",
                            content=b"<html/>",
                        ),
                        RuntimeError("network timeout"),
                    ],
                ) as fetch_html,
                patch(
                    "src.ingestion.pipeline.extract_content",
                    side_effect=[None, "Contenido del incidente."],
                ),
                patch("src.ingestion.pipeline.detect_language", return_value="es"),
                patch("src.ingestion.pipeline.save_raw") as save_raw,
                patch("src.ingestion.pipeline.save_failures") as save_failures,
            ):
                summary = run_pipeline(
                    source_path=source_path, data_root=root / "output"
                )

            self.assertEqual(
                summary,
                PipelineSummary(
                    attempted=3,
                    accepted=0,
                    duplicates=0,
                    skipped=2,
                    failed=1,
                ),
            )
            failures = save_failures.call_args.args[1]
            self.assertEqual(
                [failure.stage for failure in failures],
                ["extract", "language", "fetch"],
            )
            self.assertEqual(fetch_html.call_count, 3)
            self.assertEqual(save_raw.call_count, 2)

    def test_duplicate_content_is_recorded_and_persists_between_runs(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source_path = root / "sources.json"
            data_root = root / "output"
            self.write_sources(source_path, 2)

            with (
                patch(
                    "src.ingestion.pipeline.fetch_html",
                    return_value=SimpleNamespace(
                        url="https://example.org/final",
                        content=b"<html>same report</html>",
                    ),
                ),
                patch(
                    "src.ingestion.pipeline.extract_content",
                    return_value="An identical incident report.",
                ),
                patch("src.ingestion.pipeline.detect_language", return_value="en"),
            ):
                first_run = run_pipeline(
                    source_path=source_path, data_root=data_root
                )
                first_failures = json.loads(
                    (data_root / "failures.json").read_text(encoding="utf-8")
                )
                second_run = run_pipeline(
                    source_path=source_path, data_root=data_root
                )

            self.assertEqual(
                first_run,
                PipelineSummary(
                    attempted=2,
                    accepted=1,
                    duplicates=1,
                    skipped=0,
                    failed=0,
                ),
            )
            self.assertEqual(len(first_failures), 1)
            self.assertEqual(first_failures[0]["stage"], "duplicate")
            self.assertEqual(len(first_failures[0]["content_hash"]), 64)
            self.assertEqual(
                second_run,
                PipelineSummary(
                    attempted=1,
                    accepted=0,
                    duplicates=1,
                    skipped=0,
                    failed=0,
                ),
            )

            processed_documents = list((data_root / "processed").glob("*.json"))
            self.assertEqual(len(processed_documents), 1)
            failures = json.loads(
                (data_root / "failures.json").read_text(encoding="utf-8")
            )
            self.assertEqual(failures, first_failures)

    def test_resume_then_repeat_preserves_failures(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "sources.json"
            self.write_sources(manifest, 4)
            response = SimpleNamespace(url="https://example.org/final", content=b"html")
            with (
                patch("src.ingestion.pipeline.fetch_html", return_value=response) as fetch,
                patch("src.ingestion.pipeline.extract_content", side_effect=["A", "A", "B"]),
                patch("src.ingestion.pipeline.detect_language", return_value="en"),
            ):
                self.assertEqual(run_pipeline(manifest, root, 1).accepted, 1)
                fetch.reset_mock()
                resumed = run_pipeline(manifest, root, 2)
                self.assertEqual(resumed, PipelineSummary(2, 1, 1, 0, 0))
                self.assertEqual([c.args[0] for c in fetch.call_args_list],
                                 ["https://example.org/1", "https://example.org/2"])
                before = (root / "failures.json").read_bytes()
                self.assertEqual(json.loads(before)[0]["stage"], "duplicate")
                fetch.reset_mock()
                for limit in (2, 1):
                    self.assertEqual(run_pipeline(manifest, root, limit),
                                     PipelineSummary(0, 0, 0, 0, 0))
                fetch.assert_not_called()
                self.assertEqual((root / "failures.json").read_bytes(), before)
                self.assertEqual(len(list((root / "processed").glob("*.json"))), 2)

    def test_failed_save_does_not_block_an_identical_report(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "sources.json"
            self.write_sources(manifest, 2)
            response = SimpleNamespace(url="https://example.org/final", content=b"html")
            with (
                patch("src.ingestion.pipeline.fetch_html", return_value=response),
                patch("src.ingestion.pipeline.extract_content", return_value="Same text"),
                patch("src.ingestion.pipeline.detect_language", return_value="en"),
                patch("src.ingestion.pipeline.save_document", side_effect=[OSError("full"), None]),
            ):
                self.assertEqual(run_pipeline(manifest, root, 1), PipelineSummary(2, 1, 0, 0, 1))

    @patch("src.ingestion.pipeline.fetch_html")
    def test_invalid_manifest_stops_before_fetch(self, fetch_html):
        with TemporaryDirectory() as temporary_directory:
            source_path = Path(temporary_directory) / "sources.json"
            source_path.write_text('[{"company": "incomplete"}]', encoding="utf-8")

            with self.assertRaises(ValueError):
                run_pipeline(source_path=source_path)

        fetch_html.assert_not_called()

    def test_rejects_non_positive_accepted_limit(self):
        with self.assertRaises(ValueError):
            run_pipeline(accepted_limit=0)


if __name__ == "__main__":
    unittest.main()
