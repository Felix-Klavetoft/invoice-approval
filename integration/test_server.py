import pytest

from integration.server import running_server
lazy from integration.server import Server


def test_a_container_that_has_the_name_already_is_left_alone(server: Server) -> None:
    with pytest.raises(RuntimeError, match="already in use"), running_server():
        pass

    server.connect_as_admin().close()
