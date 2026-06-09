{#
    Clean, typed view of active US providers from the NPPES dump.

    Why: RAW.NPI_PROVIDERS stores everything as VARCHAR including the
    deactivation date. This view casts what needs casting, trims free-text
    fields, and filters out deactivated providers so downstream models
    only deal with currently-active NPIs.
#}

with src as (
    select * from {{ source('raw', 'NPI_PROVIDERS') }}
)

select
    trim(NPI)                                  as npi,
    trim(ENTITY_TYPE_CODE)                     as entity_type,
    upper(trim(PROVIDER_LAST_NAME))            as last_name,
    upper(trim(PROVIDER_FIRST_NAME))           as first_name,
    upper(trim(PROVIDER_CREDENTIAL_TEXT))      as credential,
    upper(trim(PRACTICE_STATE))                as state,
    trim(TAXONOMY_CODE_1)                      as taxonomy_code,
    upper(trim(IS_SOLE_PROPRIETOR))            as is_sole_proprietor
from src
where NPI is not null
  and length(trim(NPI)) > 0
  -- Active providers only — NPI_DEACTIVATION_DATE is set when CMS deactivates
  -- a provider's record. Excluding them keeps payment joins meaningful.
  and (NPI_DEACTIVATION_DATE is null or trim(NPI_DEACTIVATION_DATE) = '')
