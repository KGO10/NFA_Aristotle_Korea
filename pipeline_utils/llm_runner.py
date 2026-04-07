from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import local
from typing import Iterable, List, Tuple

from tqdm import tqdm

from .llm_utils import GPTClient, validate_json_response

REQUIRED_ENV_VARS = [
    "OPENAI_ENDPOINT",
    "OPENAI_API_KEY",
    "OPENAI_API_VERSION",
    "OPENAI_MODEL",
]


def load_llm_settings_from_env() -> dict:
    env_values = {name: os.getenv(name) for name in REQUIRED_ENV_VARS}
    missing = [name for name, value in env_values.items() if not value]
    if missing:
        raise EnvironmentError(f"Missing environment variables: {', '.join(missing)}")
    return {
        "endpoint": env_values["OPENAI_ENDPOINT"],
        "api_key": env_values["OPENAI_API_KEY"],
        "api_version": env_values["OPENAI_API_VERSION"],
        "model": env_values["OPENAI_MODEL"],
        "max_workers": int(os.getenv("ARISTOTLE_LLM_WORKERS", "4")),
    }


class LLMRunner:
    def __init__(
        self,
        *,
        endpoint: str,
        api_key: str,
        api_version: str,
        model: str,
        max_workers: int = 4,
        progress_desc: str = "LLM calls",
    ) -> None:
        self.endpoint = endpoint
        self.api_key = api_key
        self.api_version = api_version
        self.model = model
        self.max_workers = max_workers
        self.progress_desc = progress_desc
        self._thread_local = local()

    def _get_thread_client(self) -> GPTClient:
        if not hasattr(self._thread_local, "client"):
            self._thread_local.client = GPTClient(
                self.endpoint,
                self.api_key,
                self.api_version,
                self.model,
            )
        return self._thread_local.client

    def _llm_worker(self, job: dict) -> dict:
        client = self._get_thread_client()
        raw_response = client.get_gpt_output_with_retry(job["prompt"])
        parsed = validate_json_response(raw_response, job["dp_field"])
        return {
            "doc_id": job["doc_id"],
            "datapoint": job["datapoint"],
            "dp_field": job["dp_field"],
            "parsed": parsed,
        }

    def run_jobs(self, jobs: Iterable[dict]) -> Tuple[List[dict], List[dict]]:
        results: List[dict] = []
        errors: List[dict] = []
        jobs = list(jobs)
        if not jobs:
            return results, errors

        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = {executor.submit(self._llm_worker, job): job for job in jobs}
            iterator = as_completed(futures)
            iterator = tqdm(iterator, total=len(futures), desc=self.progress_desc)
            for future in iterator:
                job = futures[future]
                try:
                    results.append(future.result())
                except Exception as exc:  # pylint: disable=broad-except
                    exc_str = str(exc)
                    error_type = "error_content_filter" if "content_filter" in exc_str else "error"
                    errors.append(
                        {
                            "doc_id": job.get("doc_id"),
                            "datapoint": job.get("datapoint"),
                            "error_message": exc_str,
                            "error_type": error_type,
                        }
                    )
        return results, errors


__all__ = ["LLMRunner", "load_llm_settings_from_env"]
