from __future__ import annotations
from typing import Sequence

import pandas as pd
import pyodbc

__all__ = ["accuracy_data_check_sql", "doc_and_invest_identifier_query"]


def _default_connection() -> pyodbc.Connection:
    return pyodbc.connect(
        "DRIVER={ODBC Driver 17 for SQL Server};SERVER=DCRODBPRDDB6001;Trusted_Connection=yes;"
    )


def _rows_to_df(rows: list[tuple], columns: list[str]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame.from_records(rows, columns=columns)


def doc_and_invest_identifier_query(
    since: str,
    *,
    connection: pyodbc.Connection | None = None,
) -> pd.DataFrame:
    query = """-- Define eligible funds for prospectus review process
        WITH ShareListNordics AS (
            SELECT 
                ss.SecId,
                ss.FundId,
                ss.Universe
            FROM [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].SecurityData.dbo.SecuritySearch ss
            LEFT JOIN [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].CurrentData.dbo.FundCompanyLink fcl 
                ON ss.FundId = fcl.FundId
            WHERE 
                (
                    ss.CountryId IN ('SWE')
                    AND ss.Status = '1'
                    AND ss.Universe IN ('/OEIC/', '/OEIC/ETF/', '/FCP/', '/SICAV/', '/CEIC/')
                )
                OR (
                    ss.Status = '1' 
                    AND fcl.CompanyType = '15'
                    AND fcl.CompanyId IN (
                        '0C0000B7C1','0C0000AW71','0C00009C01','0C000093ZU','0C0000ARS8','0C00008ZV7','0C00009BXP','0C000090BD',
                        '0C00008ZJK','0C0000BNUG','0C00008ZJL','0C0000B1VI','0C00008ZJG','0C0000AR6N','0C0000B3BW','0C0000BQ3C',
                        '0C00008YMB','0C0000AVA2','0C00008Z17','0C00008YME','0C00008YMG','0C0000AOFG','0C0000AYPY','0C00001MOS',
                        '0C0000BSEO','0C000093KY','0C00009C00','0C0000BI6H','0C0000ACLF','0C00001MOT','0C00009CR7','0C00001U2M',
                        '0C00008YOG','0C0000AS28','0C00008YYK','0C0000AS1Z','0C00008YQH','0C0000AQXB','0C00008UQD','0C0000B1K8',
                        '0C00009C68','0C0000B5GZ','0C00008YRR','0C00001Q2A','0C00008UI3','0C0000B6NJ','0C0000A58C','0C00008UHB',
                        '0C0000B0WE','0C00008UHJ','0C00001Q3F','0C000093KZ','0C00008UHN','0C000023I5','0C00001Q3L','0C00001Q3M',
                        '0C0000CIK9','0C00001Q3O','0C0000AVS9','0C0000BV51','0C0000BIFB','0C000093LA','0C000093LB','0C0000B0WO',
                        '0C00008YRS','0C0000927V','0C0000B4WH','0C00008YZ8','0C000093L7','0C0000B0UZ','0C0000BDYF','0C000090AA',
                        '0C0000B7SC','0C000099ZS','0C000090CR','0C0000B0V0','0C0000B0V1','0C0000ARFB','0C000090D4','0C000090BH',
                        '0C000090CV','0C000090AU','0C000090CU','0C000090AT','0C0000C80V','0C0000B0V3','0C000090AV','0C000093L0',
                        '0C000090DN','0C000093L1','0C000090CT','0C00009NOX','0C0000BEOJ','0C000093L2','0C00008ZHC','0C000090DC',
                        '0C00008ZH9','0C000090DG','0C000090AH','0C00008ZHA','0C00008ZHB','0C0000ARPL','0C00001RDO','0C0000B130',
                        '0C00009FTM','0C0000ARMC','0C0000AVPR','0C00001RP3','0C0000ACD9','0C00009TJ8','0C00009C01','0C00008ZBV',
                        '0C00008UDS','0C0000AR1M','0C00009UMF','0C0000926D','0C000090B5','0C0000B7FK','0C00001OXB','0C0000AVT0',
                        '0C00001OXE','0C0000B8NK','0C0000AVS4','0C0000B2A4','0C0000BCXE','0C00008YKL','0C0000BLCM','0C0000BF29',
                        '0C0000B8NJ','0C0000BF7U','0C0000DUEF','0C0000E57A','0C0000F968','0C0000FFZE'
                    )
                )
        ),

        -- Get list of all prospectuses belonging to the eligible funds, in specific languages
        AllDocs AS (
            SELECT 
                s.SecId,
                s.FundId,
                s.Universe,
                docs.DocLibStatus,
                doc.DocumentId,
                doc.DocumentEffectiveDate,
                docs.CompletedTime,
                da.AttributeId,  
                CASE 
                    WHEN docs.DocLibStatus = 1 THEN 'Complete'
                    WHEN docs.DocLibStatus IN (0,2) THEN 'NewOrPending'
                END AS DocType
            FROM ShareListNordics s
            LEFT JOIN DocumentData.dbo.DocumentInvestmentMapping dim WITH (NOLOCK)
                ON s.SecId = dim.InvestmentId
            LEFT JOIN DocumentData.dbo.DocumentInfo doc WITH (NOLOCK)
                ON dim.DocumentId = doc.DocumentId
            LEFT JOIN DocumentData.dbo.DocumentStatus docs WITH (NOLOCK)
                ON dim.DocumentId = docs.DocumentId
            LEFT JOIN DocumentData.dbo.DocumentAttribute da WITH (NOLOCK)
                ON da.DocumentId = dim.DocumentId
            WHERE 
                doc.DocumentType IN (1,9) -- prospectuses
                AND doc.DWStatus <> 3
                AND da.AttributeId IN (472) --languages of prospectuses
                AND docs.DocLibStatus IN (0,1,2)
        ),

        -- Get the latest document per SecId and DocType (Complete or Pending)
        LatestDocs AS (
            SELECT *
            FROM (
                SELECT 
                    SecId,
                    FundId,
                    Universe,
                    DocLibStatus,
                    DocumentId,
                    DocumentEffectiveDate,
                    CompletedTime,
                    DocType,
                    AttributeId,
                    ROW_NUMBER() OVER (
                        PARTITION BY SecId, DocType
                        ORDER BY DocumentEffectiveDate DESC, DocumentId DESC
                    ) AS rn
                FROM AllDocs
            ) x
            WHERE rn = 1
        ),

        -- Aggregate at Fund level
        FundLevelDocs AS (
            SELECT 
                FundId,
                Universe,
                MAX(CASE WHEN DocType = 'Complete' THEN CompletedTime END) AS MaxCompletedTime,
                MAX(CASE WHEN DocType = 'Complete' THEN DocumentEffectiveDate END) AS DocumentEffectiveDateComplete,
                MAX(CASE WHEN DocType = 'Complete' THEN DocumentId END) AS MaxDocIdComplete,
                MAX(CASE WHEN DocType = 'NewOrPending' THEN DocumentEffectiveDate END) AS DocumentEffectiveDateNewOrPending,
                MAX(CASE WHEN DocType = 'NewOrPending' THEN DocumentId END) AS MaxDocIdNewOrPending,
                MAX(CASE WHEN DocType = 'Complete' THEN AttributeId END) AS AttributeIdMaxComplete,
                MAX(CASE WHEN DocType = 'NewOrPending' THEN AttributeId END) AS AttributeIdMaxNewOrPending
            FROM LatestDocs
            GROUP BY FundId, Universe
        ),

        -- Calculate date difference between most recent complete and pending document dates
        FinalList AS (
            SELECT
                f.Universe,
                f.FundId,
                f.MaxCompletedTime,
                f.DocumentEffectiveDateComplete,
                f.MaxDocIdComplete,
                f.AttributeIdMaxComplete,
                f.DocumentEffectiveDateNewOrPending,
                f.MaxDocIdNewOrPending,
                f.AttributeIdMaxNewOrPending,
                DATEDIFF(day, f.DocumentEffectiveDateComplete, f.DocumentEffectiveDateNewOrPending) AS DiffDate
            FROM FundLevelDocs f
        )

        -- Final output with metadata
        SELECT 
            fl.MaxDocIdNewOrPending AS DocumentId,
            ss.SecId,
            ss.SecurityName,
            ii.Identifier AS ISIN,
            ss.FundId,
            a.FundName,
            b.CompanyName,
            ss.CountryId,
            CASE
                WHEN fl.AttributeIdMaxNewOrPending = 449 THEN 'Danish'
                WHEN fl.AttributeIdMaxNewOrPending = 472 THEN 'Swedish'
                WHEN fl.AttributeIdMaxNewOrPending = 467 THEN 'Norwegian'
                WHEN fl.AttributeIdMaxNewOrPending = 453 THEN 'Finnish'
                WHEN fl.AttributeIdMaxNewOrPending = 451 THEN 'English'
            END AS DocLanguage
        FROM FinalList fl
        LEFT JOIN [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].SecurityData.dbo.FundSearch a WITH (NOLOCK)
            ON a.FundId = fl.FundId
        LEFT JOIN [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].SecurityData.dbo.CompanySearch b WITH (NOLOCK)
            ON a.RegistrantId = b.CompanyId
        LEFT JOIN DocumentData.dbo.DocumentInfo c WITH (NOLOCK)
            ON fl.MaxDocIdNewOrPending = c.DocumentId
        LEFT JOIN [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].SecurityData.dbo.SecuritySearch ss 
            ON fl.FundId = ss.FundId
        LEFT JOIN [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].CurrentData.dbo.InvestmentIdentifier ii 
            on ii.InvestmentId = ss.SecId and ii.IdentifierType = '2'
        LEFT JOIN [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].CurrentData.dbo.FundBasic fb 
            on fb.FundId = ss.FundId
        WHERE ss.Status = '1'
        ORDER BY ss.FundId"""

    conn = connection or _default_connection()
    close_conn = connection is None
    cursor = conn.cursor()
    try:
        cursor.execute(query)
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
    finally:
        cursor.close()
        if close_conn:
            conn.close()
    return _rows_to_df(rows, columns)


def accuracy_data_check_sql(
    sec_id_values: Sequence[str],
    *,
    connection: pyodbc.Connection | None = None,
    verbose: bool = False,
) -> pd.DataFrame:
    if not sec_id_values:
        return pd.DataFrame()

    sec_id_list = ",".join([f"'{val}'" for val in sec_id_values])

    statements = [
        """
        drop table if exists #Fund_Basic ;
        drop table if exists #Company_Info ;
        drop table if exists #Fees;
        drop table if exists #StratBenchMark;
        """,
        f"""
        select ss.SecId, ss.SecurityName as fund_standard_name, fb.LegalName as fund_legal_name, ss.FundId, ss.Universe, ii.Identifier as isin, fb.FiscalYearEndMonth,
        fa.AIFMD as aifmd, fa.UCITS as ucits, fa.IndexFund as index_fund, fa.EnhancedIndexFund as enhanced_index_fund,
        fa.FundOfFunds as fund_of_funds, fa.MasterFeeder as feeder_fund, fa.MasterFundId as master_fund_id,
        fb.EffectiveDate, fb.LastUpdate, fcot.CutOffTime as cut_off_time
        into #Fund_Basic
        from [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].SecurityData.dbo.SecuritySearch ss
        left join [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].CurrentData.dbo.FundBasic fb on ss.FundId = fb.FundId
        left join [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].CurrentData.dbo.InvestmentIdentifier ii on ss.SecId = ii.InvestmentId
        left join [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].CurrentData.dbo.FundAttributes fa on ss.FundId = fa.FundId
        left join [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].CurrentData.dbo.FundCutOffTime fcot on fcot.FundId = ss.FundId
        where ii.IdentifierType = 2 and ss.SecId in  ({sec_id_list})
        """,
        """
        select fb.*, pmi.Initial as min_investment_amount, pmi.Subsequent as min_investment_amount_additional, 
        pcs1.Value as front_load_max, pcs2.Value as deferred_load, pcs3.Value as redemption_fee, 
        pf.ActualFrontLoad as front_load_actual, pf.ActualDeferLoad as deferred_load_actual,
        pf.PerformanceFeeCharged as performance_fee_charged, pf.PerformanceFee as performance_fee_percentage, 
        pf.PerformanceFeeHurdleRate as hurdle_rate, pf.PerformanceFeeHurdleRateFrequency as hurdle_rate_frequency,
        pf.PerformanceFeeHighWatermark as high_watermark, 	
        pfs1.Value as management_fee_max, 
        pf.ActualManagementFee as management_fee_actual, 
        pfs2.Value as custodian_fee_actual,
        pf.MaximumCustodianFee as custodian_fee_max,
        pc.InstitutionalOnly as institutional_investor, pc.QualifiedInvestor as qualified_investor, 
        pc.SubscriptionSettlementDay as settlement_day
        into #Fees
        from #Fund_Basic as fb
        left join [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].CurrentData.dbo.PurchaseMinimumInvestment pmi on pmi.SecId = fb.SecId
        left join [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].CurrentData.dbo.PurchaseConstraint pc on pc.SecId = pmi.SecId
        left join [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].CurrentData.dbo.PurchaseMiscInfo pmin on pmi.SecId = pmin.SecId 
        left join [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].CurrentData.dbo.ProspectusFeeSchedule as pfs1 on pfs1.FeeType = 2 and pmi.SecId = pfs1.SecId		
        left join [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].CurrentData.dbo.ProspectusFeeSchedule as pfs2 on pmi.SecId = pfs2.SecId and pfs2.FeeType = 26		
        left join [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].CurrentData.dbo.PurchaseConstraintFeeSchedule pcs1 on pcs1.FeeType = 1 and  pmi.SecId = pcs1.SecId	
        left join [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].CurrentData.dbo.PurchaseConstraintFeeSchedule pcs2 on pcs1.FeeType = 9 and  pmi.SecId = pcs2.SecId	
        left join [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].CurrentData.dbo.PurchaseConstraintFeeSchedule pcs3 on pcs1.FeeType = 8 and  pmi.SecId = pcs2.SecId	
        left join [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].CurrentData.dbo.ProspectusFees pf on pmi.SecId = pf.SecId;
        """,
        """
        select #Fees.*, 
        obs.BenchmarkName as benchmark_primary 
        into #StratBenchMark
        from #Fees
        left join [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].CurrentData.dbo.FundNarratives fn on fn.FundId = #Fees.FundId
        left join [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].CurrentData.dbo.FundBenchmarkIndexMapping fbim on fn.FundId = fbim.FundId
        left join [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].SecurityData.dbo.OtherBenchmarkSearch obs on fbim.RawBenchmarkId = obs.BenchmarkId; 
        """,
        """
        select fcl.FundId, fcl.CompanyType, fcl.CompanyId, cb.Name
        into #Company_Info
        from [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].CurrentData.dbo.FundCompanyLink fcl 
        left join [DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM].CurrentData.dbo.CompanyBasic cb on cb.CompanyId = fcl.CompanyId
        where fcl.CompanyType in (17, 2, 1, 6, 4, 8, 15);
        """,
        """
        select 
        #StratBenchMark.*, 
        cs17.Name as investment_provider, cs2.Name as advisor, cs1.Name as administrator, cs6.Name as custodian, cs8.Name as auditor, cs4.Name as distributor, cs15.Name as umbrella
        from #StratBenchMark
        left join #Company_Info cs17 on cs17.FundId = #StratBenchMark.FundId and cs17.CompanyType = 17
        left join #Company_Info cs2 on cs2.FundId = #StratBenchMark.FundId and cs2.CompanyType = 2
        left join #Company_Info cs1 on cs1.FundId = #StratBenchMark.FundId and cs1.CompanyType = 1
        left join #Company_Info cs6 on cs6.FundId = #StratBenchMark.FundId and cs6.CompanyType = 6
        left join #Company_Info cs4 on cs4.FundId = #StratBenchMark.FundId and cs4.CompanyType = 4
        left join #Company_Info cs8 on cs8.FundId = #StratBenchMark.FundId and cs8.CompanyType = 8
        left join #Company_Info cs15 on cs15.FundId = #StratBenchMark.FundId and cs15.CompanyType = 15;
        """,
    ]

    conn = connection or _default_connection()
    close_conn = connection is None
    cursor = conn.cursor()
    try:
        for idx, statement in enumerate(statements, start=1):
            if verbose:
                print(f"Executing SQL block {idx}/6")
            cursor.execute(statement)

        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
    finally:
        cursor.close()
        if close_conn:
            conn.close()

    return _rows_to_df(rows, columns)
