{#
    Per-payment view of CMS Open Payments — General (meals, consulting,
    travel, speaking, etc.). Cast money + date out of VARCHAR; project to
    the columns the analytics + ML layers actually use.
#}

with src as (
    select * from {{ source('raw', 'CMS_GENERAL_PAYMENTS') }}
)

select
    trim(COVERED_RECIPIENT_NPI)                                 as physician_npi,
    trim(APPLICABLE_MANUFACTURER_OR_APPLICABLE_GPO_MAKING_PAYMENT_NAME)
                                                                as company_name,
    try_cast(TOTAL_AMOUNT_OF_PAYMENT_USDOLLARS as float)         as payment_amount,
    try_to_date(DATE_OF_PAYMENT, 'MM/DD/YYYY')                   as payment_date,
    trim(NATURE_OF_PAYMENT_OR_TRANSFER_OF_VALUE)                 as nature_of_payment,
    upper(trim(RECIPIENT_CITY))                                  as city,
    upper(trim(RECIPIENT_STATE))                                 as state,
    trim(COVERED_RECIPIENT_SPECIALTY_1)                          as physician_specialty
from src
where COVERED_RECIPIENT_NPI is not null
  and length(trim(COVERED_RECIPIENT_NPI)) > 0
