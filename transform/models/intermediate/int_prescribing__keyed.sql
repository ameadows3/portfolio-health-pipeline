-- Intermediate: add surrogate keys and drop rows the marts cannot use.
--   drug_key      = hash of (brand_name, generic_name). The pair is the drug
--                   identity in this dataset (there is no NDC at this level).
--   geography_key = hash of geo_code, or 'national' for the National row.
-- Excluded: State rows with no geo_code (1 row per year in the CMS files).

with staged as (
    select * from {{ ref('stg_cms__part_d_geo_drug') }}
)

select
    md5(lower(brand_name) || '|' || lower(generic_name))                as drug_key,
    case when geo_level = 'national' then md5('national') else md5(geo_code) end as geography_key,
    *
from staged
where not (geo_level = 'state' and geo_code is null)
