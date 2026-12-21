"""Every JSON request body refuses a field it does not know.

An unknown field silently ignored is a client believing it wrote something
it did not: a renamed field, a typo, or `status` sent to a Transaction whose
Status now follows its Category. So each request schema is `extra="forbid"`
and the unknown field is a 422.

The table is read from the app's own OpenAPI document, so an endpoint added
later joins it without anyone remembering to list it. `additionalProperties:
false` is what Pydantic publishes for `extra="forbid"` and what FastAPI then
enforces: one switch behind both, so the document is the seam, and it is the
contract a client reads. This file holds no database test; it sits in
`tests/integration/` only because it imports the app (`docs/testing.md` §8).
Multipart bodies (the statement upload) are form fields FastAPI builds from
the endpoint's parameters, not a schema of ours, and are left out.
"""

import pytest

from app.main import app

_DOCUMENT = app.openapi()
_JSON = "application/json"


def _json_bodies() -> dict[str, str]:
    """`"METHOD /path"` -> the component name of its JSON request body."""
    bodies = {}
    for path, operations in _DOCUMENT["paths"].items():
        for method, operation in operations.items():
            content = operation.get("requestBody", {}).get("content", {})
            if _JSON in content:
                ref = content[_JSON]["schema"]["$ref"]
                bodies[f"{method.upper()} {path}"] = ref.rsplit("/", 1)[-1]
    return bodies


REQUEST_BODIES = _json_bodies()


@pytest.mark.parametrize("endpoint", sorted(REQUEST_BODIES))
def test_a_request_body_refuses_an_unknown_field(endpoint: str):
    """An unknown field in this endpoint's body is a 422, never dropped."""
    # Given the body schema this endpoint publishes.
    schema = _DOCUMENT["components"]["schemas"][REQUEST_BODIES[endpoint]]

    # Then it admits no field beyond its own.
    assert schema.get("additionalProperties") is False, (
        f"{endpoint}: {REQUEST_BODIES[endpoint]} ignores unknown fields"
    )
