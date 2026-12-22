-- Fact: prescribing per state, per drug, per year.
-- Grain: geography_key x drug_key x data_year.
-- Additive measures: claims, 30-day fills, drug cost, out-of-pocket cost.
-- NOT additive: beneficiary_count and prescriber_count (one person can take many
-- drugs, so summing across drugs counts them more than once).

select
    md5(geography_key || '|' || drug_key || '|' || data_year::varchar) as prescribing_key,
    geography_key,
    drug_key,
    data_year,
    prescriber_count,
    claim_count,
    fill_30day_count,
    total_drug_cost,
    beneficiary_count,
    ge65_claim_count,
    ge65_fill_30day_count,
    ge65_total_drug_cost,
    ge65_beneficiary_count,
    is_ge65_suppressed,
    lis_beneficiary_cost_share,
    nonlis_beneficiary_cost_share,
    lis_beneficiary_cost_share + nonlis_beneficiary_cost_share as beneficiary_out_of_pocket_cost
from {{ ref('int_prescribing__keyed') }}
where geo_level = 'state'
