{#
    Per-payment view of CMS Open Payments — Research (trial funding paid
    to the physician investigator). Same column shape as general payments
    so they union cleanly in fact_payments — nature_of_payment is set to
    a constant since research payments don't carry a nature classification.
#}

with src as (
    select * from {{ source('raw', 'CMS_RESEARCH_PAYMENTS') }}
)

select
    trim(COVERED_RECIPIENT_NPI)                                 as physician_npi,
    trim(APPLICABLE_MANUFACTURER_OR_APPLICABLE_GPO_MAKING_PAYMENT_NAME)
                                                                as company_name,
    try_cast(TOTAL_AMOUNT_OF_PAYMENT_USDOLLARS as float)         as payment_amount,
    try_to_date(DATE_OF_PAYMENT, 'MM/DD/YYYY')                   as payment_date,
    'Research Funding'                                           as nature_of_payment,
    upper(trim(RECIPIENT_CITY))                                  as city,
    upper(trim(RECIPIENT_STATE))                                 as state,
    trim(COVERED_RECIPIENT_SPECIALTY_1)                          as physician_specialty
from src
where COVERED_RECIPIENT_NPI is not null
  and length(trim(COVERED_RECIPIENT_NPI)) > 0
