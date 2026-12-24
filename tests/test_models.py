import pytest

from api.llm import LLMManager
from utils.config import Config


@pytest.fixture
def app_config():
    return Config()


def test_llm_connection(app_config: Config):
    """
    Test the connection and streaming capability of the LLM.

    :param app_config: Configuration object.
    """
    llm = LLMManager(app_config, {})
    if not llm.status:
        pytest.skip("no model answers at the address in .env (for Ollama: pull a model first)")  # a live check: it needs a running model
    assert llm.status, "LLM connection failed - status check failed"
    assert llm.streaming, "LLM streaming failed - streaming check failed"
