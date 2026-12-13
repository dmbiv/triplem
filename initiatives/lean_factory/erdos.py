"""Erdős problem data: the community database (github.com/teorth/erdosproblems, data/problems.yaml) and the
Lean statements in Google DeepMind's formal-conjectures (FormalConjectures/ErdosProblems/<n>.lean).

problems.yaml separates the human status of a problem (informal_status: proved, disproved, solved, open, ...)
from whether a *solution* is formalized (formal_status: unformalized | Lean) and whether the *statement* is in
formal-conjectures (formalized: yes | no). A formal-conjectures theorem tagged `@[category research solved]`
whose proof is still `sorry` and carries no `formal_proof` link is a solved problem with no known Lean proof.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

SOLVED_STATES = {"proved", "disproved", "solved"}
_DECL = re.compile(r"^(?:theorem|lemma)\s+([^\s:({\[]+)", re.M)
_DOC = re.compile(r"/--(.*?)-/", re.S)
_CATEGORY = re.compile(r"category\s+(research\s+(?:solved|open)|test|API|undergraduate|graduate|high_school)")
_FORMAL_PROOF = re.compile(r'formal_proof\s+using\s+\w+\s+at\s+"([^"]+)"')
_BIB_KEY = re.compile(r"\[([A-Z][A-Za-z]*\d{2}[a-z]?)\]")


@dataclass
class FCTheorem:
    name: str
    category: str | None
    formal_proofs: list[str]
    docstring: str
    line: int
    has_sorry: bool

    @property
    def is_main(self) -> bool:
        return ".variants." not in self.name

    @property
    def research_solved(self) -> bool:
        return self.category == "research solved"


@dataclass
class FCProblem:
    number: int
    path: str                    # relative to the formal-conjectures checkout
    theorems: list[FCTheorem] = field(default_factory=list)
    text: str = ""               # module docstring + theorem docstrings, for matching
    bib_keys: set[str] = field(default_factory=set)

    @property
    def module(self) -> str:
        return f"FormalConjectures.ErdosProblems.«{self.number}»"

    def main_theorems(self) -> list[FCTheorem]:
        return [t for t in self.theorems if t.is_main]


def load_db(erdos_dir: Path) -> dict[int, dict[str, Any]]:
    data = yaml.safe_load((Path(erdos_dir) / "data" / "problems.yaml").read_text(encoding="utf-8")) or []
    out = {}
    for item in data:
        try:
            out[int(item["number"])] = item
        except (KeyError, TypeError, ValueError):
            continue
    return out


def db_state(entry: dict[str, Any] | None) -> tuple[str | None, str | None, str | None]:
    """(informal state, formal state, statement-formalized) for one problems.yaml entry."""
    if not entry:
        return None, None, None
    return ((entry.get("informal_status") or {}).get("state"), (entry.get("formal_status") or {}).get("state"),
            (entry.get("formalized") or {}).get("state"))


def _namespace_at(text: str, pos: int) -> str:
    """The open namespace at `pos` (namespace/end blocks; sections ignored)."""
    stack: list[str] = []
    for m in re.finditer(r"^(namespace|end|section)\s*([^\s]*)", text[:pos], re.M):
        kind, name = m.group(1), m.group(2)
        if kind == "namespace":
            stack.append(name)
        elif kind == "section":
            stack.append("§" + name)
        elif stack:
            stack.pop()
    return ".".join(s for s in stack if not s.startswith("§"))


def qualify(prob: FCProblem, names: list[str]) -> list[str]:
    """Map names as a person might write them (`erdos_79`) to the fully qualified theorem names."""
    out = []
    for n in names:
        hits = [t.name for t in prob.theorems if t.name == n or t.name.endswith("." + n)]
        out.append(hits[0] if len(hits) == 1 else n)
    return out


def parse_fc_file(text: str, number: int, rel_path: str) -> FCProblem:
    prob = FCProblem(number=number, path=rel_path)
    decls = list(_DECL.finditer(text))
    module_doc = re.search(r"/-!(.*?)-/", text, re.S)
    docs = [module_doc.group(1)] if module_doc else []
    prev_end = module_doc.end() if module_doc else 0
    for i, m in enumerate(decls):
        head = text[prev_end:m.start()]
        body_end = decls[i + 1].start() if i + 1 < len(decls) else len(text)
        body = text[m.start():body_end]
        attr_all = re.findall(r"@\[(.*?)\]", head, re.S)
        attrs = attr_all[-1] if attr_all else ""
        doc_all = _DOC.findall(head)
        doc = doc_all[-1].strip() if doc_all else ""
        cat = _CATEGORY.search(attrs)
        ns = _namespace_at(text, m.start())
        prob.theorems.append(FCTheorem(
            name=f"{ns}.{m.group(1)}" if ns else m.group(1),
            category=re.sub(r"\s+", " ", cat.group(1)) if cat else None,
            formal_proofs=_FORMAL_PROOF.findall(attrs), docstring=doc, line=text.count("\n", 0, m.start()) + 1,
            has_sorry=bool(re.search(r"\bsorry\b", body))))
        docs.append(doc)
        prev_end = m.end()
    prob.text = "\n".join(docs)
    prob.bib_keys = set(_BIB_KEY.findall(text))
    return prob


def load_fc(fc_dir: Path) -> dict[int, FCProblem]:
    base = Path(fc_dir) / "FormalConjectures" / "ErdosProblems"
    out = {}
    for path in sorted(base.glob("*.lean")):
        if not path.stem.isdigit():
            continue
        n = int(path.stem)
        out[n] = parse_fc_file(path.read_text(encoding="utf-8"), n, str(path.relative_to(fc_dir)))
    return out
