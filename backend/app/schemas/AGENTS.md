# app/schemas — request and response shapes

Pydantic models for what crosses HTTP. Imports only `app.core`; `app.models`
is a sibling it never imports (`make architecture`) — a response is built
from an ORM object by `model_validate` with `from_attributes=True`, not by
importing the model class.

## Rules

- A response model lists its fields explicitly. Nothing is returned because
  it happens to be on the ORM object: `raw_data`, password hashes and tokens
  stay out unless a field is added for them on purpose.
- A response computed from a service result rather than one ORM row gets a
  small constructor on the schema (`BalanceResponse.of(...)`), so the mapping
  lives with the shape it produces.
- Validation that belongs to the request's *shape* (types, lengths, enums)
  lives here. A rule that needs its own `ErrorCode` — or the database — is
  checked in the service and raised as a typed error, because a schema
  failure only ever reports the generic `request_validation_failed`.
- Field names in requests and responses are the API contract: renaming one is
  a breaking change for any client.
