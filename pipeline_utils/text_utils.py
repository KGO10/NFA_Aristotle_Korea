from __future__ import annotations

import os
import pickle
import re
from pathlib import Path
from typing import Iterable, Tuple

import fitz  # PyMuPDF


def text_extract_incl_pp(documents_folder: str, doc_name: str) -> str:
    """Extract raw text from a PDF while annotating page boundaries."""
    doc_path = os.path.join(documents_folder, doc_name)
    doc = fitz.open(doc_path)
    doc_i_text: list[str] = []
    for counter, page in enumerate(doc):
        doc_i_text.append(f"_PAGE_START_{counter}")
        doc_i_text.append(page.get_text())
        doc_i_text.append(f"_PAGE_END_{counter}")
    return " ".join(doc_i_text)


def clean_pdf_text(text: str) -> str:
    """Clean extracted PDF text while preserving paragraph breaks."""
    if not isinstance(text, str):
        return ""
    text = re.sub(r"\\n", "\n", text)
    text = text.replace("\xa0", " ")
    text = re.sub(r"\r", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"\n\s*\n", "\n\n", text)
    text = re.sub(r"\n", "<NEWLINE>", text)
    text = re.sub(r"\s+", " ", text)
    text = text.replace("<NEWLINE>", "\n")
    return text.strip()


def sentence_cache_file(sentence_cache_dir: Path, doc_id: str) -> Path:
    return sentence_cache_dir / f"{doc_id}.pkl"


def _increment_cache_counter(cache_stats: dict, key: str) -> None:
    cache_stats[key] = cache_stats.get(key, 0) + 1


def load_or_create_document_text(
    doc_id: str,
    documents_folder: str,
    sentence_cache_dir: Path,
    cache_stats: dict,
) -> str:
    """Load cached text for a document or create it from the PDF if missing."""
    cache_path = sentence_cache_file(sentence_cache_dir, doc_id)
    txt_path = Path(documents_folder) / f"{doc_id}.txt"

    if cache_path.exists():
        try:
            cached_text = pickle.loads(cache_path.read_bytes())
        except (pickle.UnpicklingError, EOFError):
            _increment_cache_counter(cache_stats, "misses")
            cache_path.unlink(missing_ok=True)
        else:
            _increment_cache_counter(cache_stats, "hits")
            return cached_text

    if txt_path.exists():
        try:
            cached_text = txt_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            _increment_cache_counter(cache_stats, "misses")
            txt_path.unlink(missing_ok=True)
        else:
            _increment_cache_counter(cache_stats, "hits")
            cache_path.write_bytes(pickle.dumps(cached_text))
            return cached_text

    _increment_cache_counter(cache_stats, "misses")
    text_with_page_num = text_extract_incl_pp(documents_folder, f"{doc_id}.pdf")
    text_with_page_num = clean_pdf_text(text_with_page_num)
    cache_path.write_bytes(pickle.dumps(text_with_page_num))
    txt_path.write_text(text_with_page_num, encoding="utf-8")
    return text_with_page_num


def convert_documents_to_text(
    document_list: Iterable[str],
    documents_folder: str,
    sentence_cache_dir: Path,
    cache_stats: dict,
) -> Tuple[dict[str, str], list[bool]]:
    """Return a dict of doc_id -> cleaned text for the provided documents."""
    pdfs_as_text_collection: dict[str, str] = {}
    text_conversion_success: list[bool] = []

    for file_name in document_list:
        base_name = Path(file_name).stem
        txt_filename = f"{base_name}.txt"
        txt_path = Path(documents_folder) / txt_filename
        if txt_path.exists():
            print("Reading in ", txt_filename)
        else:
            print("Creating ", txt_filename)

        text_value = load_or_create_document_text(
            doc_id=base_name,
            documents_folder=documents_folder,
            sentence_cache_dir=sentence_cache_dir,
            cache_stats=cache_stats,
        )
        pdfs_as_text_collection[base_name] = text_value
        text_conversion_success.append(True)

    return pdfs_as_text_collection, text_conversion_success
