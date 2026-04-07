import pyodbc
import pandas as pd

def dm_search(doc_ids):
    query = f'''
        select distinct(ss.SecId), ss.SecurityName, mi.Name as JapaneseName, dim.DocumentId, ii.Identifier as EDINET_ID
        from SecurityData.dbo.SecuritySearch ss 
        left join DocumentData.dbo.DocumentInvestmentMapping dim on ss.SecId = dim.InvestmentId 
        left join DocumentData.dbo.DocumentInfo doc on dim.DocumentId = doc.DocumentId 
        left join DocumentData.dbo.DocumentAttribute da on dim.DocumentId = da.DocumentId 
        left join DocumentData.dbo.DocumentStatus docs on dim.DocumentId=docs.DocumentId
        left join CurrentData..InvestmentIdentifier ii on ss.SecId = ii.InvestmentId and ii.IdentifierType = 43
        left join CurrentData.dbo.MultilingualInvestment mi on ss.SecId = mi.InvestmentId and mi.LanguageId = '0L00000204' -- Japanese
        where doc.DocumentType in (1, 5) 
    --    and dim.DocumentId in ('531629982', '531629983', '531630001', '531630014', '531630022', '531630081', '532399948', '532399967', '532400075')
        and dim.DocumentId in ({doc_ids});
        '''

    connection = pyodbc.connect('DRIVER={ODBC Driver 17 for SQL Server};SERVER=DCRODBPRDDB6001;Trusted_Connection=yes;')
    cursor = connection.cursor()
    cursor.execute(query)
    col_names = [column[0] for column in cursor.description]
    sql_data = cursor.fetchall()
    cursor.close()
    connection.close()
    df = pd.DataFrame.from_records(sql_data, columns=col_names)
    return df

