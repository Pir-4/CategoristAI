"""The OpenAPI document tells the truth about errors.

The frontend's client is generated from the document (ADR-0006), so what it
says an error looks like is what the UI's types say. Every operation declares
the one envelope, `ErrorResponse`, as its `default` response, and nothing
declares FastAPI's own 422 `HTTPValidationError`, which the API never sends.
The body an error actually carries has exactly the keys the document lists.
"""

import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio(loop_scope="session")

ENVELOPE_REF = "#/components/schemas/ErrorResponse"


async def _document(client: AsyncClient) -> dict:
    response = await client.get("/openapi.json")
    assert response.status_code == 200, response.text
    return response.json()


async def test_every_operation_declares_the_error_envelope(client: AsyncClient):
    document = await _document(client)

    undeclared = [
        f"{method.upper()} {path}"
        for path, operations in document["paths"].items()
        for method, operation in operations.items()
        if operation["responses"]
        .get("default", {})
        .get("content", {})
        .get("application/json", {})
        .get("schema", {})
        .get("$ref")
        != ENVELOPE_REF
    ]
    assert undeclared == []
    assert "HTTPValidationError" not in document["components"]["schemas"]


# One refusal per handler that a client meets every day: the validation
# handler and the AppError handler build their bodies separately.
ERRORS = [
    pytest.param({}, 422, id="request-validation"),
    pytest.param(
        {"login": "no-such-login", "password": "wrong-password"},
        401,
        id="app-error",
    ),
]


@pytest.mark.parametrize(("body", "status"), ERRORS)
async def test_an_error_body_is_exactly_the_documented_envelope(
    client: AsyncClient, body: dict, status: int
):
    envelope = (await _document(client))["components"]["schemas"][
        "ErrorResponse"
    ]

    response = await client.post("/auth/login", json=body)

    assert response.status_code == status, response.text
    assert set(response.json()) == set(envelope["properties"])
    assert set(envelope["required"]) == set(envelope["properties"])
