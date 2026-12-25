import json
import re

import requests

from .models import Source, VALID_CATEGORIES


README_URL = (
    "https://raw.githubusercontent.com/"
    "danluu/post-mortems/master/README.md"
)
REQUEST_TIMEOUT = 15
SOURCE_PATTERN = re.compile(
    r"^\s*(?:-\s*)?\[([^\]]+)\]\((https?://[^)]+)\)\.?\s*(.*)$"
)


def fetch_readme(url: str) -> str:
    """Fetch the README.md file from the given URL."""
    try:
        response = requests.get(url, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise RuntimeError(f"Could not fetch {url!r}: {exc}") from exc

    return response.text


def extract_sources(markdown: str) -> list[Source]:
    """Extract unique sources from the supported README sections."""
    sources: list[Source] = []
    category = ""
    unique_sources = set()

    for line in markdown.splitlines():
        if line.startswith("## "):
            category = line[3:].strip()
            continue

        if category not in VALID_CATEGORIES:
            continue

        match = SOURCE_PATTERN.match(line)
        if not match:
            continue

        company, url, description = match.groups()
        if url in unique_sources:
            continue

        unique_sources.add(url)
        sources.append(
            Source(
                company=company,
                url=url,
                category=category,
                description=description.strip(),
            )
        )

    return sources


def save_sources(sources: list[Source], filepath: str) -> None:
    """Save discovered sources as JSON."""
    try:
        with open(filepath, "w", encoding="utf-8") as output_file:
            json.dump(
                [source.model_dump(mode="json") for source in sources],
                output_file,
                indent=4,
                ensure_ascii=False,
            )
    except OSError as exc:
        raise OSError(f"Could not save discovered sources to {filepath!r}") from exc
