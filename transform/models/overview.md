{% docs __overview__ %}
# Medicare Part D prescribing warehouse

Source: CMS "Medicare Part D Prescribers - by Geography and Drug", data years 2023 and 2024.

Layers:
- **raw** - CSV loaded as text by `pipeline/ingest.py`
- **staging** - typed and renamed, 1:1 with raw
- **intermediate** - surrogate keys, unusable rows removed
- **marts** - star schema (`dim_drug`, `dim_geography`, `fct_prescribing_state`,
  `fct_prescribing_national`) plus two reporting tables

All dollar amounts are gross drug cost before manufacturer rebates.
{% enddocs %}
