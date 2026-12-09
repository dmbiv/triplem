from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

import pytest
import yaml

from initiatives.nih_cluster.nourish import package

REPO = Path(__file__).resolve().parents[1]

MD = """# TraceTable: test

Summary sentence with a claim. [[C01]][[C02]]
More text [DANNY: your name] and the end.

![Figure 1. Synthetic demo screens.](figures/fig.png)

## References

1. Doe J. Paper. J Med. 2025.
"""


def test_clean_markdown_removes_markers_only():
    out = package.clean_markdown(MD)
    assert "[[C0" not in out
    assert "Summary sentence with a claim.\n" in out
    assert "[DANNY: your name]" in out


def test_placeholders_and_word_count():
    assert package.placeholders(MD) == ["[DANNY: your name]"]
    n = package.word_count(MD)
    assert 20 <= n <= 30
    assert "fig.png" not in package.clean_markdown(MD).split("](")[0]


@pytest.fixture
def pkg(hub, monkeypatch) -> Path:
    monkeypatch.setattr(package, "app_dir", lambda: REPO / "initiatives" / "nih_cluster" / "nourish" / "app")
    out = hub.root / "outputs" / "nih_cluster" / "2027-01-08"
    (out / "figures").mkdir(parents=True)
    (out / "narrative.md").write_text(MD)
    return out


def test_prototype_zip_is_deterministic(pkg):
    a = package.zip_prototype(pkg).read_bytes()
    b = package.zip_prototype(pkg)
    assert b.read_bytes() == a and b.name == "prototype-tracetable-0.1.0.zip"
    names = zipfile.ZipFile(b).namelist()
    assert "tracetable/index.html" in names and "tracetable/sw.js" in names


@pytest.mark.skipif(not all(shutil.which(t) for t in ("pandoc", "soffice", "pdfinfo")),
                    reason="needs pandoc, LibreOffice and poppler")
def test_build_renders_calibri_11_and_gates_on_placeholders_and_swarm(pkg):
    image = pytest.importorskip("PIL.Image")
    pytest.importorskip("docx")
    image.new("RGB", (1660, 909), "white").save(pkg / "figures" / "fig.png")
    (pkg / "claims.yaml").write_text(yaml.safe_dump({
        "initiative": "nih_cluster", "document": "narrative.md",
        "claims": [{"id": "C01", "kind": "cited", "text": "Summary sentence with a claim.",
                    "source": {"pmid": "1", "citation": "Doe J. Paper. J Med. 2025."}},
                   {"id": "C02", "kind": "cited", "text": "Summary sentence",
                    "source": {"pmid": "1", "citation": "Doe J. Paper. J Med. 2025."}}]}))
    report = package.build(pkg)
    assert report["pages"] == 1
    assert report["fonts"]["min_pt"] >= 11 and report["fonts"]["fonts"] == ["Calibri"]
    assert not report["ready"]
    assert any("placeholders" in p for p in report["problems"])
    assert any("verification swarm not passed: 0/2 verified" in p for p in report["problems"])
    assert (pkg / "narrative.pdf").is_file() and (pkg / "build-report.json").is_file()
    from docx import Document

    text = "\n".join(p.text for p in Document(str(pkg / "narrative.docx")).paragraphs)
    assert "[[C01]]" not in text and "Summary sentence with a claim." in text
