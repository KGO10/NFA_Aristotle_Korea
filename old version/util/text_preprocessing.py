import pandas as pd
import re
# import mojimoji
import json


def text_editing(value):
    value = value.replace('\n', ' ').replace('\\n', '').replace("'", '’').replace("(", '- ').replace(")", ' -')
    value = re.sub(' +', ' ', value)
    return value

# Define a function to clean illegal characters
def remove_illegal_characters(value):
    ILLEGAL_CHARACTERS_RE = re.compile(
        r'[\000-\010]|[\013-\014]|[\016-\037]|[\x7f-\x9f]|[\ud800-\udfff]|[\uffff]'
    )
    if isinstance(value, str):
        return ILLEGAL_CHARACTERS_RE.sub("", value)
    return value

# def normalize_japanese_text(text):
#     # Remove extra spaces before or after punctuation (commas, periods, etc.)
#     text = re.sub(r'\s+([、。])', r'\1', text)  # Remove spaces before Japanese punctuation
#     text = re.sub(r'([、。])\s+', r'\1', text)  # Remove spaces after Japanese punctuation
#     text = re.sub(r'([.,!?])\s+', r'\1 ', text)  # Ensure space after English punctuation

#     # Remove spaces between Japanese and Latin characters
#     text = re.sub(r'([A-Za-z0-9])\s+([ぁ-んァ-ン一-龥])', r'\1\2', text)  # English to Japanese
#     text = re.sub(r'([ぁ-んァ-ン一-龥])\s+([A-Za-z0-9])', r'\1\2', text)  # Japanese to English

#     # Convert full-width English letters and numbers to half-width (optional)
#     text = text.translate(str.maketrans(
#         'ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺ'
#         'ａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ'
#         '０１２３４５６７８９',
#         'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
#         'abcdefghijklmnopqrstuvwxyz'
#         '0123456789'
#     ))

#     # Optional: Remove any leftover double spaces
#     text = re.sub(r'\s{2,}', ' ', text).strip()

#     return text


# def normalize_japanese_text(text, full_width_to_half=True, half_width_to_full=False, normalize_spaces=True):
#     """
#     Normalize Japanese text by converting full-width characters to half-width and vice versa,
#     and handle full-width space normalization.

#     Parameters:
#         text (str): The Japanese text to be normalized.
#         full_width_to_half (bool): Convert full-width characters to half-width (default: True).
#         half_width_to_full (bool): Convert half-width characters to full-width (default: False).
#         normalize_spaces (bool): Convert full-width spaces to half-width spaces and vice versa (default: True).

#     Returns:
#         str: The normalized Japanese text.
#     """
    
#     # Remove extra spaces before or after punctuation (commas, periods, etc.)
#     text = re.sub(r'\s+([、。])', r'\1', text)  # Remove spaces before Japanese punctuation
#     text = re.sub(r'([、。])\s+', r'\1', text)  # Remove spaces after Japanese punctuation
#     text = re.sub(r'([.,!?])\s+', r'\1 ', text)  # Ensure space after English punctuation

#     # Remove spaces between Japanese and Latin characters
#     text = re.sub(r'([A-Za-z0-9])\s+([ぁ-んァ-ン一-龥])', r'\1\2', text)  # English to Japanese
#     text = re.sub(r'([ぁ-んァ-ン一-龥])\s+([A-Za-z0-9])', r'\1\2', text)  # Japanese to English
    
#     # Normalize spaces (full-width space \u3000 to half-width space \u0020)
#     if normalize_spaces:
#         text = text.replace("\u3000", " ")  # Convert full-width space to regular space
    
#     # Convert full-width characters to half-width
#     if full_width_to_half:
#         text = mojimoji.zen_to_han(text)
    
#     # Convert half-width characters to full-width
#     if half_width_to_full:
#         text = mojimoji.han_to_zen(text)
        
#     # Optional: Remove any leftover double spaces
#     text = re.sub(r'\s{2,}', ' ', text).strip()

#     return text

# Step 1: Read the Excel file and extract the data points
def extract_datapoints_from_excel(categories_file_path):
    xls = pd.ExcelFile(categories_file_path)
    categories = {}
    for sheet_name in xls.sheet_names:
        df = pd.read_excel(xls, sheet_name=sheet_name)
        categories[sheet_name] = df
    return categories

# Step 2: Convert each column in each sheet to a list
def convert_columns_to_lists(categories):
    categories_list = {}
    for sheet_name, df in categories.items():
        categories_list[sheet_name] = {}
        for column in df.columns:
            categories_list[sheet_name][column] = df[column].tolist()
    return categories_list


def normalize_datapoint_value(value, expected_fields):
    """
    Normalize the extracted datapoint value to ensure consistent structure
    """
    if value is None or value == "N/A":
        return {field: "N/A" for field in expected_fields}
    
    # If it's already a dictionary with the expected structure
    if isinstance(value, dict):
        normalized = {}
        for field in expected_fields:
            normalized[field] = value.get(field, "N/A")
        return normalized
    
    # If it's a list, try to extract or default to N/A
    if isinstance(value, list):
        if len(value) == 1 and isinstance(value[0], dict):
            return normalize_datapoint_value(value[0], expected_fields)
        elif len(value) == len(expected_fields):
            return {field: val for field, val in zip(expected_fields, value)}
        else:
            return {field: "N/A" for field in expected_fields}
    
    # If it's a single value and we expect multiple fields
    if len(expected_fields) > 1:
        return {field: "N/A" for field in expected_fields}
    else:
        return {expected_fields[0]: str(value)}
    
def validate_json_response(response_text, expected_structure):
    """
    Validate and clean the JSON response from the LLM. Handles both single and list of objects.
    """
    try:
        # Clean the response
        cleaned_response = response_text.replace("```json", "").replace("```", "").strip()

        # Parse JSON (can be a list or a single dict)
        parsed_response = json.loads(cleaned_response)

        # Ensure we have a list for uniform handling
        if isinstance(parsed_response, dict):
            parsed_response = [parsed_response]
        elif not isinstance(parsed_response, list):
            raise ValueError("Response is not a valid JSON object or list of objects.")

        validated_responses = []
        for entry in parsed_response:
            # Validate required fields
            required_fields = ["DocId", "Name_JP", "DataPoints"]
            for field in required_fields:
                if field not in entry:
                    raise ValueError(f"Missing required field: {field}")
            validated_responses.append(entry)

        return validated_responses

    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON format: {str(e)}")
    except Exception as e:
        raise ValueError(f"Response validation error: {str(e)}")