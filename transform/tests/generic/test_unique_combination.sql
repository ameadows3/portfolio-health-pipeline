{#
  Custom generic test: the combination of columns must be unique (the model's grain).
  Written by hand rather than pulling in the dbt_utils package, to keep the
  project dependency-free.
#}
{% test unique_combination(model, columns) %}
select {{ columns | join(', ') }}, count(*) as n
from {{ model }}
group by {{ columns | join(', ') }}
having count(*) > 1
{% endtest %}
