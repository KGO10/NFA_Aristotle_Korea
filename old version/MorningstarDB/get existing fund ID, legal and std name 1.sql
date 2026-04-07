-- get existing fund ID, legal and std name
-- srv: dcprdreportdb.dcc8fc7.eas.morningstar.com


select
	--top 100
	-- Status
	CASE FCB.Status
		WHEN 0 THEN 'Obsolete'
		WHEN 1 THEN 'Active'
		WHEN 2 THEN 'Pending'
		ELSE CAST(FCB.Status AS VARCHAR(20))
	END AS Status,
	CASE FCB.ObsoleteType
        WHEN Null THEN 'None'
        WHEN 'L' THEN 'Liquidated'
		WHEN 'M' THEN 'Merged'
		WHEN 'J' THEN 'Junk'
		WHEN 'N' THEN 'Not Launched'
		ELSE FCB.ObsoleteType
    END AS 'Obsolete Type',
	
	-- Fund Type
	CASE
		WHEN SUBSTRING(KF.ClassificationCode_KOR, 5, 1) IN ('1','2','3')
			AND SUBSTRING(KF.ClassificationCode_KOR, 6, 1) = 'Z'
			THEN 'Single Level'
		ELSE
			CASE ID.IdentifierType
				WHEN 52 THEN 'Fund Level'
				WHEN 25 THEN 'Share Level'
			END
    END AS 'Identifier Type',

	-- Identifiers
	KF.FCCode,
	CASE
		WHEN SUBSTRING(KF.ClassificationCode_KOR, 5, 1) IN ('1','2','3')
			AND SUBSTRING(KF.ClassificationCode_KOR, 6, 1) = 'Z'
			THEN KF.ClassificationCode_KOR
		WHEN ID.IdentifierType = 52
			AND NOT (SUBSTRING(KF.ClassificationCode_KOR, 5, 1) IN ('1','2','3') AND SUBSTRING(KF.ClassificationCode_KOR, 6, 1) = 'Z')
			THEN KF.ClassificationCode_KOR
        ELSE
			(Select SKF.ClassificationCode_KOR 
			from CurrentData.dbo.KoreanFeature SKF
			Where FCB.FundId = SKF.InvestmentId)
	END AS 'Fund Classification Code',	
	CASE
		WHEN SUBSTRING(KF.ClassificationCode_KOR, 5, 1) IN ('1','2','3')
			AND SUBSTRING(KF.ClassificationCode_KOR, 6, 1) = 'Z'
			THEN KF.ClassificationCode_KOR
		WHEN ID.IdentifierType = 25
			AND NOT (SUBSTRING(KF.ClassificationCode_KOR, 5, 1) IN ('1','2','3') AND SUBSTRING(KF.ClassificationCode_KOR, 6, 1) = 'Z')
			THEN KF.ClassificationCode_KOR
        ELSE
			NULL
	END AS 'Share Classification Code',
	ID.Identifier　AS 'KR Code',
	CASE ID.IdentifierType
        WHEN 52 THEN FB.FundId
        WHEN 25 THEN FCB.FundId
    END AS 'FundId',
	FCB.SecId,

	
	-- Name [Korean and English]
	MLI.LegalName AS 'LegalName[KR]',
	MLI.Name AS 'StdName[KR]',
	CASE ID.IdentifierType
        WHEN 52 THEN FB.LegalName
		WHEN 25 THEN FCB.LegalName
        Else Null
    END AS 'LegalName[EN]',
	CASE ID.IdentifierType
        WHEN 52 THEN FB.Name
		WHEN 25 THEN FCB.Name
        Else Null
    END AS 'StdName[EN]',
	
	-- Additional Info
	KF.InvestmentRiskLevel,
	FA.FundOfFunds,
	FA.MasterFund,
	FA.MasterFeeder as 'FeederFund',
	FA.IndexFund,
	FA.EnhancedIndexFund,
	FA.LifeCycleFund,
	FA.NonDiversifiedFund,
	FA.SociallyResponsibleFund,
	FA.LeveragedFund,
	FA.CoveredCall,
	FA.InverseFund,
	FA.LeveragedFund,
	FA.DividendYieldFund,
	FA.TaxManaged,
	FA.CommodityTracking,
	FA.CommodityTrackingType,
	FCA.ForRetirementPlan,
	KF.GroupStockFund,
	KF.KOSPI200Index,
	KF.PersonalPension,
	KF.MonthlyPayment,
	PC.InstitutionalOnly,
	FCA.RestrictInvestor,
	FCA.InvestmentProfile,
	CASE INF.IncomeDistribution
        WHEN 1 THEN 'INC'	-- Income Distribution
		WHEN 2 THEN 'ACC'	-- Accumulated Distribution
        Else Null
    END AS 'DistributionStatus',

	-- Benchmark (Uncomment this when needed)
	--FRBM.IndexId,
	--FRBM.BenchmarkType,
	--FRBM.MultiLingName,

	-- Date	
	FORMAT(FCB.EffectiveDate, 'yyyy-MM-dd') as EffectiveDate,
	FORMAT(FCB.InceptionDate, 'yyyy-MM-dd') as InceptionDate,
	FORMAT(FCB.ObsoleteDate, 'yyyy-MM-dd') as ObsoleteDate,
	FORMAT(FCB.LastUpdate, 'yyyy-MM-dd') as LastUpdate

