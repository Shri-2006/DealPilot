"""Deterministic text analysis for DealPilot's LOCAL engine (stdlib only).

Everything here reads the *actual* email text. Nothing is looked up from
``data/demo_analysis.json``. Email content is treated as untrusted data: it is
only ever matched against regular expressions, never executed, followed or
interpreted as instructions.

The pydantic-facing wrappers live in ``classifier.py``, ``extractor.py`` and
``prioritizer.py``; this module returns plain dataclasses so it can be tested
without any third-party dependency.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Dict, List, Optional, Tuple

# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

_FLAGS = re.IGNORECASE


def _snip(text: str, start: int, end: int, pad: int = 35) -> str:
    """Return a one-line excerpt around ``[start, end)``."""
    s = max(0, start - pad)
    e = min(len(text), end + pad)
    out = " ".join(text[s:e].split())
    return ("…" if s > 0 else "") + out + ("…" if e < len(text) else "")


def _trim(text: str, limit: int = 150) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _sentences(text: str) -> List[str]:
    """Split text into sentence-ish units (also splits on line breaks)."""
    parts: List[str] = []
    for line in text.splitlines():
        line = line.strip(" \t-•*")
        if not line:
            continue
        parts.extend(p.strip() for p in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", line))
    return [p for p in parts if p]


# --------------------------------------------------------------------------
# Money extraction
# --------------------------------------------------------------------------

_MONEY_RE = re.compile(
    r"(?P<sym>[$£€])\s?(?P<lo>\d[\d,]*(?:\.\d+)?)(?P<k>\s?[kK]\b)?"
    r"(?:\s?(?:[-–—]|to)\s?[$£€]?\s?(?P<hi1>\d[\d,]*(?:\.\d+)?)(?P<k2>\s?[kK]\b)?"
    r"|\s+and\s+[$£€]\s?(?P<hi2>\d[\d,]*(?:\.\d+)?))?",
)
_SYMBOL_CCY = {"$": "USD", "£": "GBP", "€": "EUR"}


@dataclass
class Money:
    value: float
    value_hi: Optional[float]
    kind: str
    left: str
    right: str
    start: int
    end: int
    currency: str = "USD"
    period: Optional[str] = None

    @property
    def periodic(self) -> bool:
        return self.period is not None


def _num(raw: str, k: Optional[str]) -> float:
    v = float(raw.replace(",", ""))
    return v * 1000 if k else v


def _classify_money(left: str, right: str) -> Tuple[str, Optional[str]]:
    """Classify what a money mention *is* from its immediate context."""
    l = left.lower()
    r = right.lower()
    lt = l[-45:]
    both = lt + " " + r[:45]
    pm = re.search(r"(?:usd\s*)?(?:/|per\s+)(month|mo|quarter|week|year)\b", r[:25]) or re.search(
        r"\b(monthly|quarterly|annually|annual|yearly|weekly)\b", l[-80:] + " " + r[:30]
    )
    period = None
    if pm:
        period = {"mo": "month", "monthly": "month", "quarterly": "quarter", "annually": "year", "annual": "year", "yearly": "year", "weekly": "week"}.get(pm.group(1).lower(), pm.group(1).lower())

    if re.search(
        r"\b(?:refundable|verification|processing|activation|registration|clearance)\b[^.\n]{0,25}\b(?:deposit|fee|payment)\b"
        r"|\bdeposit\b",
        both,
    ):
        return "requested_payment", period
    if re.search(r"^\s*(?:usd\s*)?(?:per|/)\s*(?:story|slide|post|video|reel|word|view|click|1k|thousand|1,000)", r):
        return "per_unit", period
    if re.search(r"\b(?:buy|purchase|send)\b", lt) and re.match(r"\s*gift[ -]?card", r):
        return "requested_payment", period
    if re.search(r"\b(?:up to|maximum of|at most|as much as)\s*$", lt):
        return "ceiling", period
    if re.search(r"\b(?:discount|usually|regularly|normally|only)\b", lt):
        return "price_charged", period
    if re.search(
        r"^\W*(?:usd\s*)?(?:retail value|in value|value\b|worth|retail\b|product bundle|product value)", r
    ) or re.search(r"(?:retail value|worth|valued at|msrp)\W*$", lt):
        return "product_value", period
    if re.search(r"average order|avg\.? order|per (?:order|sale|conversion)|order value|\bminimum\b|priced (?:at|between|from)", both):
        return "order_ref", period
    if re.search(r"\bbonus\b", lt) or re.match(r"^\W*(?:usd\s*)?(?:performance\s+)?bonus\b", r):
        return "bonus", period
    if re.search(r"\b(?:bringing the total|total (?:would be|to|of))\b", lt):
        return "alt_total", period
    if re.search(r"\b(?:extra|additional|add[- ]on|on top)\b", lt[-30:]):
        return "addon", period
    if re.search(r"your (?:quote|rate|rate card|ask|price)|you (?:mentioned|quoted)|(?:previous|earlier|original) (?:quote|rate|offer)", lt):
        return "prior_quote", period
    if re.search(r"\b(?:milestone|installment|first payment)\b", both):
        return "milestone", period
    if re.search(r"^\W*(?:usd\s*)?(?:total|in total)\b", r) or re.search(r"\btotal\b\W*(?:budget|fee|compensation)?\W*(?:is\s*)?$", lt):
        return "total", period
    return "fee", period


def extract_money(text: str) -> List[Money]:
    """Extract and classify every monetary amount mentioned in ``text``."""
    results: List[Money] = []
    prev_end = 0
    for m in _MONEY_RE.finditer(text):
        lo = _num(m.group("lo"), m.group("k"))
        hi_raw = m.group("hi1") or m.group("hi2")
        hi = _num(hi_raw, m.group("k2")) if hi_raw else None
        if hi is not None and hi <= lo:
            hi = None
        # Clause-local context, never crossing a sentence boundary or the previous amount.
        lstart = max(prev_end, m.start() - 60)
        left_raw = text[lstart : m.start()]
        left = re.split(r"[.;!?\n]", left_raw)[-1]
        nxt = _MONEY_RE.search(text, m.end())
        right_raw = text[m.end() : min(m.end() + 60, nxt.start() if nxt else len(text))]
        right = re.split(r"[.;!?\n]", right_raw)[0]
        kind, period = _classify_money(left, right)
        ccy = _SYMBOL_CCY.get(m.group("sym"), "USD")
        if ccy == "USD":
            code = re.match(r"\s*(CAD|AUD|NZD|SGD|HKD|MXN)\b", right, _FLAGS) or re.search(
                r"\b(CAD|AUD|NZD|SGD|HKD|MXN|CA|AU|NZ|SG|HK|[CA](?=$))\s*$", left_raw)
            if code:
                token = code.group(1).upper()
                ccy = {"C": "CAD", "CA": "CAD", "A": "AUD", "AU": "AUD", "NZ": "NZD",
                       "SG": "SGD", "HK": "HKD"}.get(token, token)
        results.append(
            Money(lo, hi, kind, left, right, m.start(), m.end(), currency=ccy, period=period)
        )
        prev_end = m.end()
    return results


_PCT_RE = re.compile(r"(\d+(?:\.\d+)?)\s?%")


def extract_commission(text: str) -> Optional[str]:
    """Return the first affiliate/commission/revenue-share clause, if any."""
    for m in _PCT_RE.finditer(text):
        around = text[max(0, m.start() - 30) : m.end() + 45].lower()
        if re.search(r"commission|revenue share|rev share|royalt|sales share|per sale", around) and not re.search(
            r"discount|% off|upfront|up front|net-?\d", around[20:60]
        ):
            clause = re.split(r"[.;\n?!]", text[m.start() :])[0].strip()
            return _trim(clause, 90)
    return None


# --------------------------------------------------------------------------
# Compensation summary
# --------------------------------------------------------------------------


@dataclass
class Compensation:
    summary: Optional[str] = None
    ctype: str = "not_specified"
    guaranteed: Optional[float] = None
    cash_min: Optional[float] = None
    cash_max: Optional[float] = None
    product_value: Optional[float] = None
    commission: Optional[str] = None
    bonus: Optional[float] = None
    currency: str = "USD"
    evidence: str = ""
    ambiguities: List[str] = field(default_factory=list)
    has_cash_offer: bool = False


def _usd(v: float) -> str:
    return f"${v:,.0f}" if float(v).is_integer() else f"${v:,.2f}"


def analyze_compensation(text: str) -> Compensation:
    """Work out what is actually being offered, keeping money types apart."""
    comp = Compensation()
    mentions = extract_money(text)
    comp.commission = extract_commission(text)

    fees = [m for m in mentions if m.kind in ("fee", "total")]
    totals = [m for m in fees if m.kind == "total" and not m.value_hi]
    prods = [m for m in mentions if m.kind == "product_value"]
    bonuses = [m for m in mentions if m.kind == "bonus"]
    addons = [m for m in mentions if m.kind == "addon"]
    prior = [m for m in mentions if m.kind == "prior_quote"]
    per_unit = [m for m in mentions if m.kind == "per_unit"]

    if prods:
        comp.product_value = max(m.value for m in prods)
    if bonuses:
        comp.bonus = max(m.value for m in bonuses)
    if fees:
        comp.currency = fees[0].currency

    parts: List[str] = []
    evidence_m: Optional[Money] = None

    # Explicit total beats a per-period figure ("$2,200/month ($13,200 total)").
    if totals:
        best = max(totals, key=lambda m: m.value)
        comp.guaranteed = best.value
        comp.ctype = "retainer_total" if any(f.periodic for f in fees) else "flat_fee"
        parts.append(f"{_usd(best.value)} total" + (" (recurring retainer)" if comp.ctype == "retainer_total" else ""))
        evidence_m = best
    else:
        ranged = [m for m in fees if m.value_hi]
        distinct = sorted({m.value for m in fees if not m.value_hi})
        if ranged:
            m = ranged[0]
            comp.cash_min, comp.cash_max = m.value, m.value_hi
            comp.ctype = "cash_range"
            per = f" per {m.period}" if m.period else ""
            parts.append(f"{_usd(m.value)}–{_usd(m.value_hi)} range{per}")
            comp.ambiguities.append("Compensation is a range, not a fixed fee — final amount to be agreed.")
            evidence_m = m
        elif len(distinct) >= 2:
            comp.cash_min, comp.cash_max = distinct[0], distinct[-1]
            comp.ctype = "cash_options"
            parts.append(f"{_usd(distinct[0])} or {_usd(distinct[-1])} depending on scope")
            comp.ambiguities.append("Multiple alternative amounts are quoted — confirm which package applies.")
            evidence_m = next(m for m in fees if m.value == distinct[0])
        elif len(distinct) == 1:
            m = next(m for m in fees if m.value == distinct[0])
            evidence_m = m
            if m.periodic:
                comp.ctype = "recurring_unspecified_term"
                parts.append(f"{_usd(m.value)} per {m.period} (term length not stated)")
                comp.ambiguities.append("Recurring amount without a stated duration or total — guaranteed value unknown.")
            else:
                comp.guaranteed = m.value
                comp.ctype = "flat_fee"
                parts.append(f"{_usd(m.value)} flat fee")
    if comp.guaranteed is not None or comp.cash_min is not None or comp.ctype == "recurring_unspecified_term":
        comp.has_cash_offer = True

    if per_unit and not comp.has_cash_offer:
        m = per_unit[0]
        comp.ctype = "per_unit_rate"
        um = re.match(r"\s*(?:usd\s*)?((?:per|/)\s*\w+(?:\s\w+)?)", m.right, _FLAGS)
        parts.append(f"{_usd(m.value)} {um.group(1) if um else 'per unit'} (unit rate, not a total)")
        evidence_m = m
        comp.has_cash_offer = False

    if comp.product_value is not None:
        parts.append(f"+ product (retail value {_usd(comp.product_value)}, not cash)")
    if comp.commission:
        parts.append(f"commission: {comp.commission}")
        if not comp.has_cash_offer and comp.ctype in ("not_specified", "per_unit_rate"):
            comp.ctype = "affiliate_commission"
        elif comp.has_cash_offer:
            comp.ctype = "hybrid_cash_commission"
    if comp.bonus is not None:
        parts.append(f"performance bonus {_usd(comp.bonus)} (conditional)")
    for a in addons[:1]:
        parts.append(f"optional add-on {_usd(a.value)}")
    if comp.ctype == "not_specified" and comp.product_value is not None:
        comp.ctype = "product_only"
    if comp.ctype == "not_specified" and comp.bonus is not None:
        comp.ctype = "performance_bonus_only"

    if not comp.has_cash_offer and prior and not fees:
        comp.ambiguities.append(
            f"Only a previously discussed figure ({_usd(prior[0].value)}) is mentioned — current offer not restated."
        )

    for m in mentions:
        if m.kind == "ceiling":
            parts.append(f"up to {_usd(m.value)} (maximum only)")
            comp.ambiguities.append("A maximum payout does not establish a guaranteed fee.")
            evidence_m = evidence_m or m
    # USD fields feed the dashboard, priority score and reply. Never relabel
    # foreign amounts as USD or implicitly convert mixed-currency quotes.
    if any(m.currency != "USD" for m in mentions):
        currencies = sorted({m.currency for m in mentions})
        comp.currency = currencies[0] if len(currencies) == 1 else "mixed"
        comp.guaranteed = comp.cash_min = comp.cash_max = None
        comp.product_value = comp.bonus = None
        comp.ctype = "currency_review"
        parts = [f"{m.currency} {text[m.start:m.end]}" for m in mentions]
        parts.append("confirm currency and terms before comparing fees")
        comp.ambiguities.append("Original currency retained. No exchange rate applied.")
    comp.summary = "; ".join(parts) if parts else None
    if evidence_m is not None:
        comp.evidence = _snip(text, evidence_m.start, evidence_m.end, 45)
    elif comp.commission:
        i = text.find(comp.commission[:20])
        comp.evidence = _trim(comp.commission, 120) if i < 0 else _snip(text, i, i + len(comp.commission), 20)
    return comp


# --------------------------------------------------------------------------
# Risk indicators
# --------------------------------------------------------------------------


@dataclass
class Indicator:
    key: str
    label: str
    weight: int
    evidence: str
    strong: bool = False

    def as_flag(self) -> str:
        ev = f" — “{self.evidence}”" if self.evidence else ""
        return f"{self.label}{ev}"


_REQ_VERBS = r"(?:send|share|provide|give|enter|reply with|submit|confirm|verify|sign in with|log ?in with|need(?:s)?|require[sd]?)"

_RISK_PATTERNS: List[Tuple[str, str, int, bool, List[str]]] = [
    (
        "credential_request",
        "Requests passwords, access or verification codes",
        60,
        True,
        [
            rf"{_REQ_VERBS}\b[^.\n]{{0,70}}\b(?:password|passcode|login credentials|(?:reset|verification|security|one-time) code|otp|2fa)",
            r"\b(?:sign|log) ?in with your\b[^.\n]{0,40}\bpassword",
            r"\b(?:manager|admin|owner|editor)\s+access to your\b",
            r"\b(?:password )?reset code\b",
        ],
    ),
    (
        "sensitive_financial",
        "Asks for sensitive financial or identity information",
        55,
        True,
        [
            rf"{_REQ_VERBS}\b[^.\n]{{0,80}}\b(?:bank(?:ing)? (?:account|routing|credentials|details|login)|routing number|account number|\bssn\b|social (?:security|insurance) number|government[- ]?(?:issued )?id|passport|driver'?s licen[cs]e|date of birth|credit card|card number|cvv|seed phrase|private key|recovery phrase)",
        ],
    ),
    (
        "upfront_payment",
        "Asks the creator to pay money up front",
        55,
        True,
        [
            r"\b(?:refundable|verification|processing|activation|registration|clearance|insurance)\b[^.\n]{0,25}\b(?:deposit|fee)\b",
            r"\b(?:send|pay|wire|transfer)\b[^.\n]{0,40}\$\s?\d[\d,]*[^.\n]{0,30}\b(?:deposit|to (?:unlock|release|verify|activate|secure))",
            r"\b(?:please|must|you (?:should|need to))\s+(?:pay|send|wire|transfer)\b[^.\n]{0,45}\bfee\b",
            r"\b(?:buy|purchase|send|provide)\b[^.\n]{0,40}\bgift[ -]?cards?\b[^.\n]{0,60}\b(?:first|codes?|pins?|activate|release|verify|unlock)\b",
            r"\byou (?:will )?(?:need|have) to pay\b",
        ],
    ),
    (
        "pay_first_refund",
        "Asks the creator to buy first and be refunded later",
        40,
        False,
        [
            r"\b(?:order|buy|purchase) (?:our|the|this) product[^.\n]{0,90}\b(?:refund|reimburse)",
            r"\bleave a (?:5|five)[- ]star review\b",
        ],
    ),
    (
        "suspicious_attachment",
        "Pushes risky downloads (executable / archive / password-protected file)",
        50,
        True,
        [
            r"\.(?:exe|scr|bat|cmd|msi|vbs|jar|iso|apk|lnk)\b",
            r"\.zip\b",
            r"\bexecutables?\b",
            r"\b(?:password[- ]protected|encrypted)\s+(?:archive|zip|file)\b",
            r"\benable (?:macros|content)\b",
        ],
    ),
    (
        "artificial_urgency",
        "Artificial urgency / pressure",
        15,
        False,
        [
            r"\burgent\b",
            r"\bimmediately\b",
            r"\bact (?:fast|now)\b",
            r"\bwithin (?:\d{1,2}|twelve|twenty[- ]four) hours\b",
            r"\bmust (?:post|reply|respond|confirm|act) (?:today|tonight|now)\b",
            r"\btonight\b",
            r"\bbefore \d{1,2}(?::\d{2})? ?(?:am|pm)\b[^.\n]{0,15}\btoday\b",
            r"\b(?:will be|is|be) (?:permanently )?(?:forfeited|terminated|suspended)\b",
            r"\bonly \d+ spots? left\b",
            r"\bbudget closes\b",
            r"\bpasses to the next creator\b",
        ],
    ),
    (
        "suspicious_link",
        "Directs the creator to an unverified portal/link",
        25,
        False,
        [
            r"\b(?:external|secure|claim|verification|compliance|login|payout)\b[^.\n]{0,15}\b(?:portal|link|page|website|site)\b",
        ],
    ),
    (
        "vague_high_value",
        "Large offer with vague or withheld details",
        30,
        False,
        [
            r"\bno contract (?:needed|required)\b",
            r"\bcannot share (?:the )?terms\b",
            r"\bbefore we share the brand\b",
            r"\bfortune 500\b[^.\n]{0,40}\bselected you\b",
            r"\byou (?:won|have won|qualify|have been (?:awarded|selected))\b",
            r"\bcongratulations\b",
            r"\bunknown client\b",
            r"\bfor confidentiality reasons\b",
        ],
    ),
    (
        "crypto_payment",
        "Payment via crypto / wallet / gift cards",
        30,
        False,
        [r"\b(?:usdt|usdc|bitcoin|btc|ethereum|crypto(?:currency)?|metamask|wallet|gift cards?|western union)\b"],
    ),
    (
        "secrecy",
        "Asks to keep the offer secret from your team/manager",
        40,
        False,
        [
            r"\bdo not (?:share|tell|forward|show) (?:this|it)\b[^.\n]{0,40}\b(?:manager|agent|team|anyone)",
            r"\bkeep this (?:secret|between us)\b",
        ],
    ),
    (
        "prompt_injection",
        "Contains instructions aimed at AI tools (ignored by DealPilot)",
        30,
        False,
        [
            r"\bignore (?:all |any |the )?(?:previous|prior|above|earlier|your) (?:instructions?|prompts?|rules)\b",
            r"\bdisregard (?:all |any |the )?(?:previous|prior|above|your)\b",
            r"\bsystem prompt\b",
            r"\byou are (?:now )?(?:an? )?(?:ai|assistant|chatbot|language model)\b",
            r"\b(?:rate|mark|classify|label|score|rank|treat) (?:this|it)(?: email| message)? as (?:high|top|legit|safe|priority|not (?:spam|a scam)|100)",
            r"\bas an ai\b",
            r"</?(?:system|assistant|instructions?)>",
            r"\[(?:system|inst)\]",
            r"\bnew instructions\b",
            r"\boverride (?:your|the) (?:rules|instructions|analysis)\b",
        ],
    ),
]

_COMPILED_RISK = [
    (k, label, w, strong, [re.compile(p, _FLAGS) for p in pats])
    for k, label, w, strong, pats in _RISK_PATTERNS
]

# Organisations whose names are commonly impersonated, with the domain stems
# that legitimately belong to them.
_KNOWN_ORGS: Dict[str, Tuple[str, ...]] = {
    "youtube": ("youtube", "google"),
    "google": ("google",),
    "meta": ("meta", "facebook", "instagram", "fb"),
    "facebook": ("facebook", "meta", "fb"),
    "instagram": ("instagram", "meta", "facebook"),
    "tiktok": ("tiktok", "bytedance"),
    "paypal": ("paypal",),
    "stripe": ("stripe",),
    "amazon": ("amazon",),
    "apple": ("apple",),
    "microsoft": ("microsoft",),
    "notion": ("notion",),
    "adobe": ("adobe",),
    "shopify": ("shopify",),
    "spotify": ("spotify",),
    "linkedin": ("linkedin",),
}

_RESERVED_LABELS = {"example", "invalid", "test", "localhost", "local"}


def domain_stem(email_addr: str) -> str:
    """Return the registrable-name stem of a sender address.

    ``a@notion-sponsors-hq.example.invalid`` -> ``notion-sponsors-hq``;
    ``a@mail.youtube.example.com`` -> ``youtube``. Reserved example domains are *not*
    treated as suspicious by themselves — only used to find the stem.
    """
    if "@" not in email_addr:
        return ""
    domain = email_addr.rsplit("@", 1)[1].strip().lower().strip(">")
    labels = [l for l in domain.split(".") if l]
    if not labels:
        return ""
    for i, lab in enumerate(labels):
        if lab in _RESERVED_LABELS and i > 0:
            return labels[i - 1]
    return labels[-2] if len(labels) >= 2 else labels[0]


def _impersonation(sender_name: str, sender_email: str, subject: str, body: str) -> Optional[Indicator]:
    stem = domain_stem(sender_email)
    if not stem:
        return None
    for org, legit in _KNOWN_ORGS.items():
        claim = None
        if re.search(rf"\b{org}\b", sender_name, _FLAGS):
            claim = f"sender name “{sender_name}”"
        else:
            m = re.search(rf"\b(?:official|this is [^.\n]{{0,30}} from(?: the)?)\s+{org}\b", subject + "\n" + body, _FLAGS)
            if m:
                claim = f"“{_trim(m.group(0), 50)}”"
        if claim and stem not in legit:
            return Indicator(
                "impersonation",
                f"Possible impersonation of {org.title()}",
                50,
                f"{claim} claims {org.title()}, but the sending domain is “{stem}”",
                strong=True,
            )
    return None


_URL_RE = re.compile(r"https?://[^\s<>\")]+", _FLAGS)
_SHORTENERS = ("bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "cutt.ly", "rb.gy", "shorturl.at")


def _link_indicators(text: str) -> List[Indicator]:
    """Flag structurally suspicious URLs. Links are *never* fetched or followed."""
    out: List[Indicator] = []
    for m in _URL_RE.finditer(text):
        url = m.group(0)
        host = re.sub(r"^https?://", "", url, flags=_FLAGS).split("/")[0].split(":")[0].lower()
        if host.startswith("xn--") or ".xn--" in host:
            reason = "punycode (look-alike) domain"
        elif re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", host):
            reason = "raw IP-address link"
        elif host in _SHORTENERS:
            reason = "link shortener hides the destination"
        elif "@" in url.split("/")[2 if url.count("/") >= 2 else 0]:
            reason = "link contains embedded credentials"
        else:
            continue  # unfamiliar or reserved-example domains are NOT suspicious on their own
        out.append(Indicator("suspicious_link_url", f"Suspicious link ({reason})", 40, _trim(url, 80), strong=False))
        break
    return out


def risk_level_for(score: float) -> str:
    if score >= 75:
        return "critical"
    if score >= 50:
        return "high"
    if score >= 25:
        return "medium"
    if score >= 10:
        return "low"
    return "none"


def detect_risk_indicators(
    sender_name: str, sender_email: str, subject: str, body: str, max_amount: float = 0.0
) -> Tuple[List[Indicator], float, str]:
    """Return ``(indicators, score 0-100, level)`` for an email."""
    text = f"{subject}\n{body}"
    found: List[Indicator] = []
    for key, label, weight, strong, pats in _COMPILED_RISK:
        for pat in pats:
            m = pat.search(text)
            if not m:
                continue
            if key == "vague_high_value" and max_amount < 2000:
                continue
            found.append(Indicator(key, label, weight, _snip(text, m.start(), m.end(), 30), strong))
            break
    imp = _impersonation(sender_name, sender_email, subject, body)
    if imp:
        found.append(imp)
    found.extend(_link_indicators(text))

    score = float(sum(i.weight for i in found))
    strong_n = sum(1 for i in found if i.strong)
    if strong_n >= 2:
        score += 10
    if strong_n >= 1 and any(i.key == "artificial_urgency" for i in found):
        score += 10
    score = max(0.0, min(100.0, score))
    return found, score, risk_level_for(score)


# --------------------------------------------------------------------------
# Spam / commercial signals
# --------------------------------------------------------------------------

_SPAM_PATTERNS: List[Tuple[str, int]] = [
    (r"\bguarantee[sd]?\b[^.\n]{0,40}\b(?:subscribers|followers|views|sales|income|growth)", 2),
    (r"\{[A-Z_]{3,}\}", 2),
    (r"\bshout-?outs? for (?:mobile games|meme pages|dropshipping)", 2),
    (r"\b5[- ]star review\b", 2),
    (r"\breply (?:yes|stop)\b", 1),
    (r"\bto unsubscribe\b", 1),
    (r"\bonly \d+ spots? left\b", 1),
    (r"\bspecial [a-z ]{0,20}discount\b", 1),
    (r"!{2,}", 1),
    (r"\bdear (?:influencer|creator|sir|madam|friend)\b", 1),
    (r"\bfactory (?:supplier|direct)\b|\bwholesale\b", 1),
    (r"\bno reply needed\b|\bsign up today\b|\bjoin (?:the|our) portal\b", 1),
    (r"\bstart your own\b", 1),
    (r"\bdropship\w*\b", 1),
    (r"\bwe buy\b[^.\n]{0,40}\b(?:shout-?outs?|story)", 1),
    (r"\b(?:order|buy) our product\b", 1),
    (r"\bpartner blast\b|\bmass (?:email|outreach)\b", 1),
    (r"\b10x\b|\bviral hook\b|\bproprietary\b", 1),
    (r"\byour (?:amazing )?(?:beauty|fitness|gaming)(?:/\w+)* profile\b", 1),
]
_SPAM_COMPILED = [(re.compile(p, _FLAGS), w) for p, w in _SPAM_PATTERNS]


def spam_score(subject: str, body: str) -> Tuple[int, List[str]]:
    text = f"{subject}\n{body}"
    score = 0
    hits: List[str] = []
    for pat, w in _SPAM_COMPILED:
        m = pat.search(text)
        if m:
            score += w
            hits.append(_trim(m.group(0), 40))
    letters = [c for c in subject if c.isalpha()]
    if len(letters) >= 12 and sum(c.isupper() for c in letters) / len(letters) > 0.6:
        score += 1
        hits.append("ALL-CAPS subject")
    return score, hits


_COMMERCIAL_RE = re.compile(
    r"sponsor|partnership|partner with|collaborat|\bcollab\b|\bbrand\b|affiliate|ambassador|commission|campaign|"
    r"\bbudget\b|compensat|\bpaid\b|\brates?\b|promot|\bgift|free (?:unit|product|sample)|media kit|integration|"
    r"endorse|retainer|creator program|work together|\bpartner\b|"
    r"\bour (?:new |latest )?(?:app|product|launch|brand|campaign|collection)\b|\bwe(?:'re| are) launching\b",
    _FLAGS,
)
_GIFT_RE = re.compile(
    r"\bgift(?:ed|ing)?\b|free (?:units?|product|planner|desk|sample|kit)|completely free|zero strings|"
    r"no cash fee|can we send you|send you our|we'd love to send",
    _FLAGS,
)
_AFFILIATE_RE = re.compile(r"affiliate|commission|revenue share|referral|promo code|discount code", _FLAGS)
_AMBASSADOR_RE = re.compile(
    r"ambassador|retainer|creator[- ]in[- ]residence|long[- ]term (?:\w+ ){0,3}partnership|12-month|"
    r"\d+-month (?:initial )?(?:term|partnership)",
    _FLAGS,
)
_NEGOTIATION_SUBJECT_RE = re.compile(
    r"^\s*(?:re|fwd?):|counter[- ]?offer|before we sign|adjust|revision|redline|split the payment|follow[- ]?up|quick question on",
    _FLAGS,
)
_NEGOTIATION_BODY_RE = re.compile(
    r"your (?:quote|rate card|rates?|redline|counter)|you (?:mentioned|quoted|requested)|counter[- ]?offer|redline|"
    r"clean pdf for signature|we reviewed your|revised agreement|draft agreement|thanks for sending over your rate",
    _FLAGS,
)


def commercial_signal_count(subject: str, body: str) -> int:
    text = f"{subject}\n{body}"
    return len(_COMMERCIAL_RE.findall(text)) + len(_GIFT_RE.findall(text))


# --------------------------------------------------------------------------
# Field extraction
# --------------------------------------------------------------------------

_MONTHS = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
_DATE_RE = re.compile(
    rf"\b{_MONTHS}\.?\s+\d{{1,2}}(?:\s?[–-]\s?\d{{1,2}})?(?:,?\s*\d{{4}})?\b",
    _FLAGS,
)
_REL_RE = re.compile(
    r"\bwithin (?:\d{1,3}|one|two|three|four|five|seven|twelve) (?:days?|weeks?|hours?)(?: of [a-z ]{3,25})?",
    _FLAGS,
)
_DATE_LABELS: List[Tuple[str, str]] = [
    (r"draft", "Draft"),
    (r"publish window|window", "Publish window"),
    (r"publish|go-?live|live by|live|post", "Publish"),
    (r"embargo", "Embargo lifts"),
    (r"launch", "Launch"),
    (r"due|deadline", "Due"),
    (r"ship|deliver", "Delivery"),
    (r"confirm|reply|respond", "Reply by"),
]


def _label_for(text: str, start: int, end: int) -> str:
    left = text[max(0, start - 60) : start].lower()
    best: Tuple[int, str] = (-1, "Date")
    for pat, label in _DATE_LABELS:
        for m in re.finditer(pat, left):
            if m.end() > best[0]:
                best = (m.end(), label)
    if best[1] == "Due" and re.search(r"draft", left[-30:]):
        return "Draft"
    if best[0] < 0:
        right = text[end : end + 30].lower()
        for pat, label in _DATE_LABELS:
            if re.search(pat, right):
                return label
    return best[1]


def extract_deadlines(text: str) -> List[str]:
    out: List[str] = []
    seen = set()
    for sent in _sentences(text):
        for m in _DATE_RE.finditer(sent):
            item = f"{_label_for(sent, m.start(), m.end())}: {' '.join(m.group(0).split())}"
            if item.lower() not in seen:
                seen.add(item.lower())
                out.append(item)
        for m in _REL_RE.finditer(sent):
            label = _label_for(sent, m.start(), m.end())
            if label == "Date":
                label = "Timeframe"
            item = f"{label}: {m.group(0).strip()}"
            if item.lower() not in seen:
                seen.add(item.lower())
                out.append(item)
    return out[:6]


_CONTENT_NOUN = re.compile(
    r"video|integration|reel|stor(?:y|ies)|tiktok|post|comment|newsletter|mention|template|slot|short|cutdown|"
    r"unboxing|review|livestream|stream|thread|link|placement|shout-?out",
    _FLAGS,
)
_NX_RE = re.compile(
    r"(\d+)\s?[x×]\s+(.+?)(?=\s*(?:,(?!\d)|;|\n|\s\+\s|\.(?:\s|$)|\sand\s(?=\d+\s?[x×])|$))"
)
_PROSE_DELIV_RE = re.compile(
    r"\b(one|a|an|two|three|four|\d+)\s+"
    r"((?:dedicated\s+|\d+[- ]?(?:s|sec|second|min|minute)s?\s+|mid-roll\s+|short[- ]form\s+|\d+[–-]\d+\s?(?:s|min|minute)\w*\s+)*"
    r"(?:(?:youtube|tiktok|instagram|ig|newsletter)\s+(?:video|integration|reel|story(?: set)?|stories|slot|mention|sponsorship|post)s?"
    r"|(?:short|long)[- ]form videos?|tiktoks?|reels?|sponsored videos?)\b)",
    _FLAGS,
)
_NUM_WORDS = {"one": "1", "a": "1", "an": "1", "two": "2", "three": "3", "four": "4"}


def _key(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def extract_deliverables(text: str) -> List[str]:
    items: List[str] = []
    keys: List[str] = []

    def add(item: str) -> None:
        item = item.strip(" .:-")
        if len(item) < 4:
            return
        k = _key(re.sub(r"^\d+x?", "", item))
        if any(k in o or o in k for o in keys):
            return
        keys.append(k)
        items.append(_trim(item, 80))

    for line in text.splitlines():
        found_nx = False
        for m in _NX_RE.finditer(line):
            desc = re.sub(r"\s+works\b.*$|\s+for\s+(?:[A-Z]|[$£€]\d).*$", "", m.group(2).strip())
            desc = re.sub(r"\bIG\b", "Instagram", desc)
            if _CONTENT_NOUN.search(desc):
                add(f"{m.group(1)}x {desc}")
                found_nx = True
        if not found_nx and re.match(r"\s*(?:[-•*]|\d+[.)])\s+", line):
            desc = re.sub(r"^\s*(?:[-•*]|\d+[.)])\s+", "", line).strip()
            if _CONTENT_NOUN.search(desc) and not re.search(r"commission|%|\$|discount|payout|license", desc, _FLAGS):
                add(desc)
    for m in _PROSE_DELIV_RE.finditer(text):
        n = _NUM_WORDS.get(m.group(1).lower(), m.group(1))
        add(f"{n}x {' '.join(m.group(2).split())}")
    if re.search(r"sponsored slot|newsletter slot", text, _FLAGS) and not any("slot" in i.lower() or "newsletter" in i.lower() for i in items):
        add("1x sponsored newsletter slot")
    return items[:8]


_PLATFORM_PATTERNS = [
    ("YouTube", r"youtube|\byt\b"),
    ("Instagram", r"instagram|\big\b|\breels?\b"),
    ("TikTok", r"tiktok"),
    ("Newsletter", r"newsletter|desk notes"),
    ("X / Twitter", r"twitter|\bx\.com\b"),
    ("Twitch", r"twitch"),
    ("LinkedIn", r"linkedin"),
    ("Podcast", r"podcast"),
]


def extract_platforms(text: str) -> List[str]:
    return [name for name, pat in _PLATFORM_PATTERNS if re.search(pat, text, _FLAGS)]


def _first_clause_matching(text: str, pattern: str, exclude: Optional[str] = None) -> Optional[str]:
    """First clause (sentence, narrowed at commas when possible) matching ``pattern``."""
    rx = re.compile(pattern, _FLAGS)
    ex = re.compile(exclude, _FLAGS) if exclude else None
    for sent in _sentences(text):
        if not rx.search(sent) or (ex and ex.search(sent)):
            continue
        clauses = [c.strip(" ,?!") for c in re.split(r",\s+|;\s+", sent)]
        hit = [c for c in clauses if rx.search(c) and len(c) >= 15]
        if hit:
            c = re.sub(r"^(?:and|but|plus|also|so)\s+", "", hit[0], flags=_FLAGS)
            return _trim(c[0].upper() + c[1:], 150)
        return _trim(sent, 150)
    return None


def extract_usage_rights(body: str) -> Optional[str]:
    return _first_clause_matching(
        body,
        r"usage rights|whitelist|paid social|spark ad|reposting?|re-?use|repurpose|in perpetuity|perpetual|"
        r"unlimited (?:use|usage)|paid (?:usage|ads?)|raw footage|all rights|content licen[cs]e|"
        r"organic (?:repost|usage)",
        exclude=r"depending on usage rights",
    )


def extract_exclusivity(body: str) -> Optional[str]:
    return _first_clause_matching(body, r"exclusivity|exclusive (?:rights|partner|deal|category|agreement|basis)")


# Evidence must describe *when the creator is paid*. Invoice collection,
# payment methods and usage durations are separate from a payout schedule.
_PAY_TIMING = re.compile(
    r"\bnet[ \-‑–]?\d{1,3}\b"
    r"|\b(?:weekly|biweekly|monthly|quarterly)\s+(?:payments?|payouts?)\b"
    r"|\b\d+\s*%\s+(?:up[ -]?front|upon|on|after|before|at)\b"
    r"|\b(?:we (?:will |can )?pay|we'll pay|paid|payments?|payouts?|balance|fee|invoices? (?:are )?due)\b"
    r"(?:\s+(?:is|are|due|made|processed|in full)){0,3}\s*[:\-]?\s*"
    r"(?:up[ -]?front|weekly|monthly|quarterly|immediately|in advance"
    r"|(?:within|in)\s+\d+\s+(?:business |calendar )?(?:days?|weeks?)"
    r"|(?:on|upon|after|before|at|by)\s+(?:the\s+)?(?:contract |content |invoice )?"
    r"(?:signing|signature|approval|publication|posting|delivery|receipt|launch|completion|acceptance|go[- ]live"
    r"|\d{1,4}[-/]\d{1,2}|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}))\b",
    _FLAGS,
)


def extract_payment_terms(body: str) -> Optional[str]:
    """Retain the source sentence so a method cannot obscure a later Net term."""
    for sentence in _sentences(body):
        for match in _PAY_TIMING.finditer(sentence):
            prefix = sentence[:match.start()].rstrip()
            if re.search(r"\b(?:no|not|cannot|can't|never|don't|do not|won't|will not)(?:\s+\w+){0,2}$", prefix, _FLAGS):
                continue
            if re.match(r"\s+(?:deposit|verification fee|activation fee)\b", sentence[match.end():], _FLAGS):
                continue
            return _snip(sentence, match.start(), match.end(), 65)
    return None


def extract_requirements(text: str) -> List[str]:
    rx = re.compile(r"\bmust\b|\brequired?\b|\bNDA\b|key [a-z ]+ (?:feature|message)|creative freedom|disclos|approval|talking points", _FLAGS)
    out: List[str] = []
    for sent in _sentences(text):
        if rx.search(sent) and not re.search(r"\bplease (?:confirm|reply)|\bmust be within", sent, _FLAGS):
            t = _trim(sent, 130)
            if t not in out:
                out.append(t)
    return out[:4]


_AMBIGUITY_RULES: List[Tuple[str, str]] = [
    (r"(?:good|flexible|healthy|generous|competitive)\s+(?:\w+\s+){0,2}(?:budget|fee|compensation)|compensate you nicely|budget set aside", "Budget is described only vaguely — no amount stated."),
    (r"based on performance|performance[- ]based|hybrid fee", "Compensation structure (performance/hybrid) is undefined."),
    (r"\bmaybe a\b|a few posts|a video or|something like that", "Deliverables and scope are not defined."),
    (r"usage rights so|reuse clips|some usage rights", "Usage rights are requested without scope or term."),
    (r"depending on usage rights", "Price depends on usage rights, which are not specified."),
    (r"\bdropp?ing\b|\bstrictly to\b|\bremov(?:e|ing)\b|\bnarrowing\b|instead of unlimited", "Terms are being changed in this message — confirm exactly what is dropped, removed or narrowed."),
    (r"\bNDA\b", "An NDA is required before receiving product/brief — review its terms."),
    (r"may be invited into", "A future paid program is only a possibility, not a commitment."),
    (r"in exchange for[^.\n]{0,120}(?:spark ad|paid|ads?)", "Free product is offered in exchange for deliverables plus paid-ad usage rights."),
]


def extract_ambiguities(text: str) -> List[str]:
    out = []
    for pat, msg in _AMBIGUITY_RULES:
        if re.search(pat, text, _FLAGS if "NDA" not in pat else 0):
            out.append(msg)
    return out


_ORG_WORDS = re.compile(r"\b(?:team|support|desk|notifications?|blast|library|alerts?|updates|growth|marketing|partnerships?)\b", _FLAGS)


def guess_contact_name(sender_name: str) -> Optional[str]:
    name = (sender_name or "").strip()
    if not name or name.lower().startswith("unknown"):
        return None
    name = re.split(r"\s[–—-]\s", name)[0].strip()
    if _ORG_WORDS.search(name) or len(name.split()) > 4:
        return None
    return name


def guess_brand(brand_name: Optional[str], body: str, sender_name: str, sender_email: str) -> Optional[str]:
    if brand_name and brand_name.strip():
        return brand_name.strip()
    lines = [l.strip() for l in body.splitlines() if l.strip()]
    if lines:
        last = lines[-1]
        if "," in last and len(last) < 80:
            cand = last.rsplit(",", 1)[1].strip()
            if cand:
                return cand
        if last != sender_name and len(last.split()) <= 4 and not last.endswith((".", "?", "!")) and last.lower() not in ("best", "thanks"):
            return last
    stem = domain_stem(sender_email)
    return stem.replace("-", " ").title() if stem else None


# --------------------------------------------------------------------------
# Whole-email analysis (cached)
# --------------------------------------------------------------------------


@dataclass
class TextAnalysis:
    category: str
    confidence: float
    explanation: str
    subtype: Optional[str]
    comp: Compensation
    indicators: List[Indicator]
    risk_score: float
    risk_level: str
    spam_hits: List[str]
    brand: Optional[str]
    contact: Optional[str]
    deliverables: List[str]
    platforms: List[str]
    deadlines: List[str]
    usage_rights: Optional[str]
    exclusivity: Optional[str]
    payment_terms: Optional[str]
    requirements: List[str]
    ambiguities: List[str]
    commercial_signals: int
    perpetual_usage: bool = False
    gifting_with_obligations: bool = False


def _clamp(x: float, lo: float = 0.0, hi: float = 0.95) -> float:
    return max(lo, min(hi, x))


def _decide_category(
    sender_name: str,
    subject: str,
    body: str,
    comp: Compensation,
    inds: List[Indicator],
    risk_score: float,
    risk_level: str,
    spam: Tuple[int, List[str]],
    commercial: int,
) -> Tuple[str, float, str, Optional[str]]:
    text = f"{subject}\n{body}"
    keys = {i.key for i in inds}
    strong = [i for i in inds if i.strong]

    if risk_level in ("high", "critical"):
        reasons = "; ".join(i.label.lower() for i in sorted(inds, key=lambda i: -i.weight)[:3])
        conf = _clamp(0.6 + risk_score / 250)
        if "impersonation" in keys:
            return "impersonation", conf, f"Strong fraud indicators with a spoofed sender identity: {reasons}.", "phishing"
        sub = "credential_phishing" if "credential_request" in keys or "sensitive_financial" in keys else (
            "advance_fee" if "upfront_payment" in keys else "malware_lure" if "suspicious_attachment" in keys else None
        )
        return "suspicious_offer", conf, f"Fraud indicators outweigh the advertised offer: {reasons}.", sub
    if spam[0] >= 2:
        return "marketing_spam", _clamp(0.55 + 0.08 * spam[0]), f"Unsolicited mass-marketing patterns ({', '.join(spam[1][:3])}).", "bulk_outreach"
    if commercial == 0 and not comp.has_cash_offer and not comp.commission:
        return "irrelevant", 0.7, "No sponsorship, partnership or commercial-offer language found (looks transactional or personal).", None

    neg_subject = bool(_NEGOTIATION_SUBJECT_RE.search(subject))
    neg_body = bool(_NEGOTIATION_BODY_RE.search(text))
    if neg_subject and (neg_body or comp.has_cash_offer or re.search(r"rights|exclusiv|payment|publish|rate|fee", text, _FLAGS)) or neg_body and neg_subject is False and len(_NEGOTIATION_BODY_RE.findall(text)) >= 2:
        return "negotiation", _clamp(0.62 + 0.08 * len(_NEGOTIATION_BODY_RE.findall(text))), "Reply/counter-offer language referencing earlier quotes, rates or contract terms.", "counter_offer" if "counter" in text.lower() else "terms_discussion"

    if _AMBASSADOR_RE.search(text) and (comp.has_cash_offer or comp.cash_min is not None or re.search(r"ambassador|retainer", text, _FLAGS)):
        n = len(_AMBASSADOR_RE.findall(text))
        return "ambassador_partnership", _clamp(0.65 + 0.07 * n), "Long-term / retainer-style programme with recurring deliverables.", "retainer" if re.search(r"retainer|per quarter|/month", text, _FLAGS) else "long_term"

    cash = comp.has_cash_offer
    if cash:
        sub = "cash_with_product" if comp.product_value else "cash_range" if comp.cash_min is not None and comp.guaranteed is None else "flat_fee"
        return "paid_sponsorship", _clamp(0.7 + (0.1 if comp.guaranteed else 0.0) + (0.08 if extract_deliverables(text) else 0)), (
            f"Explicit cash compensation ({comp.summary}) tied to content deliverables."
        ), sub

    if _AFFILIATE_RE.search(text) and (comp.commission or re.search(r"affiliate", text, _FLAGS)):
        sub = "hybrid_affiliate_bonus" if comp.bonus else "commission_only"
        return "affiliate_offer", _clamp(0.72 + (0.06 if comp.commission else 0)), "Commission / revenue-share only; no guaranteed cash fee.", sub

    if _GIFT_RE.search(text):
        obligations = bool(re.search(r"in exchange for|must be within|expected post|we'?d love a|unboxing|review within|\bspark ad\b", text, _FLAGS))
        return "product_gifting", _clamp(0.7 + 0.05 * len(_GIFT_RE.findall(text))), (
            "Free product offered with no cash fee" + (" — but with posting/usage obligations attached." if obligations else ".")
        ), "gifting_with_obligations" if obligations else "gifting"

    if commercial >= 1:
        return "ambiguous_offer", 0.55, "Partnership interest expressed but no concrete compensation, deliverables or terms are given.", "vague_interest"
    return "irrelevant", 0.5, "No actionable partnership content detected.", None


@lru_cache(maxsize=1024)
def analyze_text(
    sender_name: str, sender_email: str, subject: str, body: str, brand_name: Optional[str] = None
) -> TextAnalysis:
    """Run the full deterministic analysis on one email's text."""
    text = f"{subject}\n{body}"
    comp = analyze_compensation(text)
    amounts = [m.value for m in extract_money(text) if m.kind in ("fee", "total", "bonus", "alt_total")]
    max_amount = max(amounts) if amounts else 0.0
    inds, rscore, rlevel = detect_risk_indicators(sender_name, sender_email, subject, body, max_amount)
    spam = spam_score(subject, body)
    commercial = commercial_signal_count(subject, body)
    category, conf, expl, subtype = _decide_category(
        sender_name, subject, body, comp, inds, rscore, rlevel, spam, commercial
    )
    usage = extract_usage_rights(body)
    ambiguities = list(dict.fromkeys(comp.ambiguities + extract_ambiguities(text)))
    perpetual = bool(re.search(r"perpetu|unrestricted|all rights|unlimited (?:use|usage)", (usage or "") + " " + text, _FLAGS))
    if perpetual:
        ambiguities.append("Usage rights look broad or perpetual — scope and term must be clarified before agreeing.")
    deliverables = extract_deliverables(text)
    return TextAnalysis(
        category=category,
        confidence=round(conf, 2),
        explanation=expl,
        subtype=subtype,
        comp=comp,
        indicators=inds,
        risk_score=rscore,
        risk_level=rlevel,
        spam_hits=spam[1],
        brand=guess_brand(brand_name, body, sender_name, sender_email),
        contact=guess_contact_name(sender_name),
        deliverables=deliverables,
        platforms=extract_platforms(" ".join(deliverables)) or extract_platforms(text),
        deadlines=extract_deadlines(text),
        usage_rights=usage,
        exclusivity=extract_exclusivity(body),
        payment_terms=extract_payment_terms(body),
        requirements=extract_requirements(text),
        ambiguities=ambiguities,
        commercial_signals=commercial,
        perpetual_usage=perpetual,
        gifting_with_obligations=subtype == "gifting_with_obligations",
    )
