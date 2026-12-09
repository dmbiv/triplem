from core import config


def test_shares_sum_to_one():
    shares = config.config()["plan_usage"]["shares"]
    assert abs(sum(shares.values()) - 1.0) < 1e-9


def test_every_registry_role_is_defined():
    models = config.config()["models"]
    for item in config.registry()["initiatives"]:
        for role in item.get("model_roles") or []:
            assert role in models, f"{item['id']} uses undefined role {role}"


def test_premium_roles_never_downgraded():
    for role in ("lean_prover", "lean_statement", "regen_miner", "regen_writer", "nih_writer", "verifier"):
        spec = config.role(role)
        assert spec.model == "claude-opus-5-5"
        assert spec.effort in ("xhigh", "max")


def test_every_initiative_has_a_notion_page():
    pages = config.notion()["initiative_pages"]
    assert set(config.initiatives()) <= set(pages)


def test_no_api_billing():
    billing = config.config()["billing"]
    assert billing["source"] == "claude_plan"
    assert billing["api_keys_allowed"] is False