from CurrentData.dbo.InvestmentIdentifier ID
left join CurrentData.dbo.FundBasic FB on ID.InvestmentId = FB.FundId
left join CurrentData.dbo.FundClassBasic FCB on ID.InvestmentId = FCB.SecId
left join CurrentData.dbo.MultilingualInvestment MLI on ID.InvestmentId = MLI.InvestmentId
left join CurrentData.dbo.KoreanFeature KF on ID.InvestmentId = KF.InvestmentId
left join CurrentData.dbo.FundAttributes FA on (FB.FundId = FA.FundId) OR (FCB.FundId = FA.FundId)
left join CurrentData.dbo.FundClassAttributes FCA on FCA.SecId = FCB.SecId
left join CurrentData.dbo.PurchaseConstraint PC on PC.SecId = FCB.SecId
--left join CurrentData.dbo.FundRawBenchmarkMapping FRBM on (FB.FundId = FRBM.FundId) OR (FCB.FundId = FRBM.FundId)
left join CurrentData.dbo.InternationalFeature INF on ID.InvestmentId = INF.InvestmentId

/*
-- Search by multiple identifier ids
where ID.Identifier In (
'KR5105AK2164',
'KR5105AK6157',
'KR5105AK6165',
'KR5105AK6173',
'KR5105AK6215',
'KR5105AK6223',
'KR5105AK6280',
'KR5105AR4395',
'KR5105AK6298',
'KR5105AK6306',
'KR5105AK6314',
'KR5105AK6363',
'KR5105AK6371',
'KR5105AR4411',
'KR5105AU4135',
'KR5105AU4143',
'KR5105AU4150',
'KR5105AR4874',
'KR5105AR4882',
'K55235DA0242',
'K55235DA0085'
)
*/
/*
-- Search by multiple investment ids
where ID.InvestmentId in (
'F00000ZJNI',
'F00000ZJNJ',
'F0000173YD',
'F000011D34',
'F00000ZUNR',
'F00000OY41',
'F00001F90H',
'F00001F9A4',
'F00001F9A2',
'F00001F9JK',
'F00001F9JL',
'F00000PN7M',
'F00001MYOJ',
'F00001MYOM',
'F00001NMEV',
'F00001NMEP'
)
*/
/*
-- Search by multiple Fund ids
where FB.FundId in (
'FS0000KO4M'
)
or FCB.FundId in (
'FS0000KO4M'
)
*/
/*
-- Search by liquidated fund only
where FCB.Status = '0'
and FCB.ObsoleteType = 'L'
and FCB.ObsoleteDate between '2026-03-06' and '2026-03-12'
*/

where MLI.LegalName like N'%IBK그랑프리국공채MMF개인투자신탁 1%국공채%'
--where FCB.LegalName like '%return%'
--where BML.BenchmarkLabel like N'%Global&Sustainable%'
--where FCB.EffectiveDate >= '2022-01-02'
--where FRBM.MultiLingName like N'%MSCI World Index%'
--where FA.MasterFeeder = '1'

--and FCB.Status = '1'
--and FCB.FundId is null
--and ID.IdentifierType = '52'
--and MLI.LegalName like N'%사모%'

--where ID.IdentifierType in ('25','52')

and ID.IdentifierType in ('25','52')
--order by 'FundId' asc, FCB.SecId asc, 'LegalName[KR]' desc
order by 'FundId', 'Identifier Type'



-- Add fields: Distribution Status
--select top 100 *
--from CurrentData.dbo.InternationalFeature
--where InvestmentId in (
--'F000024T3T',
--'F000024T3N'
--)
-- IncomeDistribution 1 = Income Distribution
-- IncomeDistribution 2 = Accumulated Distribution



-- Add fields: Distribution Status
--select top 100 *
--from SupportData.dbo.PolicyInternationalFeature


-- Add fields: Suppression