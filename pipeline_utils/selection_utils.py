from __future__ import annotations

import logging
import re
from typing import Dict, Iterable, List, Sequence, Tuple

import pandas as pd
import tiktoken
from nltk.corpus import stopwords
from nltk.tokenize import TextTilingTokenizer

from .text_selection_algorithm import determine_txt_segments, split_by_page

logger = logging.getLogger(__name__)


def sc_legal_name_minus_fund_name(shareclass_name: str, fund_name: str) -> str | None:
    fund_name_elements = fund_name.split()
    result = shareclass_name
    for element in fund_name_elements:
        result = result.replace(element, "")
    result = result.strip()
    if not result or len(result.split()) <= 2:
        return None
    return result


def extract_short_sc_extensions(text: str) -> str | None:
    words = text.split()
    if len(words) > 2:
        return " ".join(words[:-2])
    return None


def _build_shareclass_terms(shareclass_data: pd.DataFrame) -> list[str]:
    terms: list[str] = []
    fund_name = shareclass_data["FundName"].unique()[0]
    terms.append(fund_name)
    terms.extend(shareclass_data["ISIN"].dropna().astype(str).tolist())
    for sc_name in shareclass_data["SecurityName"].dropna().astype(str):
        sc_no_fund = sc_legal_name_minus_fund_name(sc_name, fund_name)
        if sc_no_fund and not sc_no_fund.isspace():
            terms.append(sc_no_fund)
        sc_extension = extract_short_sc_extensions(sc_name)
        if sc_extension and not sc_extension.isspace():
            terms.append(sc_extension)
    return list(dict.fromkeys(terms))


def _segment_text(
    text: str,
    approach: str,
    compiled_keywords_by_datapoint: Dict[str, Sequence[re.Pattern]],
    doc_lang: str,
    distance_threshold: int,
    distance_interval: int,
) -> list[str]:
    if approach == "sentence":
        return [segment for segment in text.split(". ") if segment]
    if approach == "page":
        return split_by_page(text)
    if approach == "segment_nltk":
        stopword_list = stopwords.words(doc_lang)
        tokenizer = TextTilingTokenizer(stopwords=stopword_list)
        return tokenizer.tokenize(text)
    if approach == "segment_custom":
        segments: list[str] = []
        for compiled_keywords in compiled_keywords_by_datapoint.values():
            text_segment_indices = determine_txt_segments(
                text,
                compiled_keywords,
                distance_threshold=distance_threshold,
                distance_interval=distance_interval,
            )
            if isinstance(text_segment_indices, list):
                for start, end in text_segment_indices:
                    segments.append(text[start:end])
        return segments
    return text.split(". ")


def score_documents(
    pdfs_as_text_collection: Dict[str, str],
    doc_list: pd.DataFrame,
    keywords_df: pd.DataFrame,
    approach: str,
    distance_threshold: int,
    distance_interval: int,
    max_n_text_segments: int,
    max_text_chunk_tokens: int,
    encoding_name: str = "gpt-4o",
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    keywords_by_datapoint = {
        datapoint: keywords_df[keywords_df["datapoint"] == datapoint]["keyword"].tolist()
        for datapoint in keywords_df["datapoint"].unique()
    }
    compiled_keywords_by_datapoint: Dict[str, list[re.Pattern]] = {
        datapoint: [re.compile(rf"\b{re.escape(keyword)}\b") for keyword in keywords]
        for datapoint, keywords in keywords_by_datapoint.items()
    }

    rows: list[dict] = []
    encoding = tiktoken.encoding_for_model(encoding_name)

    for doc_id_str, text_whole_doc in pdfs_as_text_collection.items():
        doc_id_int = int(doc_id_str)
        shareclass_data = doc_list[doc_list["DocumentId"] == doc_id_int].copy()
        if shareclass_data.empty:
            logger.warning("No shareclass metadata for document %s", doc_id_int)
            continue
        fund_shareclass_terms = _build_shareclass_terms(shareclass_data)
        doc_lang = str(shareclass_data["DocLanguage"].iloc[0]).lower()
        text_segments = _segment_text(
            text_whole_doc,
            approach,
            compiled_keywords_by_datapoint,
            doc_lang,
            distance_threshold,
            distance_interval,
        )
        for segmented_text in text_segments:
            for datapoint, compiled_patterns in compiled_keywords_by_datapoint.items():
                segmented_text_keyword_score = 0
                keywords_found: list[str] = []
                for pattern in compiled_patterns:
                    matches = pattern.findall(segmented_text)
                    if matches:
                        keywords_found.append(pattern.pattern)
                        segmented_text_keyword_score += len(matches)
                if segmented_text_keyword_score >= 1:
                    rows.append(
                        {
                            "doc_id": doc_id_int,
                            "datapoint": datapoint,
                            "text_segment": segmented_text,
                            "score": segmented_text_keyword_score,
                            "keywords_found": keywords_found,
                            "investment_identifiers": fund_shareclass_terms,
                        }
                    )

    if rows:
        text_segment_scores_out = pd.DataFrame(rows)
        text_segment_scores_out["text_length"] = text_segment_scores_out["text_segment"].str.len()
        text_segment_scores_out["token_count"] = text_segment_scores_out["text_segment"].apply(
            lambda segment: len(encoding.encode(str(segment)))
        )
        text_segment_scores_out["doc_id"] = text_segment_scores_out["doc_id"].astype(int)
    else:
        text_segment_scores_out = pd.DataFrame(
            columns=[
                "doc_id",
                "datapoint",
                "text_segment",
                "score",
                "keywords_found",
                "investment_identifiers",
                "text_length",
                "token_count",
            ]
        )
    text_segment_selection = (
        text_segment_scores_out.sort_values(["doc_id", "datapoint", "score"], ascending=[True, False, False])
        .groupby(["doc_id", "datapoint"], as_index=False)
        .head(max_n_text_segments)
    )

    chunk_rows: List[dict] = []
    for doc_id in text_segment_selection["doc_id"].unique():
        doc_subset = text_segment_selection[text_segment_selection["doc_id"] == doc_id]
        for datapoint in doc_subset["datapoint"].unique():
            dp_subset = doc_subset[doc_subset["datapoint"] == datapoint]
            if dp_subset.empty:
                continue
            concatenated_text = "".join(dp_subset["text_segment"])
            chunk_rows.append(
                {
                    "doc_id": doc_id,
                    "datapoint": datapoint,
                    "len_chars": len(concatenated_text),
                    "len_pages": len(dp_subset),
                    "tokens": len(encoding.encode(concatenated_text)),
                }
            )
    chunk_size_check_df = pd.DataFrame(
        chunk_rows,
        columns=["doc_id", "datapoint", "len_chars", "len_pages", "tokens"],
    )
    over_limit = chunk_size_check_df[chunk_size_check_df["tokens"] > max_text_chunk_tokens]
    if not over_limit.empty:
        logger.warning(
            "Found %s segments exceeding token threshold of %s",
            len(over_limit),
            max_text_chunk_tokens,
        )

    return text_segment_scores_out, text_segment_selection, chunk_size_check_df


__all__ = ["score_documents"]
