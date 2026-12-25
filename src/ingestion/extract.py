import json

from pydantic import TypeAdapter, ValidationError
import requests
import trafilatura

from py3langid import classify

from .models import Source


REQUEST_TIMEOUT = 10
SOURCE_LIST_ADAPTER = TypeAdapter(list[Source])


def load_sources(filepath: str) -> list[Source]:
    """Load discovered sources from JSON."""
    try:
        with open(filepath, "r", encoding="utf-8") as source_file:
            data = json.load(source_file)
    except OSError as exc:
        raise OSError(f"Could not read sources from {filepath!r}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {filepath!r}: {exc.msg}") from exc

    try:
        return SOURCE_LIST_ADAPTER.validate_python(data)
    except ValidationError as exc:
        raise ValueError(f"Invalid source data in {filepath!r}: {exc}") from exc


def fetch_html(url: str) -> requests.Response:
    """Fetch the HTML content from the given URL."""
    try:
        response = requests.get(url, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise RuntimeError(f"Could not fetch {url!r}: {exc}") from exc

    content_type = response.headers.get("Content-Type", "")
    media_type = content_type.split(";", maxsplit=1)[0].strip().lower()
    if media_type != "text/html":
        raise ValueError(
            f"Expected HTML from {url!r}, received {content_type or 'no Content-Type'}"
        )

    return response


def extract_content(html: bytes, url: str | None = None) -> str | None:
    """Extract the main content from the HTML using trafilatura."""
    if not isinstance(html, bytes):
        raise TypeError("Pass response.content to preserve the original encoding")
    content = trafilatura.extract(
        html,
        url=url,
        output_format="markdown",
        include_comments=False,
        include_tables=True,
    )
    return content if content and content.strip() else None


def detect_language(content: str) -> str:
    """Classify extracted text, excluding metadata from the README."""
    if not content.strip():
        raise ValueError("Cannot detect language on empty content")
    return classify(content)[0]


def save_content(content: str, filepath: str) -> None:
    """Save extracted Markdown content to a UTF-8 text file."""
    try:
        with open(filepath, "w", encoding="utf-8") as output_file:
            output_file.write(content)
    except OSError as exc:
        raise OSError(f"Could not save extracted content to {filepath!r}") from exc
