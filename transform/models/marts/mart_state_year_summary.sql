-- Reporting mart: one row per state-level geography per year, with year-over-year change.
-- Built from the state fact; ratios are computed from summed totals (not averaged).

with by_state_year as (
    select
        f.geography_key,
        f.data_year,
        count(*)                                                         as drugs_with_claims,
        sum(f.claim_count)                                               as claim_count,
        sum(f.fill_30day_count)                                          as fill_30day_count,
        sum(f.total_drug_cost)                                           as total_drug_cost,
        sum(f.beneficiary_out_of_pocket_cost)                            as beneficiary_out_of_pocket_cost,
        sum(case when d.is_opioid then f.claim_count else 0 end)         as opioid_claim_count,
        sum(case when d.is_antibiotic then f.claim_count else 0 end)     as antibiotic_claim_count
    from {{ ref('fct_prescribing_state') }} f
    join {{ ref('dim_drug') }} d using (drug_key)
    group by f.geography_key, f.data_year
),

with_ratios as (
    select
        *,
        total_drug_cost / nullif(claim_count, 0)                         as cost_per_claim,
        total_drug_cost / nullif(fill_30day_count, 0)                    as cost_per_30day_fill,
        opioid_claim_count / nullif(claim_count, 0)                      as opioid_claim_share,
        antibiotic_claim_count / nullif(claim_count, 0)                  as antibiotic_claim_share,
        beneficiary_out_of_pocket_cost / nullif(total_drug_cost, 0)      as out_of_pocket_share
    from by_state_year
)

select
    r.geography_key,
    g.geo_code,
    g.geo_name,
    g.state_abbr,
    g.geo_type,
    g.census_region,
    r.data_year,
    r.drugs_with_claims,
    r.claim_count,
    r.fill_30day_count,
    r.total_drug_cost,
    r.beneficiary_out_of_pocket_cost,
    r.opioid_claim_count,
    r.antibiotic_claim_count,
    r.cost_per_claim,
    r.cost_per_30day_fill,
    r.opioid_claim_share,
    r.antibiotic_claim_share,
    r.out_of_pocket_share,
    r.total_drug_cost / nullif(lag(r.total_drug_cost) over w, 0) - 1 as total_drug_cost_yoy_pct,
    r.cost_per_claim  / nullif(lag(r.cost_per_claim)  over w, 0) - 1 as cost_per_claim_yoy_pct
from with_ratios r
join {{ ref('dim_geography') }} g using (geography_key)
window w as (partition by r.geography_key order by r.data_year)
