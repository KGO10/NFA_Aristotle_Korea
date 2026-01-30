Aristotle 2.0 extracts key datapoints from European fund prospectuses by orchestrating SQL downloads, PDF-to-text conversion, keyword-based text selection, and Azure OpenAI prompts. Use this guide to reproduce a run end-to-end.

## 1. Environment setup
- Python: 3.11 (see `.python-version` or `.venv`).
- Install dependencies: `pip install -r requirements.txt`.
- Copy `.env.example` → `.env` and populate the Azure OpenAI + database credentials used by `pipeline_utils.llm_runner` and `pipeline_utils.sql_utils`.

## 2. Required inputs
- `inputs/keywords.xlsx` and `inputs/prompts.xlsx` **must share identical `datapoint` names**; each datapoint listed in one file must exist in the other.
- Optional: `inputs/mapping.xlsx` for downstream accuracy checks.
- Documents: PDFs should live in `documents/`. The notebook downloads missing files automatically when `run_sql=True`.

## 3. Running the pipeline (`chat_GPT_data_extraction.ipynb`)
1. Configure the control cell (SQL date, `run_sql`, `run_api`, `doc_limit`, segmentation settings, etc.).
2. If `run_sql=True`, `pipeline_utils.sql_utils.doc_and_invest_identifier_query()` fetches the document list and share-class metadata.
3. `pipeline_utils.text_utils.convert_documents_to_text()` stores cached `.txt` siblings alongside the PDFs in `documents/` so analysts can audit the exact text sent downstream.
4. `pipeline_utils.selection_utils.score_documents()` selects top text segments per datapoint using keyword hits (`approach_` controls segmentation strategy).
5. The prompt-generation cell builds JSON-style instructions per doc/datapoint, stored in the run-specific `outputs/run_*/` folder.
6. When `run_api=True`, `pipeline_utils.llm_runner.LLMRunner` calls Azure OpenAI and writes `gpt_data_out.xlsx` plus diagnostics into the run folder.

## 4. Outputs
- Each run under `outputs/run_TIMESTAMP/` contains:
	- `sql_query_doc_list_results.xlsx`
	- `text_segment_selection_all.xlsx` and `text_segment_selection_threshold_based.xlsx`
	- `gpt_data_out.xlsx` (if `run_api=True`)
	- Supporting diagnostics (keyword counts, chunk size checks, tidy exports).

## 5. Troubleshooting tips
- Empty text-segment files usually mean no keyword matches; verify `keywords.xlsx` coverage and segmentation settings.
- If prompts fail to send, confirm `run_api=True` and that `prompts_collection_all_docs` is non-empty before the LLM step.
- SQL errors: ensure VPN/DB credentials are valid and the ODBC driver (`ODBC Driver 17 for SQL Server`) is installed.

Feel free to extend `pipeline_utils/` with additional helpers; notebooks should import from there to keep logic centralized.