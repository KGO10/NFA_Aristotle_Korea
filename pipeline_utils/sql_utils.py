from __future__ import annotations
from typing import Sequence

import pandas as pd
import pyodbc

__all__ = [
    "accuracy_data_check_sql",
    "doc_and_invest_identifier_query",
    "doc_metadata_by_document_ids",
    "korean_data_review_by_sec_ids",
    "korean_db_data_by_document_ids",
]

# Linked-server prefix for the report database (CurrentData, SecurityData).
# Tables in DocumentData are local to DCRODBPRDDB6001 and need no prefix.
_REM = "[DCPRDREPORTDB.DCC8FC7.EAS.MORNINGSTAR.COM]"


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
    query = f"""
        -- Korean pending/new prospectus docs only (faster and aligned to Korea pipeline)
        WITH KoreanDocs AS (
            SELECT
                dim.DocumentId,
                dim.InvestmentId AS SecId,
                doc.DocumentEffectiveDate,
                ds.CompletedTime,
                ROW_NUMBER() OVER (
                    PARTITION BY dim.InvestmentId
                    ORDER BY doc.DocumentEffectiveDate DESC, dim.DocumentId DESC
                ) AS rn
            FROM DocumentData.dbo.DocumentInvestmentMapping dim WITH (NOLOCK)
            JOIN DocumentData.dbo.DocumentInfo doc WITH (NOLOCK)
              ON dim.DocumentId = doc.DocumentId
            JOIN DocumentData.dbo.DocumentStatus ds WITH (NOLOCK)
              ON dim.DocumentId = ds.DocumentId
            LEFT JOIN DocumentData.dbo.DocumentAttribute da WITH (NOLOCK)
              ON da.DocumentId = dim.DocumentId AND da.AttributeId = 466
            WHERE doc.DocumentType IN (1, 9)
              AND doc.DWStatus <> 3
              AND doc.CountryId = 'KOR'
              AND ds.DocLibStatus IN (0, 2)
              AND doc.DocumentEffectiveDate >= '{since}'
        )
        SELECT
            kd.DocumentId,
            ss.SecId,
            ss.SecurityName,
            ii.Identifier AS ISIN,
            ss.FundId,
            fs.FundName,
            cs.CompanyName,
            ss.CountryId,
            'Korean' AS DocLanguage
                FROM KoreanDocs kd
                JOIN SecurityData.dbo.SecuritySearch ss WITH (NOLOCK)
          ON kd.SecId = ss.SecId
                LEFT JOIN CurrentData.dbo.InvestmentIdentifier ii WITH (NOLOCK)
          ON ii.InvestmentId = ss.SecId AND ii.IdentifierType = 2
                LEFT JOIN SecurityData.dbo.FundSearch fs WITH (NOLOCK)
          ON fs.FundId = ss.FundId
                LEFT JOIN SecurityData.dbo.CompanySearch cs WITH (NOLOCK)
          ON fs.RegistrantId = cs.CompanyId
        WHERE kd.rn = 1
          AND ss.Status = '1'
          AND ss.CountryId = 'KOR'
        ORDER BY kd.DocumentId DESC
    """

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


