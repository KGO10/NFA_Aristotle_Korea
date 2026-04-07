# import os
import pandas as pd
# import openpyxl
from util.sql_query import dm_search

def get_dictionary():
    # path = os.getcwd()
    file = "../Aristotle/Document_List/funds_input.xlsx"
    df_aristo = pd.read_excel(file)
    docids = df_aristo["DocumentId"].tolist()

    docids_string = ", ".join(str(x) for x in docids)

    dm_results = dm_search(docids_string)

    df_final = pd.merge(dm_results, df_aristo, how="left", on="DocumentId")
    df_final.drop_duplicates(inplace=True)
    
    return df_final

