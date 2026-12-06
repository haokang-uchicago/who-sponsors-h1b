import pandas as pd
import pytest

from batch.crosswalk import CROSSWALK_COLUMNS, CrosswalkError, build, make_id, suggest
from ingestion.coverage_check.check_coverage import normalize

TARGETS = pd.DataFrame([
    {"employer_id": "instacart", "platform": "greenhouse", "slug": "instacart", "employer_name": ""},
    {"employer_id": "stripe", "platform": "greenhouse", "slug": "stripe", "employer_name": "Stripe, LLC"},
])


def manual(*rows):
    cols = ["employer_id", "employer_name_canonical", "source", "raw_name", "tax_id_last4", "match_method", "note"]
    return pd.DataFrame([dict(zip(cols, r)) for r in rows], columns=cols).fillna("")


def test_build_contract_columns_and_board_lookup():
    out = build(manual(
        ("instacart", "Maplebear Inc.", "dol", "MAPLEBEAR INC.", "", "", ""),
        ("instacart", "Maplebear Inc.", "uscis", "Maplebear Inc", "1234", "", ""),
        ("uchicago", "The University of Chicago", "dol", "The University of Chicago", "", "", ""),
    ), TARGETS)
    assert list(out.columns) == CROSSWALK_COLUMNS
    ic = out[out.employer_id == "instacart"]
    assert set(ic.dol_name_normalized) == {"maplebear", ""}
    assert set(ic.uscis_name_normalized) == {"maplebear", ""}
    assert set(ic.platform) == {"greenhouse"} and set(ic.slug) == {"instacart"}
    assert set(ic.match_method) == {"manual"}
    assert ic[ic.uscis_name_normalized != ""].uscis_tax_id_last4.item() == "1234"
    assert out[out.employer_id == "uchicago"].platform.item() == ""


def test_normalized_columns_use_normalize_exactly():
    raw = "Cognizant Technology Solutions U.S. Corporation"
    out = build(manual(("cognizant", "Cognizant", "dol", raw, "", "", "")), TARGETS)
    assert out.dol_name_normalized.item() == normalize(raw)


def test_duplicate_spellings_collapse_to_one_row():
    out = build(manual(
        ("stripe", "Stripe, LLC", "dol", "Stripe, LLC", "", "", ""),
        ("stripe", "Stripe, LLC", "dol", "STRIPE LLC", "", "", ""),
    ), TARGETS)
    assert len(out) == 1


@pytest.mark.parametrize("rows, msg", [
    ([("a", "A", "dol", "Acme Inc", "", "", ""), ("b", "B", "dol", "ACME INC.", "", "", "")], "several employer_ids"),
    ([("a", "A", "dol", "Acme Inc", "", "", ""), ("a", "A2", "dol", "Acme Labs", "", "", "")], "several canonical"),
    ([("Bad-Id", "A", "dol", "Acme", "", "", "")], "lowercase"),
    ([("a", "A", "lca", "Acme", "", "", "")], "source"),
    ([("a", "A", "dol", "Acme", "", "guess", "")], "match_method"),
    ([("a", "A", "uscis", "Acme", "12", "", "")], "4 digits"),
    ([("a", "A", "dol", "Acme", "1234", "", "")], "only applies to uscis"),
    ([("a", "A", "dol", "Inc.", "", "", "")], "empty string"),
    ([("a", "", "dol", "Acme", "", "", "")], "no employer_name_canonical"),
])
def test_build_rejects_bad_input(rows, msg):
    with pytest.raises(CrosswalkError, match=msg):
        build(manual(*rows), TARGETS)


def test_make_id():
    assert make_id("Cognizant Technology Solutions US Corp") == "cognizant_technology_solutions"


def test_suggest_groups_by_fein_and_prefers_target_ids():
    cands = pd.DataFrame([
        {"source": "dol", "raw_name": "Cognizant Technology Solutions US Corp", "fein": "13-3728359", "n": "900"},
        {"source": "dol", "raw_name": "Cognizant Technology Solutions U.S. Corporation", "fein": "133728359", "n": "50"},
        {"source": "dol", "raw_name": "Stripe, LLC", "fein": "", "n": "160"},
        {"source": "uscis", "raw_name": "STRIPE LLC", "fein": "", "n": "40"},
    ])
    review = suggest(cands, TARGETS)
    cog = review[review.raw_name.str.startswith("Cognizant")]
    assert set(cog.proposed_employer_id) == {"cognizant_technology_solutions"}
    assert set(cog.group_n) == {950}
    st = review[review.raw_name.str.upper().str.startswith("STRIPE")]
    assert set(st.proposed_employer_id) == {"stripe"} and st.on_target_list.all()
    assert review.iloc[0].group_n == 950   # biggest group first