def korean_data_review_by_sec_ids(
    sec_ids: Sequence[str] | str,
    *,
    connection: pyodbc.Connection | None = None,
) -> pd.DataFrame:
    """SecId-driven Korea data review query, modeled after JP data-review workflow.

    Returns one row per SecId with key metadata, fees, company roles, and benchmarks.
    This is intended for query-level validation before GPT-vs-DB comparison.
    """
    if isinstance(sec_ids, str):
        raw = [s.strip() for s in sec_ids.split(",")]
    else:
        raw = [str(s).strip() for s in sec_ids]

    normalized = [s for s in raw if s]
    if not normalized:
        raise ValueError("SecId list cannot be empty")

    sec_ids_string = ", ".join(f"'{s}'" for s in normalized)

    query = f"""
        SELECT
            ss.FundId,
            ss.SecId,
            ss.SecurityName,
            CASE WHEN ss.Status = '1' THEN 'Active' END                     AS [Status],
            ss.Universe                                                       AS [Universe],
            ss.CountryId,
            fcb.InceptionDate                                                 AS [Inception_Date],
            fb.LegalName                                                      AS [Fund_Legal_Name],
            mi.Name                                                           AS [Fund_Standard_Name_KOR],
            mi.LegalName                                                      AS [Fund_Legal_Name_KOR],
            ii_isin.Identifier                                                AS [ISIN],
            ii_kr.Identifier                                                  AS [KR_Code],
            kf.InvestmentRiskLevel                                            AS [Investment_Risk_Level],
            kf.ClassificationCode_KOR                                         AS [Classification_Code_KOR],
            CASE WHEN fa.FundOfFunds = 1 THEN 'Yes' ELSE 'No' END            AS [FoF],
            CASE WHEN fa.IndexFund = 1 THEN 'Yes' ELSE 'No' END              AS [Index_Fund],
            CASE WHEN fa.MasterFeeder = 1 THEN 'Yes' ELSE 'No' END           AS [Feeder_Fund],
            CASE WHEN fa.EnhancedIndexFund = 1 THEN 'Yes' ELSE 'No' END      AS [Enhanced_Index_Fund],
            pf.ActualManagementFee                                            AS [Management_Fee_Actual],
            pf.ActualFrontLoad                                                AS [Front_Load_Actual],
            pf.ActualDeferLoad                                                AS [Deferred_Load_Actual],
            pf.PerformanceFee                                                 AS [Performance_Fee],
            CASE WHEN pf.PerformanceFeeHighWatermark = 1 THEN 'Yes' ELSE 'No' END AS [Highwater_Mark],
            pfs_mgmt.Value                                                    AS [Management_Fee_Max],
            pfs_cust.Value                                                    AS [Custodian_Fee_Actual],
            pcfs_front.Value                                                  AS [Front_Load_Max],
            pcfs_redm.Value                                                   AS [Redemption_Fee],
            pcfs_defer.Value                                                  AS [Deferred_Load_Max],
            pmi.Initial                                                       AS [Min_Init_Purchase],
            pmi.Subsequent                                                    AS [Subsqnt_Purchase],
            adv.Name                                                          AS [Advisor],
            subadv.Name                                                       AS [SubAdvisor],
            cust.Name                                                         AS [Custodian],
            dist.Name                                                         AS [Distributor],
            invprov.Name                                                      AS [Investment_Provider],
            bm.benchmark_primary                                              AS [Benchmark_Primary],
            bm.benchmark_secondary                                            AS [Benchmark_Secondary]
        FROM {_REM}.SecurityData.dbo.SecuritySearch ss WITH (NOLOCK)
        LEFT JOIN {_REM}.CurrentData.dbo.FundClassBasic fcb WITH (NOLOCK)
               ON ss.SecId = fcb.SecId
        LEFT JOIN {_REM}.CurrentData.dbo.FundBasic fb WITH (NOLOCK)
               ON ss.FundId = fb.FundId
        LEFT JOIN {_REM}.CurrentData.dbo.FundAttributes fa WITH (NOLOCK)
               ON ss.FundId = fa.FundId
        LEFT JOIN {_REM}.CurrentData.dbo.KoreanFeature kf WITH (NOLOCK)
               ON ss.FundId = kf.InvestmentId AND kf.InvestmentType = 1
        LEFT JOIN {_REM}.CurrentData.dbo.ProspectusFees pf WITH (NOLOCK)
               ON ss.SecId = pf.SecId
        LEFT JOIN {_REM}.CurrentData.dbo.PurchaseMinimumInvestment pmi WITH (NOLOCK)
               ON ss.SecId = pmi.SecId
        LEFT JOIN {_REM}.CurrentData.dbo.InvestmentIdentifier ii_isin WITH (NOLOCK)
               ON ss.SecId = ii_isin.InvestmentId AND ii_isin.IdentifierType = 2
        LEFT JOIN {_REM}.CurrentData.dbo.InvestmentIdentifier ii_kr WITH (NOLOCK)
               ON ss.SecId = ii_kr.InvestmentId AND ii_kr.IdentifierType = 25
        LEFT JOIN {_REM}.CurrentData.dbo.MultilingualInvestment mi WITH (NOLOCK)
               ON ss.FundId = mi.InvestmentId AND mi.RegionId = 'KOR' AND mi.InvestmentType = 1
        LEFT JOIN (
            SELECT SecId, MAX(Value) AS Value
            FROM {_REM}.CurrentData.dbo.ProspectusFeeSchedule WITH (NOLOCK)
            WHERE FeeType = 2
            GROUP BY SecId
        ) pfs_mgmt ON ss.SecId = pfs_mgmt.SecId
        LEFT JOIN (
            SELECT SecId, MAX(Value) AS Value
            FROM {_REM}.CurrentData.dbo.ProspectusFeeSchedule WITH (NOLOCK)
            WHERE FeeType = 26
            GROUP BY SecId
        ) pfs_cust ON ss.SecId = pfs_cust.SecId
        LEFT JOIN (
            SELECT SecId, MAX(Value) AS Value
            FROM {_REM}.CurrentData.dbo.PurchaseConstraintFeeSchedule WITH (NOLOCK)
            WHERE FeeType = 1
            GROUP BY SecId
        ) pcfs_front ON ss.SecId = pcfs_front.SecId
        LEFT JOIN (
            SELECT SecId, MAX(Value) AS Value
            FROM {_REM}.CurrentData.dbo.PurchaseConstraintFeeSchedule WITH (NOLOCK)
            WHERE FeeType = 8
            GROUP BY SecId
        ) pcfs_redm ON ss.SecId = pcfs_redm.SecId
        LEFT JOIN (
            SELECT SecId, MAX(Value) AS Value
            FROM {_REM}.CurrentData.dbo.PurchaseConstraintFeeSchedule WITH (NOLOCK)
            WHERE FeeType = 9
            GROUP BY SecId
        ) pcfs_defer ON ss.SecId = pcfs_defer.SecId
        LEFT JOIN (
            SELECT
                fbim.FundId,
                MAX(CASE WHEN fbim.BenchmarkType = 1 THEN obs.BenchmarkName END) AS benchmark_primary,
                MAX(CASE WHEN fbim.BenchmarkType = 2 THEN obs.BenchmarkName END) AS benchmark_secondary
            FROM {_REM}.CurrentData.dbo.FundBenchmarkIndexMapping fbim WITH (NOLOCK)
            LEFT JOIN {_REM}.SecurityData.dbo.OtherBenchmarkSearch obs WITH (NOLOCK)
                   ON fbim.RawBenchmarkId = obs.BenchmarkId
            GROUP BY fbim.FundId
        ) bm ON ss.FundId = bm.FundId
        LEFT JOIN {_REM}.CurrentData.dbo.FundCompanyLink fcl_adv WITH (NOLOCK)
               ON ss.FundId = fcl_adv.FundId AND fcl_adv.CompanyType = 2 AND (fcl_adv.EndDate IS NULL OR fcl_adv.EndDate > GETDATE())
        LEFT JOIN {_REM}.CurrentData.dbo.CompanyBasic adv WITH (NOLOCK)
               ON fcl_adv.CompanyId = adv.CompanyId
        LEFT JOIN {_REM}.CurrentData.dbo.FundCompanyLink fcl_subadv WITH (NOLOCK)
               ON ss.FundId = fcl_subadv.FundId AND fcl_subadv.CompanyType = 3 AND (fcl_subadv.EndDate IS NULL OR fcl_subadv.EndDate > GETDATE())
        LEFT JOIN {_REM}.CurrentData.dbo.CompanyBasic subadv WITH (NOLOCK)
               ON fcl_subadv.CompanyId = subadv.CompanyId
        LEFT JOIN {_REM}.CurrentData.dbo.FundCompanyLink fcl_cust WITH (NOLOCK)
               ON ss.FundId = fcl_cust.FundId AND fcl_cust.CompanyType = 6 AND (fcl_cust.EndDate IS NULL OR fcl_cust.EndDate > GETDATE())
        LEFT JOIN {_REM}.CurrentData.dbo.CompanyBasic cust WITH (NOLOCK)
               ON fcl_cust.CompanyId = cust.CompanyId
        LEFT JOIN {_REM}.CurrentData.dbo.FundCompanyLink fcl_dist WITH (NOLOCK)
               ON ss.FundId = fcl_dist.FundId AND fcl_dist.CompanyType = 4 AND (fcl_dist.EndDate IS NULL OR fcl_dist.EndDate > GETDATE())
        LEFT JOIN {_REM}.CurrentData.dbo.CompanyBasic dist WITH (NOLOCK)
               ON fcl_dist.CompanyId = dist.CompanyId
        LEFT JOIN {_REM}.CurrentData.dbo.FundCompanyLink fcl_invprov WITH (NOLOCK)
               ON ss.FundId = fcl_invprov.FundId AND fcl_invprov.CompanyType = 17 AND (fcl_invprov.EndDate IS NULL OR fcl_invprov.EndDate > GETDATE())
        LEFT JOIN {_REM}.CurrentData.dbo.CompanyBasic invprov WITH (NOLOCK)
               ON fcl_invprov.CompanyId = invprov.CompanyId
        WHERE ss.CountryId = 'KOR'
          AND ss.Status = '1'
          AND ss.SecId IN ({sec_ids_string})
    """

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


