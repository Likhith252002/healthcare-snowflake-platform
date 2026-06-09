{{ config(materialized='table') }}

{#
    Unified payments fact — every general + research payment with a
    payment_type tag plus the provider's name / credential / state from
    the NPI master.

    Filters: drops rows where the company never specified a payment amount
    (rare but present), since they don't contribute to any aggregation
    the dashboard cares about.
#}

with general as (
    select
        'General'                       as payment_type,
        physician_npi,
        company_name,
        payment_amount,
        payment_date,
        nature_of_payment,
        city,
        state                           as recipient_state,
        physician_specialty
    from {{ ref('stg_general_payments') }}
    where payment_amount is not null and payment_amount > 0
),

research as (
    select
        'Research'                      as payment_type,
        physician_npi,
        company_name,
        payment_amount,
        payment_date,
        nature_of_payment,
        city,
        state                           as recipient_state,
        physician_specialty
    from {{ ref('stg_research_payments') }}
    where payment_amount is not null and payment_amount > 0
),

unioned as (
    select * from general
    union all
    select * from research
)

select
    u.payment_type,
    u.physician_npi,
    u.company_name,
    u.payment_amount,
    u.payment_date,
    u.nature_of_payment,
    u.city,
    u.recipient_state,
    u.physician_specialty,
    p.last_name        as provider_last_name,
    p.first_name       as provider_first_name,
    p.credential       as provider_credential,
    p.taxonomy_code    as provider_taxonomy_code,
    p.state            as provider_state
from unioned u
left join {{ ref('stg_npi_providers') }} p
  on u.physician_npi = p.npi
