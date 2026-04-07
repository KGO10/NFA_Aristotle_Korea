from __future__ import annotations

import json
import time
from typing import Any, Iterable
from openai import AzureOpenAI


def clean_json_payload(response_text: str) -> str:
    cleaned_response = response_text.strip()
    if cleaned_response.startswith("```"):
        cleaned_response = cleaned_response.replace("```json", "", 1)
        cleaned_response = cleaned_response.replace("```", "")
    return cleaned_response.strip()


def validate_json_response(response_text: str, dp_field: str) -> list[dict[str, Any]]:
    """Validate and clean the JSON response from the LLM."""
    cleaned_response = clean_json_payload(response_text)
    parsed_response = json.loads(cleaned_response)

    required_fields = ["doc_id", "ISIN", dp_field]

    if not isinstance(parsed_response, list):
        raise ValueError("Response is not a list of JSON objects")

    for item in parsed_response:
        for field in required_fields:
            if field not in item:
                raise ValueError(f"Missing required field: {field} in one of the objects")
    return parsed_response


class GPTClient:
    """Thin wrapper around AzureOpenAI with retry logic."""

    def __init__(self, end_point: str, api_key: str, api_version: str, model: str):
        self.client = AzureOpenAI(
            azure_endpoint=end_point,
            api_key=api_key,
            api_version=api_version,
        )
        self.model = model

    def get_gpt_output_with_retry(self, prompt: str, max_retry: int = 10) -> str:
        retry = 0
        while True:
            try:
                message_text = [{"role": "user", "content": prompt}]
                completion = self.client.chat.completions.create(
                    model=self.model,
                    messages=message_text,
                    temperature=0.2,
                )
                return completion.choices[0].message.content
            except Exception as exc:  # pylint: disable=broad-except
                exc_str = str(exc)
                # Content filter hits are permanent — retrying won't help.
                if "content_filter" in exc_str or (
                    hasattr(exc, "status_code") and exc.status_code == 400  # type: ignore[union-attr]
                    and "content_filter" in exc_str
                ):
                    raise exc
                retry += 1
                if retry > max_retry:
                    raise exc
                wait_time = min(2 ** retry, 60)
                print(f"Retrying ({retry}/{max_retry}) due to error: {exc}")
                time.sleep(wait_time)