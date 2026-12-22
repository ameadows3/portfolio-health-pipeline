{#
  Custom generic test: a measure column must never be negative.
  Usage in YAML:   - non_negative
  Nulls are allowed (CMS suppresses small counts); use not_null separately if needed.
#}
{% test non_negative(model, column_name) %}
select {{ column_name }}
from {{ model }}
where {{ column_name }} < 0
{% endtest %}
