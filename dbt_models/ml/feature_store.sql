{{ config(materialized='table', schema='ML') }}

{#
    Provider-level ML feature table. One row per physician NPI that ever
    received a payment, with engineered features ready for downstream
    training (Layer 4) and the dashboard.

    Feature definitions:
      total_general_payments   — sum of all General-Payments dollars
      total_research_payments  — sum of all Research-Payments dollars
      total_payment_amount     — sum of both
      unique_paying_companies  — distinct manufacturers paying this NPI
      payment_frequency_score  — ln(payment_count + 1)  (log scale, dampens outliers)
      specialty_risk_score     — ln(avg payment seen in this provider's primary specialty + 1)
      state_density_score      — ln(active NPI count in this provider's state + 1)
      is_high_value            — boolean flag for top 20% by total_payment_amount
#}

with general_agg as (
    select
        physician_npi,
        sum(payment_amount)                   as total_general_payments,
        count(*)                              as general_count,
        count(distinct company_name)          as unique_companies_general
    from {{ ref('stg_general_payments') }}
    where payment_amount is not null and payment_amount > 0
    group by physician_npi
),

research_agg as (
    select
        physician_npi,
        sum(payment_amount)                   as total_research_payments,
        count(*)                              as research_count,
        count(distinct company_name)          as unique_companies_research
    from {{ ref('stg_research_payments') }}
    where payment_amount is not null and payment_amount > 0
    group by physician_npi
),

provider_specialty as (
    -- Pick *a* specialty per physician from the General payments — most
    -- providers report the same one across rows, so any_value is fine
    -- and far cheaper than computing the mode.
    select
        physician_npi,
        any_value(physician_specialty)        as specialty
    from {{ ref('stg_general_payments') }}
    where physician_specialty is not null
      and length(trim(physician_specialty)) > 0
    group by physician_npi
),

specialty_stats as (
    -- Specialty-level: average payment seen across all providers in that
    -- specialty. High avg ⇒ a specialty that pharma pays a lot — the
    -- specialty_risk_score scales with that.
    select
        physician_specialty                   as specialty,
        avg(payment_amount)                   as avg_payment_in_specialty
    from {{ ref('stg_general_payments') }}
    where payment_amount is not null and payment_amount > 0
      and physician_specialty is not null
    group by physician_specialty
),

state_stats as (
    -- State-level: count of active providers per state from the NPI master.
    -- state_density_score is the log of this — higher in CA / NY / TX,
    -- lower in less-populated states.
    select
        state,
        count(*)                              as providers_in_state
    from {{ ref('stg_npi_providers') }}
    where state is not null
      and length(trim(state)) > 0
    group by state
),

combined as (
    -- Full outer join so a provider who only ever appears in Research is
    -- still in the feature store (vice versa for General-only).
    select
        coalesce(g.physician_npi, r.physician_npi)                     as npi,
        coalesce(g.total_general_payments, 0)                          as total_general_payments,
        coalesce(r.total_research_payments, 0)                         as total_research_payments,
        coalesce(g.total_general_payments, 0)
            + coalesce(r.total_research_payments, 0)                   as total_payment_amount,
        -- Distinct companies is approximated by max() since the same
        -- company could appear in both general + research; doing a true
        -- distinct here would require a re-aggregation of the raw rows.
        greatest(coalesce(g.unique_companies_general, 0),
                 coalesce(r.unique_companies_research, 0))             as unique_paying_companies,
        coalesce(g.general_count, 0) + coalesce(r.research_count, 0)   as payment_count
    from general_agg g
    full outer join research_agg r
      on g.physician_npi = r.physician_npi
),

threshold as (
    -- 80th percentile of total_payment_amount among providers who actually
    -- received payments — the cutoff for is_high_value.
    select
        percentile_cont(0.80) within group (order by total_payment_amount)
            as p80_payment_amount
    from combined
    where total_payment_amount > 0
)

select
    c.npi,
    c.total_general_payments,
    c.total_research_payments,
    c.total_payment_amount,
    c.unique_paying_companies,
    ln(c.payment_count + 1)                                                as payment_frequency_score,
    coalesce(ln(ss.avg_payment_in_specialty + 1), 0)                       as specialty_risk_score,
    coalesce(ln(sts.providers_in_state + 1), 0)                            as state_density_score,
    case when c.total_payment_amount >= t.p80_payment_amount
         then true else false end                                          as is_high_value
from combined c
cross join threshold t
left join provider_specialty ps   on c.npi = ps.physician_npi
left join specialty_stats ss      on ps.specialty = ss.specialty
left join {{ ref('stg_npi_providers') }} p on c.npi = p.npi
left join state_stats sts         on p.state = sts.state
