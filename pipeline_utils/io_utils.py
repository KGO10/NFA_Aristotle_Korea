from __future__ import annotations

from pathlib import Path
from typing import Iterable, Union


def _normalize_exclusions(exclude: Iterable[Union[str, Path]] | None) -> set[Path]:
    """Normalize user-provided exclude entries to resolved Path objects."""
    if not exclude:
        return set()
    normalized: set[Path] = set()
    for entry in exclude:
        normalized.add(Path(entry).resolve())
    return normalized


def latest_output_subfolder(root: str, exclude: Iterable[Union[str, Path]] | None = None) -> Path:
    """Return the most recently modified run folder under the given root."""
    root_path = Path(root)
    if not root_path.exists():
        raise FileNotFoundError(f"Output root '{root}' does not exist.")

    exclude_resolved = _normalize_exclusions(exclude)
    candidate_dirs = [
        path for path in root_path.iterdir()
        if path.is_dir() and path.resolve() not in exclude_resolved
    ]
    if not candidate_dirs:
        raise FileNotFoundError(f"No completed runs found inside '{root}'.")

    return max(candidate_dirs, key=lambda path: path.stat().st_mtime)


def resolve_existing_output_dir(
    root: str,
    override: str | None = None,
    exclude: Iterable[Union[str, Path]] | None = None,
) -> Path:
    """Resolve an output directory based on override or most recent run."""
    if override:
        candidate = Path(root) / override
        if not candidate.exists():
            raise FileNotFoundError(f"Specified override folder '{candidate}' does not exist.")
        return candidate

    return latest_output_subfolder(root, exclude=exclude)
