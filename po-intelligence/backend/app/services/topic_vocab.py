"""Extensible topic aliases for generic PO chat search (not FAQ / not hardcoded questions)."""

from __future__ import annotations

import re

from app.services.constants import DEFAULT_TECH_CATEGORY_KEYWORDS

# Seed: category keyword lists (search expansions, not canned answers).
TOPIC_ALIASES: dict[str, list[str]] = {
    # From default tech categories
    "server": list(DEFAULT_TECH_CATEGORY_KEYWORDS.get("Servers", [])),
    "servers": list(DEFAULT_TECH_CATEGORY_KEYWORDS.get("Servers", [])),
    "storage": list(DEFAULT_TECH_CATEGORY_KEYWORDS.get("Storage", []))
    + ["netapp", "alletra", "flash", "all flash"],
    "backup": list(DEFAULT_TECH_CATEGORY_KEYWORDS.get("Backup", [])),
    "network": list(DEFAULT_TECH_CATEGORY_KEYWORDS.get("Networking", [])),
    "networking": list(DEFAULT_TECH_CATEGORY_KEYWORDS.get("Networking", [])),
    "switch": ["switch", "switches", "network switch", "ethernet switch"],
    "router": ["router", "routers"],
    "firewall": ["firewall", "firewalls", "ngfw", "load balancer", "loadbalancer"],
    "security": list(DEFAULT_TECH_CATEGORY_KEYWORDS.get("Security", []))
    + ["edr", "xdr", "dlp", "soar", "siem", "endpoint"],
    "siem": ["siem", "security information", "event management"],
    "soar": ["soar", "orchestration", "automated response"],
    "edr": ["edr", "endpoint detection", "endpoint response"],
    "xdr": ["xdr", "extended detection"],
    "dlp": ["dlp", "data loss prevention"],
    "cloud": list(DEFAULT_TECH_CATEGORY_KEYWORDS.get("Cloud Infrastructure", []))
    + ["cloudability", "migration", "cloud migration", "hybrid cloud"],
    "migration": ["migration", "cloud migration", "migrate"],
    "hardware": list(DEFAULT_TECH_CATEGORY_KEYWORDS.get("Hardware", [])),
    "software": list(DEFAULT_TECH_CATEGORY_KEYWORDS.get("Software", [])),
    "gpu": list(DEFAULT_TECH_CATEGORY_KEYWORDS.get("GPU / AI Accelerators", [])),
    "virtualization": list(DEFAULT_TECH_CATEGORY_KEYWORDS.get("Virtualization / HCI", [])),
    "hci": list(DEFAULT_TECH_CATEGORY_KEYWORDS.get("Virtualization / HCI", [])),
    "infrastructure": [
        "infrastructure",
        "it infrastructure",
        "infra",
        "data centre",
        "data center",
        "rack",
    ],
    "managed": ["managed service", "managed services", "msp"],
    "manpower": ["manpower", "resource", "engineer", "support staff", "onsite support"],
    # Broad OR expansions (single-topic search). AND/strict uses STRICT_SERVICE_PHRASES.
    "support": ["support", "amc", "maintenance", "warranty", "sla"],
    "implementation": ["implementation", "install", "installation", "commissioning", "commission"],
    "installation": ["installation", "install", "commissioning", "commission", "implementation"],
    "commissioning": ["commissioning", "commission", "installation", "implementation"],
    "virtualization": [
        "virtualization",
        "virtualisation",
        "vmware",
        "hyper-v",
        "hypervisor",
        "hci",
        "hyperconverged",
        "private cloud",
        "virtual rack",
    ],
    "hci": ["hci", "hyperconverged", "hyper-converged", "private cloud"],
    "hyperconverged": ["hyperconverged", "hci", "hyper-converged"],
    "private cloud": ["private cloud", "hci", "virtualization", "iaas"],
}

# AND queries: these topics must hit multi-word service phrases on line items —
# not bare "install" / "support" buried in PDF T&Cs.
STRICT_SERVICE_TOPICS = frozenset(
    {
        "implementation",
        "installation",
        "commissioning",
        "support",
        "service",
        "services",
        "managed",
        "manpower",
    }
)

