"""Generic topic / amount / date / top-N chat intent (heuristics only)."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from app.services.chatbot import (
    _apply_sort_and_top_n,
    _filter_rows_for_service_category_intent,
    _filter_rows_to_topic_or_category_evidence,
    _heuristic_filters,
    _heuristics_are_sufficient,
    _is_list_all_question,
    _is_pq_requirement_question,
    _judge_rows_against_requirements,
    _match_reasons_for_po,
    _party_filters_from_question,
    _po_satisfies_all_requirements,
    _relative_date_filters,
    _sanitize_filters,
    _top_n_and_sort,
    _topic_terms_from_question,
    question_to_filters,
)
from app.services.topic_vocab import (
    expand_topic_for_and,
    expand_topic_for_strict_search,
    expand_topic_token,
    is_strict_service_topic,
    normalize_topic_label,
    po_categories_conflict_with_service_intent,
)


def test_topics_any_siem_soar_edr() -> None:
    out = _topic_terms_from_question("Find POs related to SIEM, SOAR, EDR")
    topics = out.get("topics_any") or []
    assert "siem" in topics
    assert "soar" in topics
    assert "edr" in topics
    assert "topics_all" not in out
    expanded = expand_topic_token("edr")
    assert "endpoint detection" in expanded or "edr" in expanded


def test_topics_all_hardware_and_implementation() -> None:
    out = _topic_terms_from_question("POs for hardware and implementation")
    assert out.get("topics_all") == ["hardware", "implementation"]
    assert "topics_any" not in out


def test_topics_all_both_phrase() -> None:
    out = _topic_terms_from_question("shortlist both hardware and support")
    assert out.get("topics_all") == ["hardware", "support"]


def test_topics_all_hardware_supply_and_implementation_services() -> None:
    out = _topic_terms_from_question(
        "find POs containing both hardware supply and implementation services."
    )
    assert out.get("topics_all") == ["hardware", "implementation"]


def test_pq_requirement_uses_topics_all_not_or() -> None:
    q = (
        "Shortlist POs that meet the PQ requirement for supply, installation, "
        "commissioning and support of IT infrastructure."
    )
    assert _is_pq_requirement_question(q) is True
    out = _topic_terms_from_question(q)
    assert "topics_any" not in out
    all_topics = out.get("topics_all") or []
    assert "installation" in all_topics
    assert "commissioning" in all_topics
    assert "support" in all_topics
    assert "infrastructure" in all_topics
    assert out.get("_pipeline") == "understand_search_judge_answer"
    cleaned = _sanitize_filters({**out, "topics_any": ["support"]})
    assert "topics_any" not in cleaned
    assert cleaned.get("topics_all")


def test_product_list_stays_topics_any() -> None:
    out = _topic_terms_from_question("Find POs related to SIEM, SOAR, EDR")
    assert out.get("topics_any")
    assert "topics_all" not in out


def test_judge_rejects_supportedge_only_support() -> None:
    """OEM SupportEdge must not pass AND requirements for install+commission+support."""
    po = SimpleNamespace(
        po_number="5500028350",
        source_text=(
            "NETAPP AFF C60 STORAGE SSD NVMe "
            "SupportEdge Advisor 36 months 4hr Parts Replacement"
        ),
        terms_text="",
        extra_fields={},
        technology_maps=[],
        line_items=[
            SimpleNamespace(description="SupportEdge Advisor 36 months"),
            SimpleNamespace(description="SSD 61.4TB NVMe"),
        ],
        customer=None,
        vendor=None,
        grand_total=63600000,
        currency="INR",
        po_date=None,
    )
    reqs = ["installation", "commissioning", "support"]
    assert _po_satisfies_all_requirements(po, reqs) is False
    filters = {"topics_all": reqs}
    judged = _judge_rows_against_requirements([po], filters)
    assert judged == []
    assert filters.get("_judge_dropped") == 1


def test_judge_accepts_full_service_evidence() -> None:
    po = SimpleNamespace(
        po_number="FULL-SCOPE-1",
        source_text=(
            "Bill of supply and installation and commissioning. "
            "Technical support and AMC support for IT infrastructure."
        ),
        terms_text="installation and commissioning services",
        extra_fields={},
        technology_maps=[],
        line_items=[
            SimpleNamespace(
                description="Supply installation testing and commissioning of servers"
            ),
            SimpleNamespace(description="Technical support services 3 years"),
        ],
        customer=None,
        vendor=None,
        grand_total=1,
        currency="INR",
        po_date=None,
    )
    reqs = ["installation", "commissioning", "support"]
    assert _po_satisfies_all_requirements(po, reqs) is True


def test_normalize_and_strict_service_phrases() -> None:
    assert normalize_topic_label("hardware supply") == "hardware"
    assert normalize_topic_label("implementation services") == "implementation"
    assert is_strict_service_topic("implementation") is True
    assert is_strict_service_topic("hardware") is False
    phrases = expand_topic_for_and("implementation")
    assert "install" not in phrases
    assert "commission" not in phrases
    assert "implementation" not in phrases  # bare word hits legal/GST boilerplate
    assert all(" " in p or "&" in p for p in phrases)
    assert any("implementation service" in p or "supply and installation" in p for p in phrases)


def test_amount_minimum_50_lakh() -> None:
    filters = _heuristic_filters("POs with minimum PO value of 50 lakh")
    assert filters.get("min_total") == 5_000_000.0


def test_amount_greater_than_1_crore() -> None:
    filters = _heuristic_filters("greater than 1 crore in last five years")
    assert filters.get("min_total") == 10_000_000.0


def test_relative_date_last_five_years() -> None:
    today = date(2026, 12, 2)
    out = _relative_date_filters("completed in the last five years", today=today)
    assert out["date_from"] == "2021-12-02"
    assert out["date_to"] == "2026-12-02"


def test_heuristic_relative_date_and_amount() -> None:
    today_filters = _heuristic_filters("> 1 crore in last 5 years")
    assert today_filters.get("min_total") == 10_000_000.0
    assert today_filters.get("date_from")
    assert today_filters.get("date_to")


def test_top_n_and_sort_desc() -> None:
    out = _top_n_and_sort("top five POs above 50 lakh")
    assert out.get("top_n") == 5
    assert out.get("sort_by") == "grand_total"
    assert out.get("sort_dir") == "desc"


def test_heuristic_top_n_with_amount() -> None:
    filters = _heuristic_filters("shortlist the top 5 POs with minimum value of 50 lakh")
    assert filters.get("min_total") == 5_000_000.0
    assert filters.get("top_n") == 5
    assert filters.get("sort_by") == "grand_total"


def test_sort_only_list_ascending_net_value() -> None:
    q = "list of po in ascending order in terms of net value"
    assert _is_list_all_question(q) is True
    filters = _heuristic_filters(q)
    assert filters.get("sort_by") == "grand_total"
    assert filters.get("sort_dir") == "asc"
    # Must not invent junk free-text that would zero the search
    assert not filters.get("text") or "ascending" not in str(filters.get("text")).lower()


def test_sanitize_strips_sort_noise_from_text() -> None:
    cleaned = _sanitize_filters(
        {"min_total": 5_000_000, "text": "ascending shortlist net value", "top_n": 5}
    )
    assert cleaned.get("min_total") == 5_000_000
    assert cleaned.get("top_n") == 5
    assert "text" not in cleaned


def test_apply_sort_and_top_n_asc_nulls_last() -> None:
    rows = [
        SimpleNamespace(grand_total=30),
        SimpleNamespace(grand_total=None),
        SimpleNamespace(grand_total=10),
        SimpleNamespace(grand_total=20),
    ]
    out = _apply_sort_and_top_n(rows, {"sort_by": "grand_total", "sort_dir": "asc", "top_n": 2})
    assert [r.grand_total for r in out] == [10, 20]


def test_question_to_filters_sort_list_without_ollama(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.services.chatbot._ollama_filters",
        lambda question, llm: {},
    )

    class _Fake:
        def is_available(self) -> bool:
            return False

    filters = question_to_filters(
        "list of po in ascending order in terms of net value",
        llm=_Fake(),  # type: ignore[arg-type]
    )
    assert filters.get("sort_by") == "grand_total"
    assert filters.get("sort_dir") == "asc"
    assert "text" not in filters


def test_question_to_filters_topics_or(monkeypatch) -> None:
    called = {"n": 0}

    def _fake_ollama(question, llm):  # noqa: ANN001
        called["n"] += 1
        return {"topics_any": ["siem"], "intent_summary": "find SIEM POs"}

    monkeypatch.setattr("app.services.chatbot._ollama_filters", _fake_ollama)

    class _Fake:
        def is_available(self) -> bool:
            return True

    filters = question_to_filters(
        "POs related to supply of SIEM, SOAR or EDR",
        llm=_Fake(),  # type: ignore[arg-type]
    )
    topics = filters.get("topics_any") or []
    # Heuristics win for concrete topic lists
    assert "siem" in topics
    assert "soar" in topics
    assert "edr" in topics
    assert called["n"] == 1
    assert _heuristics_are_sufficient(filters) is True


def test_sanitize_drops_llm_party_placeholders() -> None:
    cleaned = _sanitize_filters(
        {
            "technology": "Storage",
            "topics_any": ["storage"],
            "customer": "buying organization",
            "vendor": "the supplier",
        }
    )
    assert cleaned.get("technology") == "Storage"
    assert cleaned.get("topics_any") == ["storage"]
    assert "customer" not in cleaned
    assert "vendor" not in cleaned


def test_servers_supply_not_promoted_to_topics_all(monkeypatch) -> None:
    """Ollama must not turn category OR (servers) into topics_all AND-of-one."""

    def _fake_ollama(question, llm):  # noqa: ANN001
        return {
            "topics_all": ["servers"],
            "intent_summary": "wrong AND",
        }

    monkeypatch.setattr("app.services.chatbot._ollama_filters", _fake_ollama)
    filters = question_to_filters(
        "Find all POs related to the supply of servers.",
        llm=object(),  # type: ignore[arg-type]
    )
    assert filters.get("technology") == "Servers"
    assert filters.get("topics_any") == ["servers"]
    assert "topics_all" not in filters


def test_storage_supply_merges_ollama(monkeypatch) -> None:
    called = {"n": 0}

    def _fake_ollama(question, llm):  # noqa: ANN001
        called["n"] += 1
        return {"text": "should-not-override-topics", "intent_summary": "storage supply"}

    monkeypatch.setattr("app.services.chatbot._ollama_filters", _fake_ollama)
    filters = question_to_filters(
        "Identify POs for the supply of storage systems.",
        llm=object(),  # type: ignore[arg-type]
    )
    assert filters.get("topics_any") == ["storage"]
    assert filters.get("technology") == "Storage"
    assert "storage" in str(filters.get("intent_summary") or "").lower()
    assert called["n"] == 1


def test_party_role_implemented_by_cache() -> None:
    out = _party_filters_from_question(
        "find POs containing both hardware supply and implementation services by cache"
    )
    assert out.get("vendor") == "CACHE"
    assert out.get("party_role") == "implementer"


def test_heuristic_includes_implementer_role() -> None:
    filters = _heuristic_filters(
        "find POs containing both hardware supply and implementation services by cache"
    )
    assert filters.get("topics_all") == ["hardware", "implementation"]
    assert filters.get("vendor") == "CACHE"
    assert filters.get("party_role") == "implementer"
    # Company name must never appear as a product topic
    bag = (filters.get("topics_any") or []) + (filters.get("topics_all") or [])
    assert "cache" not in bag
    assert "digitech" not in bag


def test_cache_digitech_not_topics() -> None:
    filters = _heuristic_filters(
        "Find hardware POs from Cache Digitech related to servers"
    )
    assert filters.get("vendor") == "CACHE"
    bag = [t.lower() for t in (filters.get("topics_any") or []) + (filters.get("topics_all") or [])]
    assert "cache" not in bag
    assert "digitech" not in bag
    assert filters.get("technology") == "Servers" or "servers" in bag


def test_subject_evidence_requires_virt_phrases_not_category_tag() -> None:
    from app.services.chatbot import _filter_rows_by_subject_evidence, _match_reasons_for_po

    tagged_only = SimpleNamespace(
        po_number="ALLETRA-ONLY",
        source_text="HPE Alletra Storage array supply and VAPT assessment",
        terms_text="",
        extra_fields={},
        technology_maps=[
            SimpleNamespace(category=SimpleNamespace(name="Storage")),
            SimpleNamespace(category=SimpleNamespace(name="Virtualization / HCI")),
        ],
        line_items=[SimpleNamespace(description="HPE Alletra 6010 Storage")],
    )
    virt_rack = SimpleNamespace(
        po_number="HPE-Virtual-Rack-1",
        source_text="HPE Virtual Rack hyperconverged private cloud nodes",
        terms_text="",
        extra_fields={},
        technology_maps=[
            SimpleNamespace(category=SimpleNamespace(name="Virtualization / HCI")),
        ],
        line_items=[SimpleNamespace(description="HPE Virtual Rack HCI node")],
    )
    filters = {
        "technology": "Virtualization / HCI",
        "topics_any": ["virtualization", "hci", "hyperconverged"],
    }
    kept = _filter_rows_by_subject_evidence([tagged_only, virt_rack], filters)
    assert [p.po_number for p in kept] == ["HPE-Virtual-Rack-1"]
    # Category tag alone must not produce hci/virtualization Matched-on
    assert _match_reasons_for_po(tagged_only, filters) == []


def test_evidence_filter_drops_unrelated_virt_padding() -> None:
    """Red Hat / storage must not stay in a virtualization shortlist without evidence."""
    from app.services.chatbot import _filter_rows_to_topic_or_category_evidence

    virt = SimpleNamespace(
        po_number="VIRT-1",
        source_text="HPE Virtual Rack hyperconverged infrastructure",
        terms_text="",
        extra_fields={},
        technology_maps=[
            SimpleNamespace(category=SimpleNamespace(name="Virtualization / HCI"))
        ],
        line_items=[SimpleNamespace(description="HPE Virtual Rack HCI node")],
    )
    redhat = SimpleNamespace(
        po_number="RHEL-1",
        source_text="Red Hat Enterprise Linux Server license subscription",
        terms_text="",
        extra_fields={},
        technology_maps=[SimpleNamespace(category=SimpleNamespace(name="Software"))],
        line_items=[SimpleNamespace(description="RHEL Server 2-socket")],
    )
    filters = {
        "technology": "Virtualization / HCI",
        "topics_any": ["virtualization", "hci", "hyperconverged"],
    }
    kept = _filter_rows_to_topic_or_category_evidence([virt, redhat], filters)
    assert [p.po_number for p in kept] == ["VIRT-1"]


def test_concept_paraphrases_not_fixed_faq_wording() -> None:
    """Same concepts in different wording must still map — not seeded Q&A."""
    assert _heuristic_filters("which POs are for server supply?").get("technology") == "Servers"
    assert _heuristic_filters("show me switch-related purchase orders").get("technology") == "Networking"
    assert _heuristic_filters("backup related POs").get("technology") == "Backup"
    assert "siem" in (_heuristic_filters("POs about SIEM or EDR").get("topics_any") or [])
    assert _heuristic_filters("storage system POs please").get("technology") == "Storage"
    valued = _heuristic_filters("IT infra POs over 1 crore in the last 5 years")
    assert valued.get("technology") == "Hardware"
    assert valued.get("min_total") == 10_000_000.0
    assert valued.get("date_from")


def test_manpower_annexure_not_a_match_reason() -> None:
    """NSE-style T&C '(Manpower Supply Contract.)' must not count as manpower evidence."""
    po = SimpleNamespace(
        po_number="PO2526NSCCLIT270",
        source_text=(
            "GPU Server PowerEdge R770 supply. "
            "Necessary documents. (Manpower Supply Contract.) "
            "Attendance Register and Wages Register."
        ),
        terms_text="Vendor personnel deployed (Manpower Supply Contract.)",
        extra_fields={},
        technology_maps=[
            SimpleNamespace(category=SimpleNamespace(name="Servers")),
            SimpleNamespace(category=SimpleNamespace(name="GPU / AI Accelerators")),
        ],
        line_items=[
            SimpleNamespace(description="Dell PowerEdge R770 GPU Server"),
            SimpleNamespace(description="SupportEdge Advisor 36 months"),
        ],
        customer=None,
        vendor=None,
        grand_total=1,
        currency="INR",
        po_date=None,
    )
    assert _match_reasons_for_po(po, {"topics_any": ["manpower", "support"]}) == []
    assert po_categories_conflict_with_service_intent(
        ["Servers", "GPU / AI Accelerators"]
    )
    filtered = _filter_rows_for_service_category_intent(
        [po],
        {"technology": "IT Services", "topics_any": ["manpower", "support"]},
    )
    assert filtered == []


def test_real_manpower_line_item_keeps_po() -> None:
    po = SimpleNamespace(
        po_number="MP-1",
        source_text="IT manpower supply for operations",
        terms_text="",
        extra_fields={},
        technology_maps=[SimpleNamespace(category=SimpleNamespace(name="IT Services"))],
        line_items=[
            SimpleNamespace(description="IT manpower supply - 5 onsite engineers"),
            SimpleNamespace(description="Technical support services 12 months"),
        ],
        customer=None,
        vendor=None,
        grand_total=1,
        currency="INR",
        po_date=None,
    )
    hits = _match_reasons_for_po(po, {"topics_any": ["manpower", "support"]})
    assert "manpower" in hits or "support" in hits
    kept = _filter_rows_for_service_category_intent(
        [po],
        {"technology": "IT Services", "topics_any": ["manpower", "support"]},
    )
    assert kept == [po]
    phrases = expand_topic_for_strict_search("manpower")
    assert "manpower" in phrases
    assert "manpower supply" in phrases


def test_it_services_category_alone_not_enough_for_manpower() -> None:
    """Blank Matched-on rows that only have IT Services tag must be dropped."""
    tagged_only = SimpleNamespace(
        po_number="SVC-TAG-ONLY",
        source_text="Various professional services",
        terms_text="",
        extra_fields={},
        technology_maps=[SimpleNamespace(category=SimpleNamespace(name="IT Services"))],
        line_items=[SimpleNamespace(description="Dell ProSupport Plus 3 Years")],
        customer=None,
        vendor=None,
        grand_total=1,
        currency="INR",
        po_date=None,
    )
    filters = {"technology": "IT Services", "topics_any": ["manpower", "support"]}
    assert _filter_rows_for_service_category_intent([tagged_only], filters) == []
    assert _filter_rows_to_topic_or_category_evidence([tagged_only], filters) == []


def test_standard_fifteen_question_intents() -> None:
    cases = [
        ("Find all POs related to the supply of servers.", "Servers", "topics_any", "servers"),
        ("Find all POs related to the supply of network switch.", "Networking", "topics_any", "switch"),
        ("Find all POs related to the supply of Backup.", "Backup", "topics_any", "backup"),
        ("Find all POs related to the supply of IT Infrastructure.", "Hardware", "topics_any", "infrastructure"),
        ("Find all POs related to the supply of SIEM, SOAR, EDR, XDR, DLP", "Security", "topics_any", "siem"),
        ("Identify POs for the supply of storage systems.", "Storage", "topics_any", "storage"),
        (
            "Find POs for network infrastructure, including switches, routers and firewalls.",
            "Networking",
            "topics_any",
            "firewall",
        ),
        (
            "Find POs related to cloud infrastructure and cloud migration services.",
            "Cloud Infrastructure",
            "topics_any",
            "cloud",
        ),
        (
            "Find POs for IT infrastructure managed services.",
            "IT Services",
            "topics_any",
            "managed",
        ),
        (
            "Identify POs related to IT manpower or infrastructure support services.",
            "IT Services",
            "topics_any",
            "manpower",
        ),
        (
            "Find POs containing both hardware supply and implementation services.",
            None,
            "topics_all",
            "hardware",
        ),
        (
            "Find POs related to virtualization, hyperconverged infrastructure or private cloud.",
            "Virtualization / HCI",
            "topics_any",
            "virtualization",
        ),
    ]
    for q, tech, mode, must in cases:
        f = _heuristic_filters(q)
        if tech:
            assert f.get("technology") == tech, q
        topics = f.get(mode) or []
        assert must in topics, (q, f)
        if mode == "topics_all":
            assert "topics_any" not in f
            assert "implementation" in topics

    top = _heuristic_filters(
        "Shortlist the top five POs that meet the minimum PO value of ₹50 lakh."
    )
    assert top.get("top_n") == 5
    assert top.get("min_total") == 5_000_000.0
    assert top.get("sort_by") == "grand_total"

    valued = _heuristic_filters(
        "Find POs for IT infrastructure supply with a value greater than ₹1 crore, "
        "completed within the last five years."
    )
    assert valued.get("technology") == "Hardware"
    assert valued.get("min_total") == 10_000_000.0
    assert valued.get("date_from")
    assert valued.get("date_to")

    pq = _heuristic_filters(
        "Shortlist POs that meet the PQ requirement for supply, installation, "
        "commissioning and support of IT infrastructure."
    )
    assert "topics_any" not in pq
    all_t = pq.get("topics_all") or []
    assert "installation" in all_t and "commissioning" in all_t and "support" in all_t
    assert pq.get("technology") is None  # PQ must not collapse to a single category
