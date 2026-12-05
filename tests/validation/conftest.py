import pytest

from .helpers import FakeNetworksServer


@pytest.fixture
def networks_server():
    servers = []

    def start(handler):
        server = FakeNetworksServer(handler)
        servers.append(server)
        return server

    yield start
    for server in servers:
        server.stop()
