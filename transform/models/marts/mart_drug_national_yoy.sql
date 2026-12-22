-- Reporting mart: one row per drug, comparing national 2023 vs 2024.
-- A full outer join keeps drugs that appear in only one of the two years.
{% set prior_year = 2023 %}
{% set current_year = 2024 %}

with prior as (
    select * from {{ ref('fct_prescribing_national') }} where data_year = {{ prior_year }}
),
curr as (
    select * from {{ ref('fct_prescribing_national') }} where data_year = {{ current_year }}
),
joined as (
    select
        coalesce(curr.drug_key, prior.drug_key) as drug_key,
        prior.total_drug_cost as total_drug_cost_{{ prior_year }},
        curr.total_drug_cost  as total_drug_cost_{{ current_year }},
        prior.claim_count     as claim_count_{{ prior_year }},
        curr.claim_count      as claim_count_{{ current_year }},
        prior.beneficiary_count as beneficiary_count_{{ prior_year }},
        curr.beneficiary_count  as beneficiary_count_{{ current_year }}
    from curr
    full outer join prior using (drug_key)
)

select
    j.drug_key,
    d.brand_name,
    d.generic_name,
    d.is_opioid,
    d.is_antibiotic,
    d.is_antipsychotic,
    j.total_drug_cost_{{ prior_year }},
    j.total_drug_cost_{{ current_year }},
    coalesce(j.total_drug_cost_{{ current_year }}, 0) - coalesce(j.total_drug_cost_{{ prior_year }}, 0) as total_drug_cost_change,
    j.total_drug_cost_{{ current_year }} / nullif(j.total_drug_cost_{{ prior_year }}, 0) - 1          as total_drug_cost_change_pct,
    j.claim_count_{{ prior_year }},
    j.claim_count_{{ current_year }},
    j.total_drug_cost_{{ prior_year }}   / nullif(j.claim_count_{{ prior_year }}, 0)   as cost_per_claim_{{ prior_year }},
    j.total_drug_cost_{{ current_year }} / nullif(j.claim_count_{{ current_year }}, 0) as cost_per_claim_{{ current_year }},
    j.beneficiary_count_{{ prior_year }},
    j.beneficiary_count_{{ current_year }},
    rank() over (order by j.total_drug_cost_{{ current_year }} desc nulls last) as cost_rank_{{ current_year }}
from joined j
join {{ ref('dim_drug') }} d using (drug_key)
