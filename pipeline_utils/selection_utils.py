from __future__ import annotations

import logging
import os
import re
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np
import pandas as pd
import tiktoken
from nltk.corpus import stopwords
from nltk.tokenize import TextTilingTokenizer

try:  # Optional dependency for local embeddings
    from sentence_transformers import SentenceTransformer
except ImportError:  # pragma: no cover - handled at runtime
    SentenceTransformer = None  # type: ignore[assignment]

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
    approach = approach.lower()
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


def _normalize_selection_approach(approach: str) -> tuple[str, bool]:
    base_approach = (approach or "sentence").lower()
    use_embedding_rerank = False
    if base_approach.endswith("_embedding"):
        use_embedding_rerank = True
        base_approach = base_approach[: -len("_embedding")]

    allowed = {"sentence", "page", "segment_nltk", "segment_custom"}
    if base_approach not in allowed:
        raise ValueError(
            "Approach must be one of 'sentence', 'page', 'segment_nltk', 'segment_custom', "
            "optionally with a '_embedding' suffix."
        )
    return base_approach, use_embedding_rerank


class RealityCheckKG:
    """Embedding-based scorer that boosts keyword hits using datapoint prompts."""

    def __init__(
        self,
        datapoint_contexts: Dict[str, str],
        *,
        local_model_name: str | None = None,
        local_model_device: str | None = None,
        batch_size: int = 16,
        keyword_weight: float = 0.5,
        **_ignored: object,
    ) -> None:
        self.datapoint_contexts = {
            datapoint: context.strip()
            for datapoint, context in datapoint_contexts.items()
            if isinstance(context, str) and context.strip()
        }
        self.local_model_name = (
            local_model_name
            or os.getenv("REALITY_CHECK_LOCAL_MODEL")
            or "paraphrase-multilingual-MiniLM-L12-v2"
        )
        self.local_model_device = local_model_device or os.getenv("REALITY_CHECK_LOCAL_DEVICE")
        if not self.datapoint_contexts:
            raise ValueError("RealityCheck requires at least one datapoint context.")
        if SentenceTransformer is None:
            raise EnvironmentError(
                "RealityCheck local embeddings require the 'sentence-transformers' package."
            )
        if not self.local_model_name:
            raise EnvironmentError("RealityCheck needs a local embedding model name.")
        if _ignored:
            logger.info("Ignoring unsupported RealityCheck settings: %s", ", ".join(sorted(_ignored.keys())))

        self._local_model: Any | None = None
        self.batch_size = max(1, batch_size)
        self.keyword_weight = min(max(keyword_weight, 0.0), 1.0)

    def _embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        self._ensure_local_model()
        vectors = self._local_model.encode(  # type: ignore[union-attr]
            texts,
            convert_to_numpy=True,
            show_progress_bar=False,
            batch_size=self.batch_size,
            device=self.local_model_device,
        )
        return [vector.tolist() for vector in np.asarray(vectors)]

    def _ensure_local_model(self) -> None:
        if self._local_model is None:
            if SentenceTransformer is None:
                raise EnvironmentError(
                    "sentence-transformers is not installed; install it to use RealityCheck."
                )
            init_kwargs = {}
            if self.local_model_device:
                init_kwargs["device"] = self.local_model_device
            self._local_model = SentenceTransformer(self.local_model_name, **init_kwargs)

    @staticmethod
    def _cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
        if not vec_a or not vec_b:
            return 0.0
        array_a = np.asarray(vec_a, dtype=float)
        array_b = np.asarray(vec_b, dtype=float)
        denom = np.linalg.norm(array_a) * np.linalg.norm(array_b)
        if denom == 0:
            return 0.0
        return float(np.dot(array_a, array_b) / denom)

    def apply(self, scores_df: pd.DataFrame) -> pd.DataFrame:
        if scores_df.empty:
            return scores_df
        applicable_datapoints = [
            datapoint for datapoint in scores_df["datapoint"].unique() if datapoint in self.datapoint_contexts
        ]
        if not applicable_datapoints:
            logger.warning("RealityCheck requested but no datapoint prompts found; skipping.")
            return scores_df

        dp_context_map = {dp: self.datapoint_contexts[dp] for dp in applicable_datapoints}
        dp_embeddings = self._embed_texts(list(dp_context_map.values()))
        dp_vectors = dict(zip(dp_context_map.keys(), dp_embeddings))

        candidate_mask = scores_df["datapoint"].isin(dp_vectors)
        working_df = scores_df[candidate_mask].copy()
        if working_df.empty:
            return scores_df

        segment_embeddings = self._embed_texts(working_df["text_segment"].fillna("").tolist())
        datapoints_sequence = working_df["datapoint"].tolist()
        working_df["reality_check_score"] = [
            (self._cosine_similarity(segment_vec, dp_vectors[dp]) + 1) / 2
            for segment_vec, dp in zip(segment_embeddings, datapoints_sequence)
        ]
        working_df["reality_check_score"] = working_df["reality_check_score"].clip(lower=0.0, upper=1.0)

        keyword_max = working_df.groupby(["doc_id", "datapoint"])["score"].transform("max").replace(0, 1)
        working_df["keyword_score_norm"] = working_df["score"] / keyword_max

        working_df["selection_score"] = (
            self.keyword_weight * working_df["keyword_score_norm"]
            + (1 - self.keyword_weight) * working_df["reality_check_score"]
        )

        updated_df = scores_df.copy()
        if "reality_check_score" not in updated_df.columns:
            updated_df["reality_check_score"] = 0.0
        if "selection_score" not in updated_df.columns:
            updated_df["selection_score"] = updated_df["score"]
        if "keyword_score_norm" not in updated_df.columns:
            updated_df["keyword_score_norm"] = 0.0

        update_columns = ["reality_check_score", "selection_score", "keyword_score_norm"]
        updated_df.loc[working_df.index, update_columns] = working_df[update_columns]
        return updated_df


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
    datapoint_contexts: Dict[str, str] | None = None,
    reality_check_cfg: dict | None = None,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    segment_approach, use_embedding_rerank = _normalize_selection_approach(approach)
    keywords_by_datapoint = {
        datapoint: keywords_df[keywords_df["datapoint"] == datapoint]["keyword"].tolist()
        for datapoint in keywords_df["datapoint"].unique()
    }
    def _compile_keyword(kw: str) -> re.Pattern:
        # If the keyword already contains regex metacharacters treat it as a
        # raw pattern; otherwise wrap it in word-boundary anchors.
        if re.search(r"\\[sSwWdDbBpP]|[|(\[{.+*?^$]", kw):
            return re.compile(kw)
        return re.compile(rf"\b{re.escape(kw)}\b")

    compiled_keywords_by_datapoint: Dict[str, list[re.Pattern]] = {
        datapoint: [_compile_keyword(keyword) for keyword in keywords]
        for datapoint, keywords in keywords_by_datapoint.items()
    }

    rows: list[dict] = []
    encoding = tiktoken.encoding_for_model(encoding_name)

    for doc_id_str, text_whole_doc in pdfs_as_text_collection.items():
        doc_id_key = str(doc_id_str)
        shareclass_data = doc_list[doc_list["DocumentId"].astype(str) == doc_id_key].copy()
        if shareclass_data.empty:
            logger.warning("No shareclass metadata for document %s", doc_id_key)
            continue
        fund_shareclass_terms = _build_shareclass_terms(shareclass_data)
        doc_lang = str(shareclass_data["DocLanguage"].iloc[0]).lower()
        text_segments = _segment_text(
            text_whole_doc,
            segment_approach,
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
                            "doc_id": doc_id_key,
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
        text_segment_scores_out["doc_id"] = text_segment_scores_out["doc_id"].astype(str)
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

    if "score" in text_segment_scores_out.columns:
        text_segment_scores_out["selection_score"] = text_segment_scores_out["score"]
    else:
        text_segment_scores_out["selection_score"] = 0
    if "reality_check_score" not in text_segment_scores_out.columns:
        text_segment_scores_out["reality_check_score"] = 0.0
    if "keyword_score_norm" not in text_segment_scores_out.columns:
        text_segment_scores_out["keyword_score_norm"] = 0.0

    should_apply_reality_check = bool(reality_check_cfg and datapoint_contexts)
    if use_embedding_rerank and not reality_check_cfg:
        logger.warning(
            "Embedding-enhanced approach '%s' selected but RealityCheck is disabled; falling back to keyword-only ranking.",
            approach,
        )

    if should_apply_reality_check:
        assert reality_check_cfg is not None
        assert datapoint_contexts is not None
        try:
            rc = RealityCheckKG(datapoint_contexts=datapoint_contexts, **reality_check_cfg)
            if use_embedding_rerank:
                text_segment_scores_out = rc.apply(text_segment_scores_out)
            else:
                # Performance mode: when embeddings are confidence-only, score just the
                # currently selected top-N keyword segments instead of all candidates.
                keyword_top_n = (
                    text_segment_scores_out.sort_values(
                        ["doc_id", "datapoint", "selection_score"],
                        ascending=[True, False, False],
                    )
                    .groupby(["doc_id", "datapoint"], as_index=False)
                    .head(max_n_text_segments)
                    .copy()
                )
                if not keyword_top_n.empty:
                    keyword_top_n = rc.apply(keyword_top_n)
                    update_cols = ["reality_check_score", "keyword_score_norm"]
                    text_segment_scores_out.loc[keyword_top_n.index, update_cols] = keyword_top_n[update_cols]
        except Exception as exc:  # pylint: disable=broad-except
            logger.error("RealityCheck scoring failed: %s", exc)
            print(f"RealityCheck scoring failed: {exc}")
    elif reality_check_cfg and not datapoint_contexts:
        logger.warning("RealityCheck requested but datapoint_contexts was None; skipping embedding scoring.")

    text_segment_selection = (
        text_segment_scores_out.sort_values(["doc_id", "datapoint", "selection_score"], ascending=[True, False, False])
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


__all__ = ["score_documents", "RealityCheckKG"]