STRICT_SERVICE_PHRASES: dict[str, list[str]] = {
    "implementation": [
        "implementation service",
        "implementation services",
        "implementation & commissioning",
        "implementation and commissioning",
        "implementation and installation",
        "one-time implementation",
        "onetime implementation",
        "providing implementation",
        "installation and commissioning",
        "installation & commissioning",
        "install and commission",
        "deployment service",
        "deployment services",
        "professional service",
        "professional services",
        "system integration",
        "integration service",
        "integration services",
        "onsite implementation",
        "on-site implementation",
        "configuration and implementation",
        "supply and installation",
        "supply & installation",
        "supply, installation",
        "supply installation testing",
        "supply installation testing and commissioning",
        "supply and implementation",
        "hardware and implementation",
        "installation commissioning",
        "technical installation",
        "installation services",
        "installation service",
    ],
    "installation": [
        "installation and commissioning",
        "installation & commissioning",
        "installation service",
        "installation services",
        "supply and installation",
        "supply & installation",
        "supply, installation",
        "supply installation testing",
        "supply installation testing and commissioning",
        "install and commission",
        "onsite installation",
        "on-site installation",
        "technical installation",
        "implementation and installation",
        "one-time implementation and installation",
    ],
    "commissioning": [
        "installation and commissioning",
        "installation & commissioning",
        "implementation and commissioning",
        "implementation & commissioning",
        "commissioning service",
        "commissioning services",
        "testing and commissioning",
        "supply installation testing and commissioning",
    ],
    "support": [
        # Infrastructure / manpower support — NOT OEM warranty packs.
        # (ProSupport / SupportEdge / "technical support" alone are excluded here;
        # PQ AND-path still accepts broader phrases via installation/commissioning bundles.)
        "infrastructure support",
        "support services",
        "support service",
        "onsite support",
        "on-site support",
        "managed support",
        "manpower support",
        "it support services",
        "technical support services",
        "facility support",
        "operations support",
    ],
    "service": [
        "implementation service",
        "implementation services",
        "professional service",
        "professional services",
        "managed service",
        "managed services",
        "installation service",
        "installation services",
    ],
    "services": [
        "implementation service",
        "implementation services",
        "professional service",
        "professional services",
        "managed service",
        "managed services",
        "installation service",
        "installation services",
    ],
    "managed": ["managed service", "managed services", "msp"],
    "manpower": [
        # Prefer multi-word; bare "manpower" only via expand_topic_for_strict_search (lines/cats).
        "manpower supply",
        "manpower deployment",
        "it manpower",
        "resource deployment",
        "onsite engineer",
        "on-site engineer",
        "support staff",
        "onsite support",
        "on-site support",
        "manpower services",
        "manpower service",
    ],
}


# Product / hardware categories that must not win a manpower / IT-services shortlist
# when the PO has no IT Services classification and no line-item service evidence.
CONFLICTING_PRODUCT_CATEGORIES = frozenset(
    {
        "servers",
        "gpu / ai accelerators",
        "storage",
        "backup",
        "networking",
        "hardware",
        "data centre infrastructure",
        "software",
    }
)

_TOPIC_FLUFF = re.compile(
    r"(?i)\s+(supply|supplies|services?|systems?|type|types|related|containing)\s*$"
)

_CANON_ALIASES = {
    "services": "implementation",
    "service": "implementation",
    "supply": "hardware",
    "supplies": "hardware",
}


def normalize_topic_label(token: str) -> str:
    """Canonicalize 'hardware supply' → 'hardware', 'implementation services' → 'implementation'."""
    raw = (token or "").strip().lower()
    if not raw:
        return ""
    raw = _TOPIC_FLUFF.sub("", raw).strip()
    raw = _CANON_ALIASES.get(raw, raw)
    if raw in TOPIC_ALIASES or raw in STRICT_SERVICE_TOPICS:
        return raw
    # Prefer a known key contained as a whole word
    for key in (
        "implementation",
        "installation",
        "commissioning",
        "hardware",
        "software",
        "support",
        "storage",
        "server",
        "servers",
        "network",
        "networking",
        "security",
        "firewall",
        "cloud",
        "managed",
        "manpower",
        "virtualization",
        "hci",
    ):
        if re.search(rf"\b{re.escape(key)}\b", raw):
            return key
    return raw


