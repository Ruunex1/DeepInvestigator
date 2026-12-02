"""Tests for safe environment-selected LLM provider configuration."""

import pytest

from deepinvestigator.llm.config import LLMSettings, create_llm_provider
from deepinvestigator.llm.providers import BedrockProvider, MockLLMProvider


def test_llm_configuration_defaults_to_mock_without_aws_access() -> None:
    settings = LLMSettings.from_environment()

    assert settings.provider == "mock"
    assert isinstance(create_llm_provider(settings), MockLLMProvider)


def test_bedrock_configuration_is_constructed_without_an_inference_call() -> None:
    settings = LLMSettings(
        provider="bedrock",
        model_id="openai.gpt-oss-120b-1:0",
        max_tokens=256,
        temperature=0.1,
    )

    assert isinstance(create_llm_provider(settings), BedrockProvider)


def test_unknown_llm_provider_is_rejected() -> None:
    with pytest.raises(ValueError, match="must be mock, ollama, or bedrock"):
        create_llm_provider(LLMSettings(provider="unknown"))
