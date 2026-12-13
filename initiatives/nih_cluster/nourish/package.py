"""Build the NOURISH Phase 1 package in outputs/nih_cluster/2027-01-08/.

    python -m initiatives.nih_cluster.nourish.package [--out DIR] [--draft]

Renders narrative.md to narrative.docx and narrative.pdf (Calibri 11 pt or larger, 1-inch margins, US Letter),
counts PDF pages against the 6-page limit, lists `[DANNY: ...]` placeholders, reads the verification-swarm
gate for claims.yaml, and zips the prototype app for hosting. Writes build-report.json.

Exit 0 only when the package is submission-ready: pages within the limit, no placeholders, and the swarm
gate passed. With --draft it still builds the files and exits 0 if the build itself worked.
Needs pandoc and LibreOffice (soffice); python-docx for styling. Without Calibri installed, LibreOffice uses
Carlito, which has the same character widths, so the page count matches Word with Calibri.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from core import config, swarm

PAGE_LIMIT = 6
MIN_PT = 11
FONT = "Calibri"
HEADING_PT = {"Title": 16, "Heading 1": 14, "Heading 2": 12.5, "Heading 3": 11.5}
PLACEHOLDER = re.compile(r"\[DANNY:[^\]]*\]")


def out_dir() -> Path:
    return config.root() / "outputs" / "nih_cluster" / "2027-01-08"


def app_dir() -> Path:
    return config.root() / "initiatives" / "nih_cluster" / "nourish" / "app"


def clean_markdown(text: str) -> str:
    """Remove claim markers (and the space before them) so the judges' copy reads normally."""
    text = re.sub(r"[ \t]*(?:\[\[C\d+[a-z]?\]\])+", "", text)
    return re.sub(r"[ \t]+\n", "\n", text)


def placeholders(text: str) -> list[str]:
    return PLACEHOLDER.findall(text)


def word_count(text: str) -> int:
    text = clean_markdown(text)
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)  # keep figure captions, drop paths
    text = re.sub(r"[#*_`>|]", " ", text)
    return len(re.findall(r"[A-Za-z0-9][\w'.,%/-]*", text))


def app_version() -> tuple[str, str]:
    src = (app_dir() / "js" / "version.js").read_text(encoding="utf-8")
    name = re.search(r"APP_NAME\s*=\s*'([^']+)'", src)
    ver = re.search(r"APP_VERSION\s*=\s*'([^']+)'", src)
    return (name.group(1) if name else "app"), (ver.group(1) if ver else "0")


