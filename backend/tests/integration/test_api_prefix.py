"""The API and its documentation live only under /api/v1.

A single-page app shares the origin with the API and owns every other path,
so nothing of the backend may answer outside the prefix: not an endpoint
through a second mount, and not the Swagger UI, ReDoc or OpenAPI document
FastAPI serves at the root by default. The test client's base URL is
/api/v1 (`conftest.py`); the old root paths are reached with absolute URLs,
which bypass it.
"""

import pytest
from httpx import AsyncClient

from tests.helpers import TEST_ORIGIN

pytestmark = pytest.mark.asyncio(loop_scope="session")

API_PREFIX = "/api/v1"

# The pre-/api/v1 paths, one per setting that could put something back at the
# root: the router mount, then each documentation URL FastAPI configures
# separately (the OAuth2 redirect does not follow the Swagger UI's).
OLD_ROOT_PATHS = [
    pytest.param("POST", "/auth/login", id="endpoint"),
    pytest.param("GET", "/openapi.json", id="openapi-document"),
    pytest.param("GET", "/docs", id="swagger-ui"),
    pytest.param("GET", "/redoc", id="redoc"),
    pytest.param("GET", "/docs/oauth2-redirect", id="swagger-oauth2-redirect"),
]


@pytest.mark.parametrize(("method", "path"), OLD_ROOT_PATHS)
async def test_nothing_is_served_at_the_old_root_path(
    client: AsyncClient, method: str, path: str
):
    """The root belongs to the single-page app: the old path finds nothing."""
    response = await client.request(method, f"{TEST_ORIGIN}{path}")

    assert response.status_code == 404, response.text


async def test_the_api_documents_itself_under_the_prefix(client: AsyncClient):
    """The OpenAPI document and Swagger UI answer under the prefix, and the
    document lists only prefixed paths: it is what a client is generated from.
    """
    document = await client.get("/openapi.json")
    assert document.status_code == 200, document.text
    paths = document.json()["paths"]
    assert paths, "the OpenAPI document lists no paths"
    assert [p for p in paths if not p.startswith(f"{API_PREFIX}/")] == []

    swagger_ui = await client.get("/docs")
    assert swagger_ui.status_code == 200, swagger_ui.text
    # The page must fetch the document from where it now lives.
    assert f"{API_PREFIX}/openapi.json" in swagger_ui.text
