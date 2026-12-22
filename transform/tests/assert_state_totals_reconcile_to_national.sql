-- Business-logic check: for each year, the sum of state-level drug cost should be
-- just under the CMS National total (states lose a little to small-count suppression).
-- A ratio outside the band means rows were dropped or double counted somewhere.
with state_total as (
    select data_year, sum(total_drug_cost) as cost from {{ ref('fct_prescribing_state') }} group by 1
),
national_total as (
    select data_year, sum(total_drug_cost) as cost from {{ ref('fct_prescribing_national') }} group by 1
)
select
    n.data_year,
    s.cost as state_cost,
    n.cost as national_cost,
    s.cost / n.cost as ratio
from national_total n
left join state_total s using (data_year)
where s.cost is null
   or s.cost / n.cost < {{ var('reconcile_min_ratio') }}
   or s.cost / n.cost > {{ var('reconcile_max_ratio') }}
