import pytest


@pytest.fixture(autouse=True)
def forget_unconfirmed_commands():
    """
    commands whose answer got lost are remembered per monitor name, which every test reuses
    """
    from Nagstamon import agent_api
    agent_api.unconfirmed.clear()
    yield
    agent_api.unconfirmed.clear()
