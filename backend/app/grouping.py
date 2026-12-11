"""Read sheet headers and assemble one ordered booklet per admission number."""
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import cached_property

from .models import Page, Upload

ADMISSION = r"[A-Za-z0-9][A-Za-z0-9_-]{0,23}"
ID_LABEL = r"(?:admission|admn?\.?)\s*(?:n(?:o\.?|umber)|id|#)?|student\s*(?:id|no\.?|number)|barcode(?:\s*(?:number|no\.?))?|booklet\s*(?:number|no\.?)|sheet\s*(?:number|no\.?)|id|number"
NAME_LABEL = r"(?:student(?:'s|’s)?\s+)?name(?:\s+of\s+(?:the\s+)?student)?"
PAGE_LABEL = r"(?:page|pg\.?)(?:\s*(?:no\.?|number))?"
LABEL = re.compile(rf"(?<!\w)(?P<id>{ID_LABEL})\b\.?|(?<!\w)(?P<name>{NAME_LABEL})\b|(?<!\w)(?P<page>{PAGE_LABEL})\b\.?", re.I)
PAGE_NUMBER = re.compile(r"(?:page|sheet|additional(?:\s+sheet)?)\s*[#:.-]?\s*([1-9][0-9]{0,2})(?:\s*(?:of|/)\s*([1-9][0-9]{0,2}))?", re.I)
ID_HEADER = re.compile(rf"(?:{ID_LABEL})\s*[:#.-]?\s*({ADMISSION})", re.I)


@dataclass(frozen=True)
class Scan:
    upload: Upload
    page: Page

    @property
    def key(self):
        return f"{self.upload.id}:{self.page.number}:{self.page.attempt}"

    @cached_property
    def header_regions(self):
        return [r for r in self.page.regions if r["bbox"][1] <= 0.25]

    @property
    def header(self):
        return [r["text"].strip() for r in self.header_regions]

    @cached_property
    def identity(self):
        return read_header(self)


@dataclass
class Header:
    ids: set[str]
    names: set[str]
    positions: set[int]
    totals: set[int]
    additional: bool = False
    problem: str = ""


def read_header(scan):
    info = Header(set(scan.page.barcodes), set(), set(), set())
    waiting = None
    for region in scan.header_regions:
        line = unicodedata.normalize("NFKC", region["text"]).strip()
        if re.match(r"^(?:Q(?:uestion)?\s*\d|\d+[.)])", line, re.I):
            break
        if re.fullmatch(r"additional (?:answer )?(?:sheet|paper)", line, re.I):
            info.additional = True
            continue
        sequence = PAGE_NUMBER.fullmatch(line)
        if sequence:
            info.positions.add(int(sequence[1]))
            if sequence[2]:
                info.totals.add(int(sequence[2]))
            if region.get("confidence", 1) < 0.75:
                info.problem = "Check the page number."
            waiting = None
            continue
        labels = list(LABEL.finditer(line))
        fields = [(m.lastgroup, line[m.end():labels[i+1].start() if i+1 < len(labels) else None])
                  for i, m in enumerate(labels)]
        if waiting and not labels:
            fields = [(waiting, line)]
        waiting = None
        for field, raw in fields:
            value = raw.strip(" \t.:#|")
            if not value:
                waiting = field
                continue
            if region.get("confidence", 1) < 0.75:
                info.problem = "The header is hard to read. Check the original page."
            if field == "id":
                if re.fullmatch(ADMISSION, value):
                    info.ids.add(value.upper())
                else:
                    info.problem = "Check the admission number on the original page."
            elif field == "name":
                if any(c.isalpha() for c in value):
                    info.names.add(" ".join(value.split()))
            else:
                match = re.fullmatch(r"(\d{1,3})(?:\s*(?:of|/)\s*(\d{1,3}))?", value, re.I)
                if match and int(match[1]) > 0:
                    info.positions.add(int(match[1]))
                    if match[2]:
                        info.totals.add(int(match[2]))
                else:
                    info.problem = "Check the page number."
    return info


def name_key(name):
    return " ".join("".join(c if c.isalnum() else " " for c in name.casefold()).split())


def can_infer_order(entries, numbered, unknown):
    if len(entries) == 1:
        return not entries[0][2]
    # A single unnumbered sheet can follow one known first page.
    return len(entries) == 2 and set(numbered) == {1} and unknown == 1


def group_scans(scans: list[Scan], overrides: dict):
    buckets = defaultdict(list)
    issues = {}
    known = {code for s in scans for code in s.page.barcodes}
    for scan in scans:
        manual = overrides.get(scan.key) or {}
        if manual.get("excluded"):
            continue
        info = scan.identity
        ids = info.ids.copy()
        if not ids:
            ids.update(t for t in scan.header if len(t) >= 4 and t in known)
        issue = info.problem
        if len(ids) != 1:
            issue = "The numbers on this page disagree." if ids else "The admission number is missing."
        if len(info.positions) > 1 or len(info.totals) > 1:
            issue = "This scan has conflicting page numbers."
        if issue and not manual:
            issues[scan.key] = issue
            continue
        student = manual.get("student_id") or next(iter(ids))
        position = next(iter(info.positions), None)
        if manual:
            position = manual.get("page_number") or (1 if manual["role"] == "main" else position)
        additional = manual.get("role") == "additional" if manual else info.additional
        if additional and position == 1:
            issues[scan.key] = "An additional sheet is labelled page 1."
            continue
        if position is None and not additional and scan.page.barcodes:
            position = 1
        buckets[student].append((scan, position, additional))

    groups = {}
    for student, entries in buckets.items():
        names = set()
        for scan, _, _ in entries:
            checked_name = overrides.get(scan.key, {}).get("student_name")
            for name in ([checked_name] if checked_name else scan.identity.names):
                names.add(name_key(name))
        totals = {t for s, _, _ in entries if s.key not in overrides for t in s.identity.totals}
        numbered = Counter(pos for _, pos, _ in entries if pos is not None)
        unknown = len(entries) - sum(numbered.values())
        reason = ""
        if len(names) > 1:
            reason = f"Different names appear with admission number {student}. Check the name on each sheet."
        elif any(count > 1 for count in numbered.values()):
            reason = "Two sheets have the same page number. Check for a repeated scan."
        elif unknown and not can_infer_order(entries, numbered, unknown):
            reason = "Check the page order and enter the missing page numbers."
        elif (numbered and max(numbered) > len(entries)) or totals and totals != {len(entries)} or (len(entries) == 1 and entries[0][2]):
            reason = "A page appears to be missing. Check the numbers or add the missing sheet."
        if reason:
            issues.update({s.key: reason for s, _, _ in entries})
        else:
            groups[student] = [s for s, _, _ in sorted(entries, key=lambda entry: entry[1] or 2)]
    return groups, issues
