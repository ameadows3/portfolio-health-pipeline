-- Staging: one row per raw row. Rename to readable snake_case, cast types,
-- trim text, and turn CMS Y/N flags and suppression markers into booleans.
-- No filtering and no business logic here, so this model always reconciles 1:1 to raw.

with source as (
    select * from {{ source('cms_raw', 'part_d_geo_drug') }}
),

renamed as (
    select
        cast(data_year as integer)                         as data_year,
        lower(trim(Prscrbr_Geo_Lvl))                       as geo_level,         -- 'national' | 'state'
        nullif(trim(Prscrbr_Geo_Cd), '')                   as geo_code,          -- state FIPS code
        nullif(trim(Prscrbr_Geo_Desc), '')                 as geo_name,
        trim(Brnd_Name)                                    as brand_name,
        trim(Gnrc_Name)                                    as generic_name,

        -- volume and cost (all beneficiary groups)
        cast(nullif(Tot_Prscrbrs, '') as integer)          as prescriber_count,
        cast(nullif(Tot_Clms, '') as integer)              as claim_count,
        cast(nullif(Tot_30day_Fills, '') as double)        as fill_30day_count,
        cast(nullif(Tot_Drug_Cst, '') as decimal(18, 2))   as total_drug_cost,
        cast(nullif(Tot_Benes, '') as integer)             as beneficiary_count,  -- null = suppressed (<11)

        -- beneficiaries aged 65+. CMS uses '*' (fewer than 11) and '#'
        -- (hidden so the '*' value cannot be worked out) to suppress values.
        nullif(trim(GE65_Sprsn_Flag), '') is not null      as is_ge65_suppressed,
        cast(nullif(GE65_Tot_Clms, '') as integer)         as ge65_claim_count,
        cast(nullif(GE65_Tot_30day_Fills, '') as double)   as ge65_fill_30day_count,
        cast(nullif(GE65_Tot_Drug_Cst, '') as decimal(18, 2)) as ge65_total_drug_cost,
        nullif(trim(GE65_Bene_Sprsn_Flag), '') is not null as is_ge65_bene_suppressed,
        cast(nullif(GE65_Tot_Benes, '') as integer)        as ge65_beneficiary_count,

        -- what beneficiaries paid out of pocket, split by Low-Income Subsidy status
        cast(nullif(LIS_Bene_Cst_Shr, '') as decimal(18, 2))    as lis_beneficiary_cost_share,
        cast(nullif(NonLIS_Bene_Cst_Shr, '') as decimal(18, 2)) as nonlis_beneficiary_cost_share,

        Opioid_Drug_Flag    = 'Y' as is_opioid,
        Opioid_LA_Drug_Flag = 'Y' as is_long_acting_opioid,
        Antbtc_Drug_Flag    = 'Y' as is_antibiotic,
        Antpsyct_Drug_Flag  = 'Y' as is_antipsychotic,

        source_file,
        loaded_at
    from source
)

select * from renamed
