"""Legacy usage-accounting helpers with fixed 1:1 traffic billing.

Inbound attribution is retained for audit context only. Historical multiplier settings
are retired; runtime billing never reads a multiplier table or applies weighting.
"""
import json
import math
from dataclasses import dataclass, field

GB = 1024 ** 3
# Hold reasons (stable identifiers used in logs and tests).
HOLD_NO_INBOUND = "no_inbound"
HOLD_INVALID_INBOUND = "invalid_inbound"
HOLD_UNKNOWN_INBOUND = "unknown_inbound"
HOLD_INVALID_MULTIPLIER = "invalid_stored_multiplier"
HOLD_AMBIGUOUS = "ambiguous_multi_inbound"



def _as_inbound_id(v):
    """Strict inbound id parsing. Returns a positive int or None (never guesses)."""
    if isinstance(v, bool) or v is None:
        return None
    try:
        if isinstance(v, float) and not v.is_integer():
            return None
        i = int(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return i if i > 0 else None


def candidate_inbounds(remote_ibs, stored_json, stored_primary):
    """Return ``(ids, had_invalid)``: the inbound ids a client really belongs to.

    Priority is the live 3x-ui view (``remote_ibs``), then the multi-inbound list saved
    with the client (``clients.inbounds``), then the legacy primary ``clients.inbound``.
    The primary field is *not* used on its own when better information exists.
    """
    def clean(seq):
        ids, bad = [], False
        for v in seq or []:
            i = _as_inbound_id(v)
            if i is None:
                bad = True
            elif i not in ids:
                ids.append(i)
        return ids, bad

    ids, bad = clean(remote_ibs)
    if ids:
        return ids, bad
    stored = []
    if stored_json:
        try:
            parsed = json.loads(stored_json) if isinstance(stored_json, str) else stored_json
            stored = parsed if isinstance(parsed, list) else [parsed]
        except (ValueError, TypeError):
            bad = True
    ids2, bad2 = clean(stored)
    if ids2:
        return ids2, bad or bad2
    ids3, bad3 = clean([stored_primary] if stored_primary not in (None, "") else [])
    return ids3, bad or bad2 or bad3


@dataclass
class Resolution:
    ok: bool
    inbound_id: int = 0
    inbound_ids: list = field(default_factory=list)
    reason: str = ""



def resolve_billing(conn, panel_id, remote_ibs, stored_json, stored_primary, known_inbounds=None):
    """Resolve usage attribution without weighting: all traffic is billed 1:1.

    Legacy multiplier records are intentionally ignored. Existing historical ledger
    rows are preserved and are not recalculated during upgrade.
    """
    ids, _had_invalid = candidate_inbounds(remote_ibs, stored_json, stored_primary)
    return Resolution(True, inbound_id=(ids[0] if ids else 0), inbound_ids=ids)

def split_charge(credit_gb, billable_gb):
    """Split a measured amount into ``(charged, unfunded)`` given the admin's credit."""
    credit = max(0.0, float(credit_gb or 0))
    charged = min(credit, billable_gb)
    return charged, max(0.0, billable_gb - charged)
