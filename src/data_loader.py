"""JSON data loading utilities for DealPilot.

Loads raw synthetic emails and creator profiles with Pydantic validation and
graceful error handling. Demo mock analysis data is loaded through a separate
function so it never mixes with raw email inputs.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from pydantic import ValidationError

from src.models import CreatorProfile, EmailAnalysis, EmailMessage

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_EMAILS_PATH = DATA_DIR / "sample_emails.json"
DEFAULT_PROFILE_PATH = DATA_DIR / "creator_profile.json"
DEFAULT_DEMO_ANALYSIS_PATH = DATA_DIR / "demo_analysis.json"


def _read_json_file(path: Path) -> Tuple[Optional[object], Optional[str]]:
    """Safely read and parse a JSON file.

    Returns a (data, error_message) tuple.
    """
    if not path.exists():
        return None, f"File not found: {path}"
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle), None
    except json.JSONDecodeError as exc:
        return None, f"Invalid JSON in {path.name}: {exc}"
    except OSError as exc:
        return None, f"Could not read {path.name}: {exc}"


def load_emails(path: Path | str = DEFAULT_EMAILS_PATH) -> List[EmailMessage]:
    """Load and validate raw email messages from a JSON file.

    Invalid individual entries are skipped with a warning rather than crashing
    the application.
    """
    file_path = Path(path)
    raw_data, error = _read_json_file(file_path)
    if error:
        logger.warning("Failed to load emails: %s", error)
        return []

    if not isinstance(raw_data, list):
        logger.warning("Expected a JSON list of emails in %s", file_path)
        return []

    emails: List[EmailMessage] = []
    for index, item in enumerate(raw_data):
        if not isinstance(item, dict):
            logger.warning("Skipping non-object email entry at index %d", index)
            continue
        if not item.get("id"):
            logger.warning("Skipping email entry at index %d missing 'id'", index)
            continue
        try:
            emails.append(EmailMessage.model_validate(item))
        except ValidationError as exc:
            logger.warning("Skipping invalid email at index %d: %s", index, exc)

    # Sort newest first when timestamps are available.
    emails.sort(
        key=lambda e: e.received_at.isoformat() if e.received_at else "",
        reverse=True,
    )
    return emails


def load_creator_profile(
    path: Path | str = DEFAULT_PROFILE_PATH,
) -> Optional[CreatorProfile]:
    """Load and validate the creator profile from a JSON file.

    Returns None if the file is missing or cannot be validated.
    """
    file_path = Path(path)
    raw_data, error = _read_json_file(file_path)
    if error:
        logger.warning("Failed to load creator profile: %s", error)
        return None

    if not isinstance(raw_data, dict):
        logger.warning("Expected a JSON object for creator profile in %s", file_path)
        return None

    try:
        return CreatorProfile.model_validate(raw_data)
    except ValidationError as exc:
        logger.warning("Invalid creator profile in %s: %s", file_path, exc)
        return None


def load_demo_analyses(
    path: Path | str = DEFAULT_DEMO_ANALYSIS_PATH,
) -> Dict[str, EmailAnalysis]:
    """Load isolated Phase 1 demo-only mock analyses keyed by email_id.

    IMPORTANT: This data is exclusively for frontend demonstration and MUST NOT
    be passed as input to any Phase 2 AI classification or extraction pipeline.
    """
    file_path = Path(path)
    raw_data, error = _read_json_file(file_path)
    if error:
        logger.warning("Failed to load demo analyses: %s", error)
        return {}

    if not isinstance(raw_data, list):
        logger.warning("Expected a JSON list in %s", file_path)
        return {}

    analyses: Dict[str, EmailAnalysis] = {}
    for index, item in enumerate(raw_data):
        if not isinstance(item, dict):
            continue
        try:
            analysis = EmailAnalysis.model_validate({**item, "is_demo_mock": True})
            analyses[analysis.email_id] = analysis
        except ValidationError as exc:
            logger.warning("Skipping invalid demo analysis at index %d: %s", index, exc)

    return analyses
