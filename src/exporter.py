"""Generic JSON export of real analysis results.

This is **not** an official Arena submission: no Arena schema has been
published (see ``arena/README.md``). It simply serialises DealPilot's own
output so it can be inspected or post-processed.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Dict, Iterable, Optional

from src.models import EmailAnalysis, EmailMessage, ReplyDraft

EXPORT_FORMAT = "dealpilot-analysis-export/v1"


def export_analyses_json(
    emails: Iterable[EmailMessage],
    analyses: Dict[str, EmailAnalysis],
    replies: Optional[Dict[str, ReplyDraft]] = None,
) -> str:
    """Return a JSON string of analyses (plus optional reply drafts) per email."""
    replies = replies or {}
    items = []
    for email in emails:
        analysis = analyses.get(email.id)
        if analysis is None:
            continue
        item = {
            "email_id": email.id,
            "sender": email.sender_email,
            "subject": email.subject,
            "analysis": analysis.model_dump(mode="json"),
        }
        if email.id in replies:
            item["reply_draft"] = replies[email.id].model_dump(mode="json")
        items.append(item)
    payload = {
        "format": EXPORT_FORMAT,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "note": "Generic export of DealPilot results. Not an official Arena submission (no Arena schema published).",
        "count": len(items),
        "results": items,
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)
