-- The summary mart must not gain or lose dollars when it joins dimensions
-- (a classic fan-out bug). Totals per year must equal the fact table to the cent.
with fact as (
    select data_year, sum(total_drug_cost) as cost from {{ ref('fct_prescribing_state') }} group by 1
),
summary as (
    select data_year, sum(total_drug_cost) as cost from {{ ref('mart_state_year_summary') }} group by 1
)
select *
from fact f
full outer join summary s using (data_year)
where abs(coalesce(f.cost, 0) - coalesce(s.cost, 0)) > 0.01