def render_docx(md_text: str, docx_path: Path, resource_dir: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "narrative.md"
        src.write_text(clean_markdown(md_text), encoding="utf-8")
        subprocess.run(["pandoc", str(src), "-o", str(docx_path),
                        "--resource-path", str(resource_dir)], check=True, capture_output=True, text=True)
    style_docx(docx_path)


def style_docx(path: Path) -> None:
    from docx import Document
    from docx.enum.style import WD_STYLE_TYPE
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt

    doc = Document(str(path))
    for section in doc.sections:
        section.page_width, section.page_height = Inches(8.5), Inches(11)
        section.left_margin = section.right_margin = Inches(1)
        section.top_margin = section.bottom_margin = Inches(1)
    for style in doc.styles:
        if style.type not in (WD_STYLE_TYPE.PARAGRAPH, WD_STYLE_TYPE.CHARACTER, WD_STYLE_TYPE.TABLE):
            continue
        font = style.font
        font.name = FONT
        rpr = style.element.get_or_add_rPr()
        fonts = rpr.find(qn("w:rFonts"))
        if fonts is None:
            fonts = rpr.makeelement(qn("w:rFonts"), {})
            rpr.append(fonts)
        for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            fonts.set(qn(attr), FONT)
        for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:cstheme", "w:eastAsiaTheme"):
            fonts.attrib.pop(qn(attr), None)
        size = HEADING_PT.get(style.name)
        if size:
            font.size = Pt(size)
            font.bold = True
            font.color.rgb = None
        elif style.type == WD_STYLE_TYPE.PARAGRAPH or (font.size is not None and font.size.pt < MIN_PT):
            font.size = Pt(MIN_PT)
        if style.type == WD_STYLE_TYPE.PARAGRAPH:
            pf = style.paragraph_format
            pf.line_spacing = 1.0
            pf.space_after = Pt(4)
            pf.space_before = Pt(8) if size else Pt(0)
    for para in doc.paragraphs:
        for run in para.runs:
            if run.font.size is not None and run.font.size.pt < MIN_PT:
                run.font.size = Pt(MIN_PT)
    max_w = Inches(6.5)
    for shape in doc.inline_shapes:
        if shape.width > max_w:
            ratio = max_w / shape.width
            shape.width, shape.height = int(max_w), int(shape.height * ratio)
    doc.save(str(path))


def docx_font_report(path: Path) -> dict[str, Any]:
    """Smallest explicit size and every font named anywhere in the document (styles and runs)."""
    from docx import Document

    doc = Document(str(path))
    sizes, fonts = [], set()
    for style in doc.styles:
        f = getattr(style, "font", None)
        if f is None:
            continue
        if f.size is not None:
            sizes.append(f.size.pt)
        if f.name:
            fonts.add(f.name)
    for para in doc.paragraphs:
        for run in para.runs:
            if run.font.size is not None:
                sizes.append(run.font.size.pt)
            if run.font.name:
                fonts.add(run.font.name)
    return {"min_pt": min(sizes) if sizes else None, "fonts": sorted(fonts)}


def to_pdf(docx_path: Path) -> Path:
    with tempfile.TemporaryDirectory() as profile:
        subprocess.run(["soffice", f"-env:UserInstallation=file://{profile}", "--headless", "--convert-to", "pdf",
                        "--outdir", str(docx_path.parent), str(docx_path)],
                       check=True, capture_output=True, text=True, timeout=180)
    return docx_path.with_suffix(".pdf")


def pdf_pages(pdf: Path) -> int:
    out = subprocess.run(["pdfinfo", str(pdf)], check=True, capture_output=True, text=True).stdout
    m = re.search(r"^Pages:\s+(\d+)", out, re.M)
    if not m:
        raise RuntimeError(f"could not read page count from {pdf}")
    return int(m.group(1))


def zip_prototype(out: Path) -> Path:
    """Deterministic zip (fixed timestamps, sorted) so an unchanged app does not churn git."""
    name, ver = app_version()
    for old in out.glob("prototype-*.zip"):
        old.unlink()
    path = out / f"prototype-{name.lower()}-{ver}.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(p for p in app_dir().rglob("*") if p.is_file()):
            info = zipfile.ZipInfo(f"{name.lower()}/{f.relative_to(app_dir()).as_posix()}", (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, f.read_bytes())
    return path


def build(out: Path | None = None) -> dict[str, Any]:
    out = out or out_dir()
    md_path = out / "narrative.md"
    report: dict[str, Any] = {"ready": False, "problems": []}
    problems: list[str] = report["problems"]
    if not md_path.is_file():
        problems.append(f"missing {md_path.name}")
        return report
    text = md_path.read_text(encoding="utf-8")
    holes = placeholders(text)
    report.update(words=word_count(text), placeholders=holes)
    if holes:
        problems.append(f"{len(holes)} [DANNY: ...] placeholders still in the narrative")

    tools = [t for t in ("pandoc", "soffice", "pdfinfo") if not shutil.which(t)]
    if tools:
        problems.append("missing tools: " + ", ".join(tools))
    else:
        docx_path = out / "narrative.docx"
        render_docx(text, docx_path, out)
        pdf = to_pdf(docx_path)
        report.update(docx=docx_path.name, pdf=pdf.name, pages=pdf_pages(pdf), fonts=docx_font_report(docx_path))
        if report["pages"] > PAGE_LIMIT:
            problems.append(f"{report['pages']} pages; the limit is {PAGE_LIMIT}")
        if report["fonts"]["min_pt"] is not None and report["fonts"]["min_pt"] < MIN_PT:
            problems.append(f"text below {MIN_PT} pt in narrative.docx")
        if any(f != FONT for f in report["fonts"]["fonts"]):
            problems.append(f"fonts other than {FONT}: {report['fonts']['fonts']}")

    claims = out / "claims.yaml"
    if claims.is_file():
        st = swarm.status(swarm.load(claims))
        report["swarm"] = {"ready": st["ready"], "counts": st["counts"], "claims": st["claims"],
                           "review": st["review"], "open_objections": len(st["open_objections"]),
                           "errors": st["errors"]}
        if not st["ready"]:
            c = st["counts"]
            problems.append(f"verification swarm not passed: {c['verified']}/{st['claims']} verified, "
                            f"{c['flagged']} flagged, {c['pending']} pending, review {st['review']}, "
                            f"{len(st['open_objections'])} open objections, {len(st['errors'])} ledger errors")
    else:
        problems.append("missing claims.yaml (every factual claim must go through the swarm)")

    report["prototype_zip"] = zip_prototype(out).name
    report["ready"] = not problems
    (out / "build-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m initiatives.nih_cluster.nourish.package", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path, help="package folder (default outputs/nih_cluster/2027-01-08)")
    p.add_argument("--draft", action="store_true", help="exit 0 when the build worked, even if not ready")
    args = p.parse_args(argv)
    report = build(args.out)
    print(f"{'READY' if report['ready'] else 'NOT READY'}: {report.get('pages', '?')} pages, "
          f"{report.get('words', '?')} words, {len(report.get('placeholders', []))} placeholders")
    for prob in report["problems"]:
        print(f"  - {prob}")
    built = "pdf" in report
    return 0 if report["ready"] or (args.draft and built) else 1


if __name__ == "__main__":
    sys.exit(main())
