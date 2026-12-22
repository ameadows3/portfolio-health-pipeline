-- Staging must not drop or duplicate rows: counts per year must match raw exactly.
with raw_counts as (
    select cast(data_year as integer) as data_year, count(*) as n
    from {{ source('cms_raw', 'part_d_geo_drug') }}
    group by 1
),
stg_counts as (
    select data_year, count(*) as n
    from {{ ref('stg_cms__part_d_geo_drug') }}
    group by 1
)
select *
from raw_counts r
full outer join stg_counts s using (data_year)
where r.n is distinct from s.n
