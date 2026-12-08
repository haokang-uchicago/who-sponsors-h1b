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


def cand(*rows):
    return pd.DataFrame([dict(zip(["source", "raw_name", "fein", "n"], r)) for r in rows])


def test_suggest_ignores_placeholder_fein():
    review = suggest(cand(("dol", "Amazon.com Services LLC", "123456789", "10"),
                          ("dol", "Acme Corporation", "12-3456789", "1")), TARGETS)
    assert review.proposed_employer_id.nunique() == 2


def test_suggest_shared_fein_needs_same_link_key():
    review = suggest(cand(("dol", "University of Maryland College Park", "52-6002033", "50"),
                          ("dol", "University of Maryland, Baltimore County", "52-6002033", "20"),
                          ("dol", "Towson University", "52-6002033", "5")), TARGETS)
    umd = review[review.raw_name.str.startswith("University")]
    assert umd.proposed_employer_id.nunique() == 1
    assert review[review.raw_name == "Towson University"].proposed_employer_id.item() == "towson_university"


def test_suggest_links_uscis_by_tax_id_last4_and_pads_zeros():
    review = suggest(cand(("dol", "Upstart Network, Inc.", "45-4660612", "133"),
                          ("uscis", "UPSTART NETWORK INC DBA UPSTART", "612", "37"),  # other spelling, lost leading zero
                          ("uscis", "UPSTART EDUCATION INC", "2239", "5")), TARGETS)  # other company, other tax ID
    up = review[review.proposed_employer_id == "upstart_network"]
    assert set(up.raw_name) == {"Upstart Network, Inc.", "UPSTART NETWORK INC DBA UPSTART"}
    assert up[up.source == "uscis"].fein.item() == "0612"
    assert up.group_n.iloc[0] == 133 and up.group_n_uscis.iloc[0] == 37 and up.n_names.iloc[0] == 2


def test_suggest_top_n_ranks_by_dol_count():
    review = suggest(cand(("dol", "Big Co", "11-1111112", "500"), ("dol", "Small Co", "11-1111113", "5"),
                          ("uscis", "HUGE USCIS ONLY", "9999", "9000")), TARGETS, top_n=1)
    assert set(review.raw_name) == {"Big Co"} and review["rank"].unique().tolist() == [1]


def test_link_key():
    from batch.crosswalk import link_key
    assert link_key("the university of michigan", {"university"}) == "university michigan"
    assert link_key("university of vermont health", {"university"}) == "university vermont"
    assert link_key("tata consultancy services", {"university"}) == "tata"
    assert link_key("ernst and young u s") == "ernst"


def test_suggest_common_first_word_needs_two_words():
    # 'advanced' starts 20+ DOL names, so a coincidental tax-ID last4 must not bridge AMD and a dental lab.
    filler = [("dol", f"Advanced Filler {i} Inc", f"10-00000{i:02d}", "1") for i in range(25)]
    review = suggest(cand(*filler,
                          ("dol", "Advanced Micro Devices, Inc.", "94-1692300", "1425"),
                          ("dol", "Advanced Dental Designs", "45-3992330", "1"),
                          ("uscis", "ADVANCED MICRO DEVICES INC", "2330", "1"),   # typo: dental lab's last4
                          ("uscis", "ADVANCED DENTAL DESIGNS", "2330", "1")), TARGETS)
    amd = review[review.raw_name.str.upper().str.startswith("ADVANCED MICRO")]
    assert amd.proposed_employer_id.nunique() == 1
    assert "Advanced Dental Designs" not in set(review[review.proposed_employer_id == amd.proposed_employer_id.iloc[0]].raw_name)


def test_suggest_reuses_manual_ids():
    m = manual(("lucidmotors", "Lucid Motors", "dol", "Lucid USA, Inc.", "", "", ""))
    review = suggest(cand(("dol", "Lucid USA, Inc.", "26-1618465", "1179")), TARGETS, manual=m)
    assert review.proposed_employer_id.item() == "lucidmotors" and review.in_manual.item()