def doc_metadata_by_document_ids(
    document_ids: Sequence[int | str],
    *,
    connection: pyodbc.Connection | None = None,
) -> pd.DataFrame:
    """Fetch fund/shareclass metadata for a given list of DocumentIds."""
    normalized_ids = [str(int(doc_id)) for doc_id in document_ids if str(doc_id).strip()]
    if not normalized_ids:
        return pd.DataFrame(
            columns=["DocumentId", "SecId", "SecurityName", "ISIN", "FundId", "FundName", "DocLanguage"]
        )

    ids_csv = ", ".join(normalized_ids)
    query = f"""
        select distinct
            dim.DocumentId,
            ss.SecId,
            ss.SecurityName,
            ii.Identifier as ISIN,
            ss.FundId,
            fs.FundName,
            case
                when da.AttributeId = 466 then 'Korean'
                when da.AttributeId = 451 then 'English'
                when da.AttributeId = 472 then 'Swedish'
                when da.AttributeId = 449 then 'Danish'
                when da.AttributeId = 467 then 'Norwegian'
                when da.AttributeId = 453 then 'Finnish'
                else 'Unknown'
            end as DocLanguage
        from SecurityData.dbo.SecuritySearch ss
        left join DocumentData.dbo.DocumentInvestmentMapping dim
            on ss.SecId = dim.InvestmentId
        left join DocumentData.dbo.DocumentInfo doc
            on dim.DocumentId = doc.DocumentId
        left join DocumentData.dbo.DocumentAttribute da
            on da.DocumentId = dim.DocumentId and da.AttributeId in (466, 451, 472, 449, 467, 453)
        left join CurrentData.dbo.InvestmentIdentifier ii
            on ss.SecId = ii.InvestmentId and ii.IdentifierType = 2
        left join SecurityData.dbo.FundSearch fs
            on ss.FundId = fs.FundId
        where dim.DocumentId in ({ids_csv})
          and doc.DocumentType in (1, 5, 9)
    """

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


