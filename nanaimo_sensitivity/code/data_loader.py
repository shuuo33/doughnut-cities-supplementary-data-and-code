from __future__ import annotations

import csv
import re
from pathlib import Path

from schemas import CityBundle


def load_registry(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def registry_by_city(rows: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for row in rows:
        out.setdefault(row["city"], []).append(row)
    return out


def city_order(rows: list[dict]) -> list[str]:
    seen: list[str] = []
    for row in rows:
        city = row["city"]
        if city not in seen:
            seen.append(city)
    return seen


def registry_to_markdown(rows: list[dict]) -> str:
    lines = ["| subdoc_id | title | weight | type | translated | formal_policy | relevance |"]
    lines.append("| --- | --- | --- | --- | --- | --- | --- |")
    for r in rows:
        title = (r.get("document_title") or "").replace("|", "/")
        lines.append(
            f"| {r.get('subdoc_id','')} | {title} | {r.get('document_weight','')} | "
            f"{r.get('document_type','')} | {r.get('translated','')} | "
            f"{r.get('is_formal_policy','')} | {r.get('relevance','')} |"
        )
    return "\n".join(lines)


def _normalise_line(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip())


def split_city_sections(corpus_text: str, cities: list[str]) -> dict[str, str]:
    """Heuristically split the combined corpus into city-level text sections.

    The project corpus contains a table of contents followed by city headings. We
    scan for exact city-heading lines in the registry order and split at those
    boundaries. If a city is not found, it receives an empty text section and
    will be flagged during coding.
    """
    lines = corpus_text.splitlines(keepends=True)
    starts: list[tuple[str, int]] = []
    cursor = 0
    for city in cities:
        target = _normalise_line(city)
        found = None
        for i in range(cursor, len(lines)):
            if _normalise_line(lines[i]) == target:
                found = i
                break
        if found is not None:
            starts.append((city, found))
            cursor = found + 1
    sections: dict[str, str] = {}
    for idx, (city, start) in enumerate(starts):
        end = starts[idx + 1][1] if idx + 1 < len(starts) else len(lines)
        sections[city] = "".join(lines[start:end])
    for city in cities:
        sections.setdefault(city, "")
    return sections


def load_city_texts_from_dir(city_dir: Path, cities: list[str]) -> dict[str, str]:
    sections: dict[str, str] = {}
    for city in cities:
        candidates = [
            city_dir / f"{city}.txt",
            city_dir / f"{city.replace(' ', '_')}.txt",
            city_dir / f"{city.replace('/', '_')}.txt",
        ]
        text = ""
        for candidate in candidates:
            if candidate.exists():
                text = candidate.read_text(encoding="utf-8")
                break
        sections[city] = text
    return sections


def text_windows(text: str, window_chars: int = 45000, overlap_chars: int = 1000):
    """Yield (start, end, text) windows. Offsets are zero-based, end-exclusive.

    Every character is included; adjacent windows overlap to preserve context at
    boundaries. Rejoining the non-overlapping portions reconstructs the input.
    """
    if window_chars <= 0 or not 0 <= overlap_chars < window_chars:
        raise ValueError("Require window_chars > 0 and 0 <= overlap_chars < window_chars")
    start = 0
    while start < len(text):
        end = min(start + window_chars, len(text))
        if end < len(text):
            boundary = text.rfind("\n\n", start + window_chars // 2, end)
            if boundary >= 0:
                end = boundary + 2
        yield start, end, text[start:end]
        if end == len(text):
            break
        next_start = end
        if overlap_chars:
            boundary = text.rfind("\n\n", start + 1, max(start + 1, end - 2))
            if boundary >= 0 and end - (boundary + 2) <= overlap_chars:
                next_start = boundary + 2
            else:
                next_start = end - min(overlap_chars, (end - start) // 2)
        start = max(start + 1, next_start)


def document_sections(bundle):
    """Locate registry titles in body order; fail rather than merge missing documents."""
    if not bundle.documents:
        return [("unregistered", bundle.text)]
    lines = bundle.text.splitlines(keepends=True)
    offsets, offset = [], 0
    for line in lines:
        offsets.append(offset)
        offset += len(line)
    positions, cursor = [], 0
    for doc in bundle.documents:
        title = _normalise_line(doc['document_title']).casefold()
        for i in range(cursor, len(lines)):
            if _normalise_line(lines[i]).lstrip('• ').casefold() == title:
                positions.append(offsets[i])
                cursor = i + 1
                break
        else:
            raise ValueError(f"Document heading missing: {bundle.city} / {doc['subdoc_id']}")
    # Preserve the city-heading prefix with the first document.
    positions[0] = 0
    return [(doc['subdoc_id'], bundle.text[positions[i]:positions[i+1] if i+1 < len(positions) else len(bundle.text)])
            for i, doc in enumerate(bundle.documents)]


def build_city_bundles(
    registry_path: Path,
    corpus_text_path: Path | None = None,
    city_text_dir: Path | None = None,
) -> list[CityBundle]:
    rows = load_registry(registry_path)
    grouped = registry_by_city(rows)
    cities = city_order(rows)
    if city_text_dir:
        sections = load_city_texts_from_dir(city_text_dir, cities)
    elif corpus_text_path:
        sections = split_city_sections(corpus_text_path.read_text(encoding="utf-8"), cities)
    else:
        sections = {city: "" for city in cities}
    missing = [city for city in cities if not sections.get(city, "").strip()]
    if missing:
        raise ValueError("Missing city body text: " + ", ".join(missing))
    bundles = []
    for city in cities:
        bundles.append(
            CityBundle(
                city=city,
                documents=grouped[city],
                text=sections.get(city, ""),
            )
        )
    return bundles
