"""Difficulty scenario identifiers for the M3 document corpus."""

from __future__ import annotations

from enum import StrEnum


class DifficultyScenario(StrEnum):
    # Incident extraction
    S01_SINGLE_INCIDENT_ONE_FACILITY = "S01_single_incident_one_facility"
    S02_INCIDENT_MULTI_FACILITY = "S02_incident_multi_facility"
    S03_MULTIPLE_INCIDENTS = "S03_multiple_incidents"
    S04_FACILITY_MENTIONED_NOT_AFFECTED = "S04_facility_mentioned_not_affected"
    S05_EXPLICITLY_UNAFFECTED = "S05_explicitly_unaffected"
    S06_HYPOTHETICAL_FUTURE_INCIDENT = "S06_hypothetical_future_incident"
    S07_CONFIRMED_HISTORICAL_INCIDENT = "S07_confirmed_historical_incident"
    S08_EXPLICITLY_RESOLVED = "S08_explicitly_resolved"
    S09_EXPECTED_RECOVERY_NOT_YET = "S09_expected_recovery_not_yet"
    S10_MISSING_OCCURRENCE_DATE = "S10_missing_occurrence_date"
    S11_AMBIGUOUS_DATE = "S11_ambiguous_date"
    S12_UNKNOWN_FACILITY = "S12_unknown_facility"
    # Production extraction
    S13_NEW_CONFIRMED_PRODUCTION = "S13_new_confirmed_production"
    S14_CORROBORATED_PRODUCTION = "S14_corroborated_production"
    S15_EXPLICIT_DENIAL_PRODUCTION = "S15_explicit_denial_production"
    S16_PRODUCTION_DISCONTINUED = "S16_production_discontinued"
    S17_PLANNED_FUTURE_PRODUCTION = "S17_planned_future_production"
    S18_CONDITIONAL_PRODUCTION = "S18_conditional_production"
    S19_PRODUCTION_WITH_LEAD_TIME = "S19_production_with_lead_time"
    S20_PRODUCTION_WITHOUT_LEAD_TIME = "S20_production_without_lead_time"
    S21_MULTI_ITEM_ONE_FACILITY = "S21_multi_item_one_facility"
    S22_SAME_ITEM_MULTI_FACILITY = "S22_same_item_multi_facility"
    # Entity identity
    S23_ABBREVIATED_ORG_NAME = "S23_abbreviated_org_name"
    S24_ALTERNATIVE_FACILITY_NAME = "S24_alternative_facility_name"
    S25_SIMILAR_NAMES_DIFF_SUPPLIER = "S25_similar_names_diff_supplier"
    S26_SIMILAR_NAMES_SAME_SUPPLIER = "S26_similar_names_same_supplier"
    S27_CITY_SUPPLIER_CONTEXT = "S27_city_supplier_context"
    S28_UNKNOWN_SUPPLIER = "S28_unknown_supplier"
    S29_UNKNOWN_FACILITY_ENTITY = "S29_unknown_facility_entity"
    S30_UNKNOWN_ITEM = "S30_unknown_item"
    S31_AMBIGUOUS_ITEM_ALIAS = "S31_ambiguous_item_alias"
    S32_PRODUCT_CODE_DISAMBIGUATES = "S32_product_code_disambiguates"
    S33_PRONOUN_INDIRECT_REF = "S33_pronoun_indirect_ref"
    S34_MULTIPLE_MENTIONS_SAME_ENTITY = "S34_multiple_mentions_same_entity"
    # Semantic / evidence
    S35_OWNERSHIP_CONTRADICTION = "S35_ownership_contradiction"
    S36_OWNERSHIP_CORROBORATION = "S36_ownership_corroboration"
    S37_MULTI_SPAN_EVIDENCE = "S37_multi_span_evidence"
    S38_REPEATED_QUOTATION = "S38_repeated_quotation"
    S39_RELEVANT_AND_IRRELEVANT = "S39_relevant_and_irrelevant"
    S40_NO_IN_SCOPE_ASSERTIONS = "S40_no_in_scope_assertions"
    S41_MULTIPLE_DIFFICULTIES = "S41_multiple_difficulties"
    S42_QUOTED_INSTRUCTIONS = "S42_quoted_instructions"


ALL_SCENARIOS: tuple[DifficultyScenario, ...] = tuple(DifficultyScenario)
