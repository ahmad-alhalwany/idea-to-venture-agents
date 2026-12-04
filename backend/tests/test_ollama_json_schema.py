"""Ollama gets the output schema as format=<schema> (constrained decoding), not format='json'."""

from langchain_ollama import ChatOllama

from app.agents.critic import CriticResult
from app.llm.wrapper import _structured_method_kwargs


def test_ollama_sends_the_schema_not_plain_json():
    kwargs = _structured_method_kwargs("ollama", "llama3.2")
    bound = ChatOllama(model="llama3.2").with_structured_output(CriticResult, **kwargs).first
    fmt = bound.kwargs["format"]
    assert isinstance(fmt, dict), fmt  # 'json' would only guarantee valid JSON
    agent_enum = fmt["$defs"]["SourceRef"]["properties"]["agent"]["enum"]
    assert agent_enum == ["owner", "evaluation", "market_analysis", "business_case"]
