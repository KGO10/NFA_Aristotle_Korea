from __future__ import annotations

import logging
import re
from typing import Iterable

import pandas as pd

logger = logging.getLogger(__name__)


def split_by_page(text: str) -> list[str]:
    """Split text extracted with page markers into per-page chunks."""
    if not text:
        return []

    split_by_page_results: list[str] = []
    page_tokens = text[-250:].split()
    digits = re.findall("\d+", page_tokens[-1]) if page_tokens else []
    if not digits:
        logger.warning("Could not determine last page marker; returning raw text")
        return [text]

    max_page_number = int(digits[0])
    page_counter = 0
    while page_counter <= max_page_number:
        start_pattern = re.search(f"_PAGE_START_{page_counter}", text)
        if not isinstance(start_pattern, re.Match):
            break
        end_pattern = re.search(f"_PAGE_END_{page_counter}", text)
        if not isinstance(end_pattern, re.Match):
            break
        split_by_page_results.append(text[start_pattern.start(): end_pattern.end()])
        page_counter += 1
    logger.debug("Split text into %s pages", len(split_by_page_results))
    return split_by_page_results


def determine_txt_segments(
    text: str,
    keywords: Iterable[re.Pattern],
    distance_threshold: int = 100,
    distance_interval: int = 100,
):
    compiled_patterns = [kw if hasattr(kw, "finditer") else re.compile(kw) for kw in keywords]
    finds: list[dict[str, int | str]] = []
    for kw in compiled_patterns:
        for match in kw.finditer(text):
            start, end = match.start(), match.end()
            mid = start + (end - start) // 2
            finds.append({"keyword": kw.pattern, "start": start, "end": end, "mid": mid})

    if not finds:
        logger.debug("No keywords found for custom segmentation.")
        return pd.NA

    kw_finds_per_doc = pd.DataFrame(finds).sort_values("mid").reset_index(drop=True)
    kw_finds_per_doc["distance"] = kw_finds_per_doc["mid"] - kw_finds_per_doc["mid"].shift(1)
    kw_finds_per_doc = kw_finds_per_doc[kw_finds_per_doc["distance"] <= distance_threshold]

    cluster_collection: list[list[int]] = []
    cluster: list[int] = []
    for idx in kw_finds_per_doc.index:
        if not cluster:
            cluster = [idx]
            continue
        if cluster[-1] == idx - 1:
            cluster.append(idx)
        else:
            cluster_collection.append(cluster)
            cluster = [idx]
    if cluster:
        cluster_collection.append(cluster)

    text_segment_indices: list[list[int]] = []
    for cluster in cluster_collection:
        if len(cluster) == 1:
            match_mid = int(kw_finds_per_doc.loc[cluster[0]].mid)
            start_idx = max(0, match_mid - distance_interval)
            end_idx = match_mid + distance_interval
            text_segment_indices.append([start_idx, end_idx])
        else:
            start_mid = int(kw_finds_per_doc.loc[cluster[0]].mid)
            end_mid = int(kw_finds_per_doc.loc[cluster[-1]].mid)
            start_idx = max(0, start_mid - distance_interval)
            end_idx = end_mid + distance_interval
            text_segment_indices.append([start_idx, end_idx])

    logger.debug("Identified %s custom segments", len(text_segment_indices))
    return text_segment_indices


__all__ = [
    "determine_txt_segments",
    "split_by_page",
]
