"""The quickstart must never default to a model that's past its date, and a reroute must stop the run."""

from datetime import timedelta
from types import SimpleNamespace

import litellm
import pytest

import quickstart
from kit import config, preflight, retirements

ROWS = {row["model"]: row for row in retirements.load()}


@pytest.mark.parametrize("provider", list(quickstart.RETIRING))
def test_default_pair_uses_the_retiring_model_until_its_date(monkeypatch, provider):
    row = ROWS[quickstart.RETIRING[provider]]
    monkeypatch.setattr(config, "has_key", lambda model: model.startswith(f"{provider}/"))
    day_before = row["retires"] - timedelta(days=1)
    assert quickstart.default_pair(day_before) == (row["litellm"], f"{provider}/{row['replacement']}", provider)
    with pytest.raises(SystemExit, match="has retired"):
        quickstart.default_pair(row["retires"])


def test_a_gemini_key_gets_two_current_models(monkeypatch):
    monkeypatch.setattr(config, "has_key", lambda model: model.startswith("gemini/"))
    old, new, provider = quickstart.default_pair()
    assert provider == "gemini" and old != new
    assert not {old, new} & {row["litellm"] for row in ROWS.values()}


def test_a_rerouted_model_stops_the_run(monkeypatch):
    old, new = "gemini/old-model", "gemini/new-model"
    monkeypatch.setattr(config, "missing_keys", lambda *models: [])
    monkeypatch.setattr(preflight.litellm, "completion", lambda **kwargs: SimpleNamespace(model="new-model"))
    with pytest.raises(SystemExit, match="one model with itself"):
        preflight.models_ready(old, new)


def test_different_models_and_the_same_model_twice_both_pass(monkeypatch):
    monkeypatch.setattr(config, "missing_keys", lambda *models: [])
    monkeypatch.setattr(preflight.litellm, "completion",
                        lambda **kwargs: SimpleNamespace(model=kwargs["model"].split("/")[-1]))
    preflight.models_ready("gemini/old-model", "gemini/new-model", judge="gemini/new-model")
    preflight.models_ready("gemini/old-model", "gemini/old-model")


@pytest.mark.parametrize("text", ["model: old-model was not found. It was retired.", "The model `old-model` has been deprecated"])
def test_a_shut_down_model_gets_a_plain_message(text):
    error = litellm.NotFoundError(text, model="old-model", llm_provider="openai")
    assert "the provider has retired it" in preflight.explain("openai/old-model", "old", error)
