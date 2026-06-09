{{ config(materialized='table') }}

{#
    Provider dimension — one row per active NPI joined with their payment
    aggregates. Includes a high-value flag (top 20% by total payment amount).

    Why a dimension table here: dim_providers becomes the spine the
    dashboard, the action queue, and the ML feature store all join against.
#}

with payments_combined as (
    select physician_npi, payment_amount, company_name
    from {{ ref('stg_general_payments') }}
    where payment_amount is not null and payment_amount > 0

    union all

    select physician_npi, payment_amount, company_name
    from {{ ref('stg_research_payments') }}
    where payment_amount is not null and payment_amount > 0
),

payment_summary as (
    select
        physician_npi,
        count(*)                              as total_payments_received,
        sum(payment_amount)                   as total_payment_amount,
        count(distinct company_name)          as unique_companies,
        avg(payment_amount)                   as avg_payment_amount
    from payments_combined
    group by physician_npi
),

joined as (
    select
        p.npi,
        p.entity_type,
        p.last_name,
        p.first_name,
        p.credential,
        p.state,
        p.taxonomy_code,
        p.is_sole_proprietor,
        coalesce(ps.total_payments_received, 0)   as total_payments_received,
        coalesce(ps.total_payment_amount, 0)      as total_payment_amount,
        coalesce(ps.unique_companies, 0)          as unique_companies,
        coalesce(ps.avg_payment_amount, 0)        as avg_payment_amount
    from {{ ref('stg_npi_providers') }} p
    left join payment_summary ps
      on p.npi = ps.physician_npi
),

ranked as (
    -- percent_rank over total_payment_amount: providers with $0 sit at
    -- the bottom (~0.0), the highest-paid sit at 1.0. Anything >= 0.80
    -- is the top 20% by spend.
    select
        *,
        percent_rank() over (order by total_payment_amount) as payment_percentile
    from joined
)

select
    npi,
    entity_type,
    last_name,
    first_name,
    credential,
    state,
    taxonomy_code,
    is_sole_proprietor,
    total_payments_received,
    total_payment_amount,
    unique_companies,
    avg_payment_amount,
    case when payment_percentile >= 0.80 then true else false end as high_value_provider
from ranked
