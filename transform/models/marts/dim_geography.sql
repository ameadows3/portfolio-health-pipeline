-- Dimension: one row per state-level geography CMS reports (50 states, DC,
-- territories, and CMS codes such as "Unknown" or "Foreign Country").
-- Census region/division come from the state_regions seed (states + DC only).

with geos as (
    select
        geography_key,
        geo_code,
        arg_max(geo_name, data_year) as geo_name
    from {{ ref('int_prescribing__keyed') }}
    where geo_level = 'state'
    group by geography_key, geo_code
),

regions as (
    select * from {{ ref('state_regions') }}
)

select
    geos.geography_key,
    geos.geo_code,
    geos.geo_name,
    regions.state_abbr,
    case
        when regions.geo_code is not null then 'state_or_dc'
        when geos.geo_code in ('60', '66', '69', '72', '78') then 'territory'
        else 'other'          -- military mail codes, Unknown, Foreign Country
    end as geo_type,
    regions.census_region,
    regions.census_division
from geos
left join regions on geos.geo_code = regions.geo_code
