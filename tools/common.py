"""Shared helpers: JSONL I/O, text normalization and scrubbing of private data."""
import json
import re
import unicodedata

PRODUCER_CODES = {
    "VERBATIM", "INVENTED_FACT", "FACT_DISTORTED", "OMISSION", "PRONUNCIATION",
    "CTA", "CHARACTER", "VOICE", "VOICE_SPEED", "DURATION", "SOURCE_IN_VIDEO",
}
PIPELINE_CODES = {"INPUT_TRUNCATED"}
REVIEWER_CODES = {"RULE_CHANGE", "DIRECTION_CHANGE"}
INFRA_CODES = {"INFRA"}
ALL_CODES = PRODUCER_CODES | PIPELINE_CODES | REVIEWER_CODES | INFRA_CODES


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def norm(text):
    """NFC, collapse whitespace, lowercase. Used for every string comparison."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text or "")).strip().lower()


_URL = re.compile(r"https?://(?:drive|docs)\.google\.com/\S+")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_PATH = re.compile(r"(?<![\w.])/(?:srv|home|tmp|opt|root|var)/[^\s`'\")\]]+")
_PHONE = re.compile(r"\(?\b\d{2}\)?\s?9?\d{4}-?\d{4}\b")


def scrub(text):
    """Remove private links, e-mails, local paths and phone numbers."""
    if not text:
        return text
    text = _URL.sub("<drive-link>", text)
    text = _EMAIL.sub("<email>", text)
    text = _PATH.sub("<path>", text)
    text = _PHONE.sub("<phone>", text)
    return text


def attribution(codes):
    codes = set(codes)
    if codes & PRODUCER_CODES:
        return "mixed" if codes & PIPELINE_CODES else "producer"
    if codes & PIPELINE_CODES:
        return "pipeline"
    if codes & REVIEWER_CODES:
        return "reviewer"
    if codes & INFRA_CODES:
        return "infra"
    return "uncoded"
