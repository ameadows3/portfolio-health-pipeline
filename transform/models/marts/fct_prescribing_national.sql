-- Fact: national prescribing per drug, per year, taken from the CMS National rows.
-- Grain: drug_key x data_year. Use this, not a sum of states, for national
-- numbers: it includes the small counts CMS suppresses at state level.

select
    md5(drug_key || '|' || data_year::varchar) as national_prescribing_key,
    drug_key,
    data_year,
    prescriber_count,
    claim_count,
    fill_30day_count,
    total_drug_cost,
    beneficiary_count,
    ge65_claim_count,
    ge65_total_drug_cost,
    lis_beneficiary_cost_share,
    nonlis_beneficiary_cost_share,
    lis_beneficiary_cost_share + nonlis_beneficiary_cost_share as beneficiary_out_of_pocket_cost
from {{ ref('int_prescribing__keyed') }}
where geo_level = 'national'