def is_strict_service_topic(token: str) -> bool:
    """True when AND-matching must use line-item service phrases only."""
    return normalize_topic_label(token) in STRICT_SERVICE_TOPICS


def expand_topic_token(token: str) -> list[str]:
    """Return unique search strings for a user topic token (token itself first)."""
    raw = (token or "").strip().lower()
    if not raw:
        return []
    out: list[str] = [raw]
    for alias in TOPIC_ALIASES.get(raw, []):
        a = str(alias).strip().lower()
        if a and a not in out:
            out.append(a)
    # Also expand if token is a substring key match (e.g. "network switch")
    for key, aliases in TOPIC_ALIASES.items():
        if key in raw or raw in key:
            for alias in aliases:
                a = str(alias).strip().lower()
                if a and a not in out:
                    out.append(a)
    return out


def expand_topic_for_and(token: str) -> list[str]:
    """Tokens used for topics_all: multi-word service phrases (never bare install/support)."""
    canon = normalize_topic_label(token)
    if not canon:
        return []
    if is_strict_service_topic(canon):
        phrases = list(STRICT_SERVICE_PHRASES.get(canon, []))
        # Keep user multi-word label when present (e.g. "implementation services")
        raw = (token or "").strip().lower()
        if " " in raw and len(raw) >= 8:
            phrases.insert(0, raw)
        seen: set[str] = set()
        out: list[str] = []
        weak = {
            "install",
            "commission",
            "support",
            "service",
            "services",
            "manpower",  # alone hits NSE "(Manpower Supply Contract.)" T&C annexures
            "implementation",  # alone hits GST/legal boilerplate
            "installation",  # alone hits "improper installation" T&Cs
            "commissioning",
        }
        for p in phrases:
            s = str(p).strip().lower()
            # Require multi-word (or known compound) evidence for service-side AND
            if not s or s in weak or (" " not in s and "&" not in s and "/" not in s):
                continue
            if s not in seen:
                seen.add(s)
                out.append(s)
        return out
    return expand_topic_token(canon)


def expand_topic_for_strict_search(token: str) -> list[str]:
    """Service-topic tokens for line-item / category search (never full PDF T&C dump).

    Multi-word phrases first. Bare ``manpower`` is allowed only here because callers
    must match against line items + category labels — not source/terms annexures.
    Bare ``support`` is never allowed (hits SupportEdge / warranty noise).
    """
    canon = normalize_topic_label(token)
    if not canon:
        return []
    out = list(expand_topic_for_and(canon))
    if canon == "manpower" and "manpower" not in out:
        out.insert(0, "manpower")
    if not out and is_strict_service_topic(canon):
        # Last resort: managed / msp style single compounds already multi-checked above
        for a in TOPIC_ALIASES.get(canon, []):
            s = str(a).strip().lower()
            if s and (" " in s or s in {"msp", "amc"}):
                out.append(s)
    seen: set[str] = set()
    uniq: list[str] = []
    for s in out:
        if s and s not in seen:
            seen.add(s)
            uniq.append(s)
    return uniq


def po_categories_conflict_with_service_intent(category_names: list[str]) -> bool:
    """True when PO looks like product/hardware supply without an IT Services tag."""
    cats = {str(c).strip().lower() for c in category_names if c}
    if not cats:
        return False
    if any("it services" in c or c == "it services" for c in cats):
        return False
    return bool(cats & CONFLICTING_PRODUCT_CATEGORIES)


def expand_topics(topics: list[str]) -> list[str]:
    """Flatten topic list into expanded unique tokens (preserve order)."""
    seen: set[str] = set()
    out: list[str] = []
    for t in topics:
        for e in expand_topic_token(t):
            if e not in seen:
                seen.add(e)
                out.append(e)
    return out


def implementer_evidence_phrases() -> list[str]:
    """Multi-word phrases that support 'implemented by X' evidence in PO text."""
    return list(STRICT_SERVICE_PHRASES.get("implementation", []))
