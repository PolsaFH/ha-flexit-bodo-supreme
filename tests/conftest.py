import pytest
from pytest_socket import enable_socket, socket_allow_hosts


@pytest.fixture(autouse=True)
def allow_localhost_udp():
    """The tests talk to a simulated fan on 127.0.0.1."""
    enable_socket()
    socket_allow_hosts(["127.0.0.1"], allow_unix_socket=True)
    yield


@pytest.fixture
def auto_enable_custom_integrations(enable_custom_integrations):
    yield
