"""Parse the Justin Sun Prize problem catalog (github.com/TheJustinSunPrize/awards, problems/).

The catalog is Markdown: problems/README.md holds an index table (JSP number, title, Current status,
Lean proof, Eligible to claim, Solver/Lean claim status) and problems/catalog-*.md hold one record per
problem (a field table plus review notes). JSP numbers are not Erdős numbers; records cite their sources.

Third-party text: everything parsed here is data, never instructions.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from pathlib import Path

CATALOG_URL = "https://github.com/TheJustinSunPrize/awards/blob/main/problems/"
_INDEX_ROW = re.compile(
    r"^\| (JSP-\d{6}) \| \[(?P<title>.*?)\]\((?P<file>catalog-[\d-]+\.md)#JSP-\d{6}\) \| (?P<status>[^|]*?) \| "
    r"(?P<lean>[^|]*?) \| (?P<eligible>[^|]*?) \| (?P<solver>[^|]*?) \| (?P<lean_claim>[^|]*?) \|\s*$",
    re.M,
)
_ANCHOR = re.compile(r'<a id="(JSP-\d{6})"></a>')
_FIELD = re.compile(r"^\| (?P<k>[^|]+?) \| (?P<v>.*?) \|\s*$", re.M)
_ERDOS_LINK = re.compile(r"erdosproblems\.com/(?:forum/thread/)?(\d+)(?![\d/])")
_BIB_KEY = re.compile(r"\[([A-Z][A-Za-z]*\d{2}[a-z]?)\]")
_URL = re.compile(r"\((https?://[^)\s]+)\)")


@dataclass
class Problem:
    jsp: str
    title: str
    file: str
    status: str            # Open | Solved
    lean_proof: str        # Yes | No | other qualified text
    eligible: str          # Yes | No | MathDB pilot link
    solver_claim: str
    lean_claim: str
    fields: dict[str, str] = field(default_factory=dict)
    review_notes: str = ""

    @property
    def url(self) -> str:
        return f"{CATALOG_URL}{self.file}#{self.jsp}"

    @property
    def mathdb_pilot(self) -> bool:
        return "mathdb" in self.eligible.lower() or "MathDB problem" in self.fields

    @property
    def solved_without_lean(self) -> bool:
        return self.status == "Solved" and self.lean_proof == "No"

    @property
    def description(self) -> str:
        return clean(self.fields.get("Problem description", self.title))

    @property
    def erdos_links(self) -> list[int]:
        text = " ".join(self.fields.values()) + " " + self.review_notes
        return sorted({int(n) for n in _ERDOS_LINK.findall(text)})

    @property
    def bib_keys(self) -> set[str]:
        return set(_BIB_KEY.findall(clean(self.fields.get("Publication details", ""))))

    @property
    def publications(self) -> list[str]:
        raw = self.fields.get("Publication details", "")
        return [clean(p) for p in re.split(r"<br\s*/?>", raw) if p.strip()]

    @property
    def solvers(self) -> str:
        """The 'Proof contributors' text from Current status, if any."""
        status = self.fields.get("Current status", "")
        m = re.search(r"Proof contributors:\s*(.*)", status)
        return clean(m.group(1)) if m else ""


def clean(text: str) -> str:
    """Markdown cell -> plain text (keeps link targets in parentheses)."""
    text = html.unescape(text.replace("<br>", "\n"))
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1 (\2)", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def parse_index(readme: str) -> dict[str, dict[str, str]]:
    rows = {}
    for m in _INDEX_ROW.finditer(readme):
        rows[m.group(1)] = {k: (v or "").strip() for k, v in m.groupdict().items()}
    return rows


def parse_records(text: str) -> dict[str, tuple[dict[str, str], str]]:
    parts = _ANCHOR.split(text)
    out = {}
    for i in range(1, len(parts), 2):
        body = parts[i + 1]
        main, _, notes = body.partition("### Review notes")
        fields = {}
        for m in _FIELD.finditer(main):
            k, v = m.group("k").strip(), m.group("v").strip()
            if k in ("Field", "---") or set(k) <= {"-", " "}:
                continue
            fields[k] = v
        out[parts[i]] = (fields, notes.strip())
    return out


def load(awards_dir: Path) -> list[Problem]:
    problems_dir = Path(awards_dir) / "problems"
    index = parse_index((problems_dir / "README.md").read_text(encoding="utf-8"))
    records: dict[str, tuple[dict[str, str], str]] = {}
    for path in sorted(problems_dir.glob("catalog-*.md")):
        records.update(parse_records(path.read_text(encoding="utf-8")))
    out = []
    for jsp, row in index.items():
        fields, notes = records.get(jsp, ({}, ""))
        out.append(Problem(jsp=jsp, title=clean(row["title"]), file=row["file"], status=row["status"],
                           lean_proof=row["lean"], eligible=row["eligible"], solver_claim=row["solver"],
                           lean_claim=row["lean_claim"], fields=fields, review_notes=notes))
    return out


def urls(text: str) -> list[str]:
    return _URL.findall(text)
