-- Dimension: one row per drug (brand name + generic name) seen in any year.
-- Class flags: CMS sets them per row, and for about 50 drugs the antipsychotic
-- flag differs between states or years. A drug counts as in a class here if
-- CMS flagged it in any row.

with rows_ as (
    select * from {{ ref('int_prescribing__keyed') }}
)

select
    drug_key,
    -- names: keep the spelling from the most recent year
    arg_max(brand_name, data_year)   as brand_name,
    arg_max(generic_name, data_year) as generic_name,
    bool_or(is_opioid)               as is_opioid,
    bool_or(is_long_acting_opioid)   as is_long_acting_opioid,
    bool_or(is_antibiotic)           as is_antibiotic,
    bool_or(is_antipsychotic)        as is_antipsychotic,
    min(data_year)                   as first_year_seen,
    max(data_year)                   as last_year_seen
from rows_
group by drug_key
