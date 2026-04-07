from datetime import datetime
from util.gpt_client import GPTClient

today = datetime.today().date()
today_string = today.strftime('%Y-%m-%d')

language = 'Korean'

use_dictionary = False  # Set to False to use DocumentId directly from Excel

# File paths
paths = {
    'doc_list': "../Aristotle/Document_List/document_list.pkl",
    'doc_dict': "../Aristotle/Document_List/documents_dict.pkl",
    'input_excel': "../Aristotle/Document_List/funds_input.xlsx",
    'selection_aristotle': f"../Aristotle/Aristotle_Selection\\{language}_Aristotle_Output-{today_string}.xlsx",
    'output_aristotle': f"../Aristotle/LLM_Predictions\\Aristotle_LLM-{today_string}.xlsx",
    'pdf_download': "../Aristotle/Documents",
    'categories': f"../Aristotle/Aristotle_Categories_and_Prompts\\Categories_{language}.xlsx",
    'prompts': "../Aristotle/Aristotle_Categories_and_Prompts\\LLM_Prompts.xlsx",
    'standard_texts': f"../Aristotle/Aristotle_Categories_and_Prompts\\Restrictions_{language}.xlsx"
}

gpt_client = GPTClient("https://modc-stg-westus-gpt-research.openai.azure.com/",
            "77cfdea618b34064a06942c654dce39c",
            "2024-02-15-preview",
            "gpt-4o-2024-05-13-research")