from __future__ import annotations

import itertools
from pathlib import Path

import pytest

from ases_engine.contract import validate_response
from ases_engine.engine import Engine

# Smallest valid files of each type (test fixtures, not real evidence).
PNG_1X1 = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)
PDF_MIN = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


class Client:
    """Test helper that speaks contract v1 to an Engine instance."""

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace
        self.engine = Engine(workspace)
        self._ids = itertools.count(1)

    def call(self, command: str, **params: object) -> dict:
        response = self.engine.handle(
            {"contract_version": "1.0", "request_id": f"t{next(self._ids)}", "command": command, "params": params}
        )
        assert validate_response(response) == []
        return response

    def ok(self, command: str, **params: object) -> dict:
        response = self.call(command, **params)
        assert response["status"] == "ok", response
        return response["data"]

    def fail(self, command: str, code: str, **params: object) -> dict:
        response = self.call(command, **params)
        assert response["status"] == "error", response
        assert response["error"]["code"] == code, response
        return response["error"]

    def reopen(self) -> "Client":
        self.engine.close()
        return Client(self.workspace)

    def close(self) -> None:
        self.engine.close()


@pytest.fixture
def client(tmp_path: Path):
    c = Client(tmp_path / "workspace")
    yield c
    c.close()


@pytest.fixture
def project(client: Client) -> dict:
    return client.ok("project.create", name="Proyecto de prueba", client={"name": "Cliente de prueba"})


@pytest.fixture
def png_file(tmp_path: Path) -> Path:
    path = tmp_path / "foto.png"
    path.write_bytes(PNG_1X1)
    return path


@pytest.fixture
def pdf_file(tmp_path: Path) -> Path:
    path = tmp_path / "factura.pdf"
    path.write_bytes(PDF_MIN)
    return path
