import os

# Tests never call real services; dummy values let library constructors run.
os.environ.setdefault("OPENROUTER_API_KEY", "test-key")
os.environ.setdefault("METACULUS_TOKEN", "test-token")
for name in ("ASKNEWS_CLIENT_ID", "ASKNEWS_SECRET", "ASKNEWS_API_KEY", "ANTHROPIC_API_KEY"):
    os.environ.pop(name, None)
