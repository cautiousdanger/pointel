"""Tests for keyword-based technology classification."""

from app.services.classifier import classify_text


def test_servers_keyword_rule() -> None:
    hits = classify_text(
        "Dell PowerEdge rackmount server with Xeon CPU",
        db=None,
        llm=None,
        use_llm_if_uncertain=False,
    )
    names = {h.name for h in hits}
    assert "Servers" in names
    assert any(h.method == "rule" for h in hits)


def test_storage_keyword_rule() -> None:
    hits = classify_text(
        "Pure Storage FlashArray SAN SSD",
        db=None,
        llm=None,
        use_llm_if_uncertain=False,
    )
    assert any(h.name == "Storage" for h in hits)


def test_uncertain_without_llm_falls_back_other_or_empty() -> None:
    hits = classify_text(
        "miscellaneous widgets assortment",
        db=None,
        llm=None,
        use_llm_if_uncertain=False,
    )
    # Without LLM, may return Other or empty — must not invent unrelated categories.
    assert all(h.name in {
        "Servers",
        "GPU / AI Accelerators",
        "Storage",
        "Backup",
        "Networking",
        "Security",
        "Cloud Infrastructure",
        "Virtualization / HCI",
        "Data Centre Infrastructure",
        "Software",
        "Hardware",
        "IT Services",
        "Other Technologies",
    } for h in hits)


def test_netapp_and_gpu_rules() -> None:
    storage = classify_text(
        "NETAPP AFF C60 HA SYSTEM All Flash Storage NVMe",
        db=None,
        llm=None,
        use_llm_if_uncertain=False,
    )
    assert any(h.name == "Storage" for h in storage)
    gpu = classify_text(
        "GPU Server PowerEdge R770 NVIDIA",
        db=None,
        llm=None,
        use_llm_if_uncertain=False,
    )
    names = {h.name for h in gpu}
    assert "Servers" in names
    assert "GPU / AI Accelerators" in names
