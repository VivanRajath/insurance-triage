"""Checks that a value an agent reported is really present where the agent says it is, and reads numbers and dates."""
import re
from calendar import monthrange
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

NOT_FOUND = {"", "NOT_FOUND", "N/A", "NONE", "UNKNOWN"}


def to_money(text) -> Decimal | None:
    """Strict: '$1,250,000' -> 1250000. Text with no single clear number -> None."""
    if text is None:
        return None
    s = str(text).strip()
    m = re.fullmatch(r"(?:USD|US\$|\$)?\s*(\(?-?[\d,]+(?:\.\d+)?\)?)\s*(million|mm|m|k)?\s*(?:USD)?", s, re.I)
    if not m:
        return None
    digits = m[1].replace(",", "").strip("()")
    try:
        n = Decimal(digits)
    except InvalidOperation:
        return None
    scale = {"million": 1_000_000, "mm": 1_000_000, "m": 1_000_000, "k": 1000}.get((m[2] or "").lower(), 1)
    return -n * scale if m[1].startswith("(") else n * scale


def read_money(text) -> Decimal | None:
    """Like to_money, but words may surround the number: "$5,000,000 per occurrence".

    Only when there is exactly one number. A small bare number, as in "see note 5", is not an amount."""
    exact = to_money(text)
    if exact is not None or not text:
        return exact
    found = re.findall(r"(\$\s*)?(\d[\d,]*(?:\.\d+)?(?:\s*(?:million|mm|m|k)\b)?)", str(text), re.I)
    if len(found) != 1:
        return None
    n = to_money(found[0][1].rstrip(","))
    return n if n is not None and (found[0][0] or n >= 1000) else None


def read_year(text: str) -> int | None:
    """The oldest year in the text: "1974 (renovated 2015)" is a 1974 building."""
    return min((int(y) for y in re.findall(r"(?<!\d)((?:1[789]|20)\d\d)(?!\d)", text or "")), default=None)


DAY_FORMATS = ("%Y-%m-%d", "%m-%d-%Y", "%m-%d-%y", "%B %d %Y", "%b %d %Y", "%d %B %Y", "%d %b %Y", "%d-%b-%Y", "%d-%b-%y")


def read_date(text: str) -> date | None:
    """ISO, US (month first) and written dates. "March 2012" and "2012" give the last day, so a claim is never dropped early."""
    s = re.sub(r"[ T]+\d{1,2}:\d\d(:\d\d(\.\d+)?)?$", "", " ".join((text or "").split()))  # Excel adds a time
    s = s.replace("/", "-") if re.fullmatch(r"[\d/-]+", s) else re.sub(r"[.,]", "", s)
    for fmt in DAY_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    for fmt in ("%B %Y", "%b %Y", "%m-%Y"):
        try:
            d = datetime.strptime(s, fmt)
            return date(d.year, d.month, monthrange(d.year, d.month)[1])
        except ValueError:
            pass
    return date(int(s), 12, 31) if re.fullmatch(r"(19|20)\d\d", s) else None


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _numbers(text: str) -> set[Decimal]:
    found = set()
    for m in re.finditer(r"\d[\d,]*(?:\.\d+)?(?:\s*(?:million|mm|m|k)\b)?", text, re.I):
        n = to_money(m[0].rstrip(","))
        if n is not None:
            found.add(n)
    return found


def supports(value: str, source_text: str) -> bool:
    number = to_money(value)
    if number is not None:
        return number in _numbers(source_text)
    v, s = _norm(value), _norm(source_text)
    if not v:
        return False
    if f" {v} " in f" {s} ":
        return True
    # Longer descriptions may be lightly reworded; short values must match exactly.
    words = [w for w in v.split() if len(w) > 2]
    return len(words) >= 4 and sum(w in s.split() for w in words) / len(words) >= 0.8


def check(value: str, ref: str, index: dict[str, str]) -> str:
    """index maps full ref -> text. Returns the verification status for the value."""
    if value.strip().upper() in NOT_FOUND:
        return "missing"
    if ref not in index:
        return "source_not_found"
    if supports(value, index[ref]):
        return "matched"
    # A PDF value can wrap onto the next lines.
    m = re.fullmatch(r"(.*:p\d+:l)(\d+)", ref)
    if m:
        window = " ".join(index.get(f"{m[1]}{int(m[2]) + d}", "") for d in range(0, 4))
        if supports(value, window):
            return "matched"
    return "unmatched"


def valid_refs(refs: list[str], index: dict) -> list[str]:
    return [r for r in dict.fromkeys(refs) if r in index]
