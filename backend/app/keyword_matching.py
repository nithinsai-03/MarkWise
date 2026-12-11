"""Conservative phrase matching against wording supplied by the marking guide."""
import re
import unicodedata

WORD = re.compile(r"[^\W_]+|[=+×÷/−-]", re.UNICODE)
CONNECTIVES = set(
    "a an the of in on is are was were be been being as to for by it its they "
    "their do does did have has had with and".split()
)
NEGATION = {"not", "no", "never", "without", "cannot", "incorrect", "false", "wrong", "lack", "lacks"}
VISUAL = re.compile(r"\b(diagram|draw|sketch|graph|labels?|labelled|labeled)\b", re.I)


def words(text: str) -> list[str]:
    return WORD.findall(unicodedata.normalize("NFKC", text.casefold().replace("n't", " not")))


def content_words(text: str) -> list[str]:
    return [word for word in words(text) if word not in CONNECTIVES]


def matching_phrase(answer: str, expected: list[str], *, explicit: bool) -> str | None:
    """Match whole tokens in order. The teacher's explicit phrases retain every word."""
    tokenize = words if explicit else content_words
    actual = tokenize(answer)
    for phrase in expected:
        wanted = tokenize(phrase)
        if len(wanted) < (1 if explicit else 2):
            continue
        for start in range(len(actual) - len(wanted) + 1):
            if actual[start:start + len(wanted)] != wanted:
                continue
            # Nearby negation changes meaning even when a positive phrase is present.
            if not NEGATION.intersection(wanted) and NEGATION.intersection(actual[max(0, start - 2):start]):
                continue
            return phrase.strip().rstrip(".")
    return None