def korean_db_data_by_document_ids(
    document_ids: Sequence[int | str],
    *,
    fund_ids: Sequence[str] | None = None,
    connection: pyodbc.Connection | None = None,
    verbose: bool = False,
) -> pd.DataFrame:
    """Fetch comprehensive Korean fund DB data for accuracy comparison.

    Primary join: DocumentId → DocumentData.dbo.DocumentInvestmentMapping → SecId →
    {_REM}.CurrentData.dbo.FundClassBasic → FundId.

    Fallback: if fund_ids is provided, rows whose FundId is not already covered by the
    document_ids join are UNION-ed in (DocumentId = NULL for those rows).

    Returns a DataFrame keyed by (DocumentId, SecId, FundId) covering all datapoints
    from mapping.xlsx plus Korean-specific attributes and fees.
    """
    normalized_doc_ids = [str(int(d)) for d in document_ids if str(d).strip().lstrip("-").isdigit()]

    # Large IN(...) lists can destabilize SQL sessions in this environment.
    # Split DocumentIds into smaller batches and combine the results.
    chunk_size = 50
    if len(normalized_doc_ids) > chunk_size:
        if verbose:
            n_batches = (len(normalized_doc_ids) + chunk_size - 1) // chunk_size
            print(f"Large DocumentId list detected ({len(normalized_doc_ids)}). Running {n_batches} batched queries.")

        batched_frames: list[pd.DataFrame] = []
        for start in range(0, len(normalized_doc_ids), chunk_size):
            batch_ids = normalized_doc_ids[start:start + chunk_size]
            # Fund fallback only needs to run once (first batch).
            batch_fund_ids = fund_ids if start == 0 else None
            if verbose:
                batch_no = start // chunk_size + 1
                print(f"Running batch {batch_no}: {len(batch_ids)} DocumentIds")
            batch_df = korean_db_data_by_document_ids(
                batch_ids,
                fund_ids=batch_fund_ids,
                connection=connection,
                verbose=verbose,
            )
            if not batch_df.empty:
                batched_frames.append(batch_df)

        if not batched_frames:
            return pd.DataFrame()

        merged = pd.concat(batched_frames, ignore_index=True)
        dedupe_cols = [col for col in ["DocumentId", "sec_id", "fund_id", "isin"] if col in merged.columns]
        if dedupe_cols:
            merged = merged.drop_duplicates(subset=dedupe_cols).reset_index(drop=True)
        else:
            merged = merged.drop_duplicates().reset_index(drop=True)
        return merged

    doc_ids_csv = ", ".join(normalized_doc_ids) if normalized_doc_ids else "NULL"
    fund_ids_csv = ", ".join(f"'{f}'" for f in (fund_ids or [])) if fund_ids else "NULL"

    has_doc_ids = bool(normalized_doc_ids)
    has_fund_ids = bool(fund_ids)

    if not has_doc_ids and not has_fund_ids:
        return pd.DataFrame()

    # Build the FROM clause fragment used by both branches of the main temp-table SELECT.
    # Both branches share the same column list; DocumentId is NULL in the fund_ids branch.
    _fund_cols = f"""
        fcb.SecId,
        fcb.FundId,
        fcb.CurrencyId                                         AS base_currency,
        FORMAT(fcb.InceptionDate, 'yyyy-MM-dd')                AS inception_date,
        FORMAT(fcb.TerminationDate, 'yyyy-MM-dd')              AS termination_date,
        fcb.Name                                               AS fund_standard_name,
        fb.LegalName                                           AS fund_legal_name,
        fb.FiscalYearEndMonth                                  AS fiscal_year_end_month,
        fa.MasterFundId                                        AS master_fund_id,
        fa.IndexFund                                           AS index_fund,
        fa.EnhancedIndexFund                                   AS enhanced_index_fund,
        fa.FundOfFunds                                         AS fund_of_funds,
        fa.MasterFeeder                                        AS feeder_fund,
        fa.MasterFund                                          AS master_fund_boolean,
        fa.UCITS                                               AS ucits,
        fa.AIFMD                                               AS aifmd,
        fa.LeveragedFund                                       AS leveraged_fund,
        fa.SociallyResponsibleFund                             AS socially_responsible_fund,
        fa.CoveredCall                                         AS covered_call,
        fa.InverseFund                                         AS inverse_fund,
        fa.DividendYieldFund                                   AS dividend_yield_fund,
        fa.TaxManaged                                          AS tax_managed,
        fa.NonDiversifiedFund                                  AS non_diversified_fund,
        fa.LifeCycleFund                                       AS life_cycle_fund,
        kf.InvestmentRiskLevel                                 AS investment_risk_level,
        kf.FCCode                                              AS fc_code,
        kf.ClassificationCode_KOR                              AS classification_code_kor,
        kf.PersonalPension                                     AS personal_pension,
        kf.CDSC                                                AS cdsc,
        kf.MonthlyPayment                                      AS monthly_payment,
        kf.GroupStockFund                                      AS group_stock_fund,
        kf.KOSPI200Index                                       AS kospi200_index,
        fca.ForRetirementPlan                                  AS for_retirement_plan,
        fca.RestrictInvestor                                   AS restrict_investor,
        fca.InvestmentProfile                                  AS investment_profile,
        pc.InstitutionalOnly                                   AS institutional_investor,
        pc.QualifiedInvestor                                   AS qualified_investor,
        pc.ClosedToAll                                         AS closed_to_all,
        pc.Closed                                              AS closed,
        pc.SubscriptionSettlementDay                           AS settlement_day,
        pmi.Initial                                            AS min_investment_amount,
        pmi.Subsequent                                         AS min_investment_amount_additional,
        mli.Name                                               AS fund_standard_name_kor,
        mli.LegalName                                          AS fund_legal_name_kor,
        ii_isin.Identifier                                     AS isin,
        ii_kr.Identifier                                       AS kr_code,
        CASE inf.IncomeDistribution
            WHEN 1 THEN 'INC'
            WHEN 2 THEN 'ACC'
            ELSE NULL
        END                                                    AS distribution_status,
        fcot.CutOffTime                                        AS cut_off_time
    """

    # Build the doc-id branch
    doc_branch = f"""
        SELECT DISTINCT
            CAST(dim.DocumentId AS VARCHAR(20)) AS DocumentId,
            {_fund_cols}
        FROM  DocumentData.dbo.DocumentInvestmentMapping dim WITH (NOLOCK)
          JOIN  DocumentData.dbo.DocumentInfo doc WITH (NOLOCK)
              ON dim.DocumentId = doc.DocumentId
        JOIN  {_REM}.CurrentData.dbo.FundClassBasic fcb WITH (NOLOCK)
              ON dim.InvestmentId = fcb.SecId
          LEFT JOIN {_REM}.SecurityData.dbo.SecuritySearch ss WITH (NOLOCK)
              ON fcb.SecId = ss.SecId
        JOIN  {_REM}.CurrentData.dbo.FundBasic fb WITH (NOLOCK)
              ON fcb.FundId = fb.FundId
        LEFT JOIN {_REM}.CurrentData.dbo.FundAttributes fa WITH (NOLOCK)
              ON fcb.FundId = fa.FundId
        LEFT JOIN {_REM}.CurrentData.dbo.KoreanFeature kf WITH (NOLOCK)
              ON fcb.FundId = kf.InvestmentId AND kf.InvestmentType = 1
        LEFT JOIN {_REM}.CurrentData.dbo.FundClassAttributes fca WITH (NOLOCK)
              ON fcb.SecId = fca.SecId
        LEFT JOIN {_REM}.CurrentData.dbo.PurchaseConstraint pc WITH (NOLOCK)
              ON fcb.SecId = pc.SecId
        LEFT JOIN {_REM}.CurrentData.dbo.PurchaseMinimumInvestment pmi WITH (NOLOCK)
              ON fcb.SecId = pmi.SecId
        LEFT JOIN (
              SELECT InvestmentId, MAX(Name) AS Name, MAX(LegalName) AS LegalName
              FROM   {_REM}.CurrentData.dbo.MultilingualInvestment WITH (NOLOCK)
              WHERE  RegionId = 'KOR' AND InvestmentType = 1
              GROUP BY InvestmentId
        ) mli ON fcb.FundId = mli.InvestmentId
        LEFT JOIN {_REM}.CurrentData.dbo.InvestmentIdentifier ii_isin WITH (NOLOCK)
              ON fcb.SecId = ii_isin.InvestmentId AND ii_isin.IdentifierType = 2
        LEFT JOIN {_REM}.CurrentData.dbo.InvestmentIdentifier ii_kr WITH (NOLOCK)
              ON fcb.SecId = ii_kr.InvestmentId AND ii_kr.IdentifierType = 25
        LEFT JOIN {_REM}.CurrentData.dbo.InternationalFeature inf WITH (NOLOCK)
              ON fcb.SecId = inf.InvestmentId
        LEFT JOIN (
              SELECT FundId, MAX(CutOffTime) AS CutOffTime
              FROM   {_REM}.CurrentData.dbo.FundCutOffTime WITH (NOLOCK)
              WHERE  CountryId IN ('KOR', 'CU$$$$$KOR')
              GROUP BY FundId
        ) fcot ON fcb.FundId = fcot.FundId
        WHERE dim.DocumentId IN ({doc_ids_csv})
            AND doc.CountryId = 'KOR'
            AND ss.CountryId = 'KOR'
    """ if has_doc_ids else ""

    # Build fund-id fallback branch (excludes FundIds already returned by doc_branch)
    fund_branch = f"""
        SELECT DISTINCT
            CAST(NULL AS VARCHAR(20)) AS DocumentId,
            {_fund_cols}
        FROM  {_REM}.CurrentData.dbo.FundClassBasic fcb WITH (NOLOCK)
        LEFT JOIN {_REM}.SecurityData.dbo.SecuritySearch ss WITH (NOLOCK)
              ON fcb.SecId = ss.SecId
        JOIN  {_REM}.CurrentData.dbo.FundBasic fb WITH (NOLOCK)
              ON fcb.FundId = fb.FundId
        LEFT JOIN {_REM}.CurrentData.dbo.FundAttributes fa WITH (NOLOCK)
              ON fcb.FundId = fa.FundId
        LEFT JOIN {_REM}.CurrentData.dbo.KoreanFeature kf WITH (NOLOCK)
              ON fcb.FundId = kf.InvestmentId AND kf.InvestmentType = 1
        LEFT JOIN {_REM}.CurrentData.dbo.FundClassAttributes fca WITH (NOLOCK)
              ON fcb.SecId = fca.SecId
        LEFT JOIN {_REM}.CurrentData.dbo.PurchaseConstraint pc WITH (NOLOCK)
              ON fcb.SecId = pc.SecId
        LEFT JOIN {_REM}.CurrentData.dbo.PurchaseMinimumInvestment pmi WITH (NOLOCK)
              ON fcb.SecId = pmi.SecId
        LEFT JOIN (
              SELECT InvestmentId, MAX(Name) AS Name, MAX(LegalName) AS LegalName
              FROM   {_REM}.CurrentData.dbo.MultilingualInvestment WITH (NOLOCK)
              WHERE  RegionId = 'KOR' AND InvestmentType = 1
              GROUP BY InvestmentId
        ) mli ON fcb.FundId = mli.InvestmentId
        LEFT JOIN {_REM}.CurrentData.dbo.InvestmentIdentifier ii_isin WITH (NOLOCK)
              ON fcb.SecId = ii_isin.InvestmentId AND ii_isin.IdentifierType = 2
        LEFT JOIN {_REM}.CurrentData.dbo.InvestmentIdentifier ii_kr WITH (NOLOCK)
              ON fcb.SecId = ii_kr.InvestmentId AND ii_kr.IdentifierType = 25
        LEFT JOIN {_REM}.CurrentData.dbo.InternationalFeature inf WITH (NOLOCK)
              ON fcb.SecId = inf.InvestmentId
        LEFT JOIN (
              SELECT FundId, MAX(CutOffTime) AS CutOffTime
              FROM   {_REM}.CurrentData.dbo.FundCutOffTime WITH (NOLOCK)
              WHERE  CountryId IN ('KOR', 'CU$$$$$KOR')
              GROUP BY FundId
        ) fcot ON fcb.FundId = fcot.FundId
        WHERE fcb.FundId IN ({fund_ids_csv})
            AND ss.CountryId = 'KOR'
        {"AND fcb.FundId NOT IN (SELECT DISTINCT fcb2.FundId FROM DocumentData.dbo.DocumentInvestmentMapping dim2 WITH (NOLOCK) JOIN " + _REM + ".CurrentData.dbo.FundClassBasic fcb2 WITH (NOLOCK) ON dim2.InvestmentId = fcb2.SecId WHERE dim2.DocumentId IN (" + doc_ids_csv + "))" if has_doc_ids else ""}
    """ if has_fund_ids else ""

    if has_doc_ids and has_fund_ids:
        funds_union = f"{doc_branch}\n        UNION ALL\n        {fund_branch}"
    elif has_doc_ids:
        funds_union = doc_branch
    else:
        funds_union = fund_branch

    statements = [
        # ── 0. Drop temp tables ──────────────────────────────────────────────
        """
        DROP TABLE IF EXISTS #KorFunds;
        DROP TABLE IF EXISTS #KorFees;
        DROP TABLE IF EXISTS #KorCo;
        DROP TABLE IF EXISTS #KorBench;
        DROP TABLE IF EXISTS #KorDealing;
        """,

        # ── 1. Fund / share-class basics ────────────────────────────────────
        f"""
        SELECT * INTO #KorFunds FROM (
            {funds_union}
        ) AS _combined;
        """,

        # ── 2. Fees (share-class level) ──────────────────────────────────────
        f"""
        SELECT
            kf.SecId,
            pf.ActualManagementFee                             AS management_fee_actual,
            pf.ActualAdministrationFee                         AS actual_administration_fee,
            COALESCE(pf.ActualFrontLoad, pcfs_front.Value)     AS front_load_actual,
            COALESCE(pf.ActualDeferLoad, pcfs_defer.Value)     AS deferred_load_actual,
            COALESCE(pf.DistributionFee, pf.Actual12B1)        AS distribution_fee,
            pf.PerformanceFeeCharged                           AS performance_fee_charged,
            pf.PerformanceFee                                  AS performance_fee_percentage,
            pf.PerformanceFeeHurdleRate                        AS hurdle_rate,
            pf.PerformanceFeeHurdleRateFrequency               AS hurdle_rate_frequency,
            pf.PerformanceFeeHighWatermark                     AS high_watermark,
            COALESCE(pf.MaximumCustodianFee, pfs_cust.Value)   AS custodian_fee_max,
            pf.ExpenseRatio                                    AS expense_ratio,
            pfs_mgmt.Value                                     AS management_fee_max,
            pfs_cust.Value                                     AS custodian_fee_actual,
            pcfs_front.Value                                   AS front_load_max,
            COALESCE(pcfs_defer.Value, pf.ActualDeferLoad)     AS deferred_load_max,
            pcfs_redm.Value                                    AS redemption_fee
        INTO #KorFees
        FROM  #KorFunds kf
        LEFT JOIN {_REM}.CurrentData.dbo.ProspectusFees pf WITH (NOLOCK)
              ON kf.SecId = pf.SecId
        LEFT JOIN (
              SELECT SecId, MAX(Value) AS Value
              FROM   {_REM}.CurrentData.dbo.ProspectusFeeSchedule WITH (NOLOCK)
              WHERE  FeeType = 2
              GROUP BY SecId
        ) pfs_mgmt ON kf.SecId = pfs_mgmt.SecId
        LEFT JOIN (
              SELECT SecId, MAX(Value) AS Value
              FROM   {_REM}.CurrentData.dbo.ProspectusFeeSchedule WITH (NOLOCK)
              WHERE  FeeType = 26
              GROUP BY SecId
        ) pfs_cust ON kf.SecId = pfs_cust.SecId
        LEFT JOIN (
              SELECT SecId, MAX(Value) AS Value
              FROM   {_REM}.CurrentData.dbo.PurchaseConstraintFeeSchedule WITH (NOLOCK)
              WHERE  FeeType = 1
              GROUP BY SecId
        ) pcfs_front ON kf.SecId = pcfs_front.SecId
        LEFT JOIN (
              SELECT SecId, MAX(Value) AS Value
              FROM   {_REM}.CurrentData.dbo.PurchaseConstraintFeeSchedule WITH (NOLOCK)
              WHERE  FeeType = 9
              GROUP BY SecId
        ) pcfs_defer ON kf.SecId = pcfs_defer.SecId
        LEFT JOIN (
              SELECT SecId, MAX(Value) AS Value
              FROM   {_REM}.CurrentData.dbo.PurchaseConstraintFeeSchedule WITH (NOLOCK)
              WHERE  FeeType = 8
              GROUP BY SecId
        ) pcfs_redm ON kf.SecId = pcfs_redm.SecId;
        """,

        # ── 3. Company info (one row per company type per fund) ───────────────
        f"""
        SELECT FundId, CompanyType, Name
        INTO #KorCo
        FROM (
            SELECT
                fcl.FundId,
                fcl.CompanyType,
                cb.Name,
                ROW_NUMBER() OVER (
                    PARTITION BY fcl.FundId, fcl.CompanyType
                    ORDER BY COALESCE(fcl.StartDate, '1900-01-01') DESC
                ) AS rn
            FROM  {_REM}.CurrentData.dbo.FundCompanyLink fcl WITH (NOLOCK)
            JOIN  #KorFunds kf ON kf.FundId = fcl.FundId
            LEFT JOIN {_REM}.CurrentData.dbo.CompanyBasic cb WITH (NOLOCK)
                  ON fcl.CompanyId = cb.CompanyId
            WHERE (fcl.EndDate IS NULL OR fcl.EndDate > GETDATE())
              AND fcl.CompanyType IN (1, 2, 3, 4, 5, 6, 7, 8, 15, 17)
        ) ranked
        WHERE rn = 1;
        """,

        # ── 4. Benchmarks (primary type=1, secondary type=2) ─────────────────
        f"""
        SELECT
            kf.FundId,
            COALESCE(
                MAX(CASE WHEN fbim.BenchmarkType = 1 THEN obs.BenchmarkName COLLATE DATABASE_DEFAULT END),
                MAX(CASE WHEN frbm.BenchmarkType = 1 THEN frbm.MultiLingName COLLATE DATABASE_DEFAULT END),
                MAX(frbm.MultiLingName COLLATE DATABASE_DEFAULT)
            ) AS benchmark_primary,
            COALESCE(
                MAX(CASE WHEN fbim.BenchmarkType = 2 THEN obs.BenchmarkName COLLATE DATABASE_DEFAULT END),
                MAX(CASE WHEN frbm.BenchmarkType = 2 THEN frbm.MultiLingName COLLATE DATABASE_DEFAULT END)
            ) AS benchmark_secondary
        INTO #KorBench
        FROM  #KorFunds kf
        LEFT JOIN {_REM}.CurrentData.dbo.FundBenchmarkIndexMapping fbim WITH (NOLOCK)
              ON kf.FundId = fbim.FundId
        LEFT JOIN {_REM}.SecurityData.dbo.OtherBenchmarkSearch obs WITH (NOLOCK)
              ON fbim.RawBenchmarkId = obs.BenchmarkId
        LEFT JOIN {_REM}.CurrentData.dbo.FundRawBenchmarkMapping frbm WITH (NOLOCK)
              ON kf.FundId = frbm.FundId
        GROUP BY kf.FundId;
        """,

        # ── 5. Dealing cycle (TimeSeries.HistoricalOperation.DealingCycle) ──
        f"""
        SELECT
            kf.SecId,
            MAX(CASE WHEN dc.[Type] IN (1, 3) THEN dc.DayLag END) AS dealing_cycle_subscription,
            MAX(CASE WHEN dc.[Type] IN (2, 3) THEN dc.DayLag END) AS dealing_cycle_redemption
        INTO #KorDealing
        FROM #KorFunds kf
        LEFT JOIN {_REM}.TimeSeries.HistoricalOperation.DealingCycle dc WITH (NOLOCK)
              ON kf.SecId = dc.SecId
        GROUP BY kf.SecId;
        """,

        # ── 6. Final SELECT ───────────────────────────────────────────────────
        f"""
        SELECT
            kf.DocumentId,
            kf.SecId                                           AS sec_id,
            kf.FundId                                         AS fund_id,
            kf.isin,
            kf.kr_code,
            kf.base_currency,
            kf.fund_standard_name,
            kf.fund_legal_name,
            kf.fund_standard_name_kor,
            kf.fund_legal_name_kor,
            kf.inception_date,
            kf.fiscal_year_end_month,
            kf.master_fund_id,
            kf.index_fund,
            kf.enhanced_index_fund,
            kf.fund_of_funds,
            kf.feeder_fund,
            kf.master_fund_boolean,
            kf.ucits,
            kf.aifmd,
            kf.leveraged_fund,
            kf.socially_responsible_fund,
            kf.covered_call,
            kf.inverse_fund,
            kf.dividend_yield_fund,
            kf.tax_managed,
            kf.non_diversified_fund,
            kf.life_cycle_fund,
            kf.investment_risk_level,
            kf.fc_code,
            kf.classification_code_kor,
            kf.personal_pension,
            kf.monthly_payment,
            kf.group_stock_fund,
            kf.kospi200_index,
            kf.for_retirement_plan,
            CASE
                WHEN COALESCE(kf.for_retirement_plan, 0) = 1 AND COALESCE(kf.personal_pension, 0) = 1 THEN 'ForRetirementPlan;PersonalPension'
                WHEN COALESCE(kf.for_retirement_plan, 0) = 1 THEN 'ForRetirementPlan'
                WHEN COALESCE(kf.personal_pension, 0) = 1 THEN 'PersonalPension'
                ELSE NULL
            END                                                AS share_class_attributes,
            kf.restrict_investor,
            kf.investment_profile,
            kf.investment_profile                              AS investment_strategy,
            kf.cdsc                                            AS purchase_features,
            kf.institutional_investor,
            kf.institutional_investor                          AS purchase_attributes,
            kf.qualified_investor,
            kf.closed_to_all,
            kf.closed,
            CASE
                WHEN COALESCE(kf.closed_to_all, 0) = 1 AND COALESCE(kf.closed, 0) = 1 THEN 'ClosedToAll;Closed'
                WHEN COALESCE(kf.closed_to_all, 0) = 1 THEN 'ClosedToAll'
                WHEN COALESCE(kf.closed, 0) = 1 THEN 'Closed'
                ELSE NULL
            END                                                AS fund_closing,
            kf.settlement_day,
            kf.min_investment_amount,
            kf.min_investment_amount_additional,
            kf.termination_date,
            kf.distribution_status,
            kf.cut_off_time,
            kdeal.dealing_cycle_subscription,
            kdeal.dealing_cycle_redemption,
            -- Fees
            kfees.management_fee_actual,
            kfees.actual_administration_fee,
            kfees.front_load_actual,
            kfees.deferred_load_actual,
            kfees.performance_fee_charged,
            kfees.performance_fee_percentage,
            kfees.performance_fee_percentage                   AS performance_fee,
            kfees.hurdle_rate,
            kfees.hurdle_rate_frequency,
            kfees.high_watermark,
            kfees.custodian_fee_max,
            kfees.expense_ratio,
            kfees.management_fee_max,
            kfees.custodian_fee_actual,
            kfees.front_load_max,
            kfees.deferred_load_max,
            kfees.distribution_fee,
            kfees.redemption_fee,
            -- Companies
            co17.Name                                         AS investment_provider,
            co17.Name                                         AS management_company,
            co2.Name                                          AS advisor,
            co3.Name                                          AS subadvisor,
            co1.Name                                          AS administrator,
            co6.Name                                          AS custodian,
            co4.Name                                          AS distributor,
            co8.Name                                          AS auditor,
            co15.Name                                         AS umbrella,
            co5.Name                                          AS transfer_agent,
            co7.Name                                          AS paying_agent,
            -- Benchmarks
            bm.benchmark_primary,
            bm.benchmark_secondary,
            -- Narrative raw blobs (CurrentData stores these as zipped binary payloads)
            narr.investment_strategy_raw,
            narr.investment_criteria_raw,
            -- Fund manager (first active, deduplicated via ROW_NUMBER in mgr subquery)
            LTRIM(RTRIM(
                COALESCE(mgr.GivenName + ' ', '')
                + COALESCE(mgr.MiddleName + ' ', '')
                + COALESCE(mgr.FamilyName, '')
            ))                                                AS manager_name
        FROM  #KorFunds kf
        LEFT JOIN #KorFees  kfees ON kf.SecId = kfees.SecId
        LEFT JOIN #KorCo    co17  ON kf.FundId = co17.FundId AND co17.CompanyType = 17
        LEFT JOIN #KorCo    co2   ON kf.FundId = co2.FundId  AND co2.CompanyType  = 2
        LEFT JOIN #KorCo    co3   ON kf.FundId = co3.FundId  AND co3.CompanyType  = 3
        LEFT JOIN #KorCo    co1   ON kf.FundId = co1.FundId  AND co1.CompanyType  = 1
        LEFT JOIN #KorCo    co6   ON kf.FundId = co6.FundId  AND co6.CompanyType  = 6
        LEFT JOIN #KorCo    co4   ON kf.FundId = co4.FundId  AND co4.CompanyType  = 4
        LEFT JOIN #KorCo    co8   ON kf.FundId = co8.FundId  AND co8.CompanyType  = 8
        LEFT JOIN #KorCo    co15  ON kf.FundId = co15.FundId AND co15.CompanyType = 15
        LEFT JOIN #KorCo    co5   ON kf.FundId = co5.FundId  AND co5.CompanyType  = 5
        LEFT JOIN #KorCo    co7   ON kf.FundId = co7.FundId  AND co7.CompanyType  = 7
        LEFT JOIN #KorBench bm    ON kf.FundId = bm.FundId
        LEFT JOIN #KorDealing kdeal ON kf.SecId = kdeal.SecId
        OUTER APPLY (
            SELECT TOP 1
                fn.InvestmentStrategy   AS investment_strategy_raw,
                COALESCE(
                    fn.InvestmentPhilosophy,
                    fn.StrategySummary,
                    fn.LongInvestmentStrategy,
                    fn.InvestmentDecisionMakingProcess,
                    fn.InvestmentRange,
                    fn.TargetMarketSummary,
                    fn.RiskNarrative,
                    fn.InvestmentStrategy
                ) AS investment_criteria_raw
            FROM {_REM}.CurrentData.dbo.FundNarratives fn WITH (NOLOCK)
            LEFT JOIN DocumentData.dbo.AttributeLanguageMapping alm WITH (NOLOCK)
                ON fn.LanguageId = alm.LanguageId
            WHERE fn.FundId = kf.FundId
            ORDER BY
                CASE WHEN alm.LanguageName = 'Korean' THEN 0 ELSE 1 END,
                fn.EffectiveDate DESC,
                fn.LastUpdate DESC
        ) narr
        LEFT JOIN (
            SELECT fml.FundId, mb.GivenName, mb.MiddleName, mb.FamilyName,
                   ROW_NUMBER() OVER (
                       PARTITION BY fml.FundId
                       ORDER BY fml.StartDate DESC
                   ) AS rn
            FROM  {_REM}.CurrentData.dbo.FundManagerLink fml WITH (NOLOCK)
            JOIN  #KorFunds kf2 ON kf2.FundId = fml.FundId
            LEFT JOIN {_REM}.CurrentData.dbo.ManagerBasic mb WITH (NOLOCK)
                ON fml.ManagerId = mb.ManagerId
                 AND mb.LanguageId = '0L00000235'
            WHERE fml.EndDate IS NULL
        ) mgr ON kf.FundId = mgr.FundId AND mgr.rn = 1;
        """,
    ]

    conn = connection or _default_connection()
    close_conn = connection is None
    cursor = conn.cursor()
    try:
        for idx, stmt in enumerate(statements, start=1):
            if verbose:
                print(f"Executing SQL block {idx}/{len(statements)}")
            cursor.execute(stmt)

        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        return _rows_to_df(rows, columns)
    except pyodbc.Error as exc:
        # Defensive fallback for intermittent SQL kill-state/session-terminated errors:
        # split the DocumentId set and retry with smaller batches.
        if has_doc_ids and len(normalized_doc_ids) > 1:
            if verbose:
                print(f"DB query failed ({exc}); splitting DocumentIds and retrying.")
            mid = len(normalized_doc_ids) // 2
            left_ids = normalized_doc_ids[:mid]
            right_ids = normalized_doc_ids[mid:]

            left_df = korean_db_data_by_document_ids(
                left_ids,
                fund_ids=fund_ids,
                connection=None,
                verbose=verbose,
            )
            right_df = korean_db_data_by_document_ids(
                right_ids,
                fund_ids=None,
                connection=None,
                verbose=verbose,
            )

            merged = pd.concat([left_df, right_df], ignore_index=True)
            dedupe_cols = [col for col in ["DocumentId", "sec_id", "fund_id", "isin"] if col in merged.columns]
            if dedupe_cols:
                merged = merged.drop_duplicates(subset=dedupe_cols).reset_index(drop=True)
            else:
                merged = merged.drop_duplicates().reset_index(drop=True)
            return merged
        raise
    finally:
        cursor.close()
        if close_conn:
            conn.close()
