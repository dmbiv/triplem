from pathlib import Path

from initiatives.metaculus_bot import publish


def write(root: Path, rel: str, text: str) -> str:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return rel


def test_clean_files_pass(tmp_path):
    files = [write(tmp_path, f"{publish.PREFIX}/main.py", "print('forecast')\n")]
    assert publish.problems(tmp_path, files) == []


def test_private_names_and_secrets_block_publishing(tmp_path):
    files = [
        write(tmp_path, f"{publish.PREFIX}/a.md", "Built for triplem.\n"),
        write(tmp_path, f"{publish.PREFIX}/b.py", "x = 1\nKEY = 'sk-or-v1-" + "a" * 40 + "'\n"),
        write(tmp_path, f"{publish.PREFIX}/.env.template", "OPENROUTER_API_KEY=\n"),
    ]
    found = publish.problems(tmp_path, files)
    assert any("a.md:1: private name" in f for f in found)
    assert any("b.py:2: possible secret" in f for f in found)
    assert not any(".env.template" in f for f in found)  # empty placeholders are fine


def test_real_bot_tree_is_publishable():
    root = Path(__file__).resolve().parents[1]
    files = [str(p.relative_to(root)) for p in (root / publish.PREFIX).rglob("*")
             if p.is_file() and ".venv" not in p.parts and "__pycache__" not in p.parts
             and ".pytest_cache" not in p.parts and ".ruff_cache" not in p.parts]
    assert files and publish.problems(root, files) == []
