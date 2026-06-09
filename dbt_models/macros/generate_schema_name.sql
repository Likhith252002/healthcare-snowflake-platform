{#
    Override dbt's default schema-name generation.

    Default behavior: when a model has +schema: X, dbt builds it in
    `{target.schema}_X` (e.g. ANALYTICS_ML). We want the schema we
    configured to be used verbatim so models land in HEALTHCARE_DB.ML,
    not HEALTHCARE_DB.ANALYTICS_ML.

    When no schema is configured at the model level, fall back to the
    target schema from profiles.yml.
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- set default_schema = target.schema -%}
    {%- if custom_schema_name is none -%}
        {{ default_schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
