# app/api — HTTP routing

The top layer under `app.main`. It turns HTTP into one service call and the
result into a response schema; it holds no business rule.

## Rules

- **A handler is thin**: bind the path ids to the log context
  (`structlog.contextvars.bind_contextvars(account_id=...)`), call one service
  function, return a schema. Anything that decides something belongs in
  `app/services`.
- **No queries here.** A router never imports `sqlalchemy` (`make
  architecture`): reading a row by id goes through `app/services/ownership.py`,
  which scopes it to the caller.
- Auth is `Depends(get_current_user)` (`dependencies.py`); admin-only routes
  use `Depends(check_admin_permission)`. The session is `Depends(get_session)`.
  The exception is `/auth/refresh` and `/auth/logout`: the httpOnly refresh
  cookie is their proof of the session, not the access token (ADR-0007), and
  the cookie is set and cleared only by `v1/auth.py`.
- A handler that needs the current day takes `Depends(get_today)`, which a
  test overrides; no service asks a clock for it.
- Errors are raised by the services as typed `AppError`s; `errors.py` turns
  them into the one response envelope (`ErrorResponse`, declared on
  `v1_router` as every operation's `default` response) and logs them. A
  handler neither catches them nor builds an error response itself, and
  declares no error `responses=` of its own.
- A handler's function name is its OpenAPI operation id, and paths, query
  names and status codes are the API contract: changing any of them breaks
  clients. Call services through their module (`account_service.create_account`)
  so a handler and the service it calls can share a name.
- **Every endpoint lives under `/api/v1`.** A new router is added to
  `v1_router` in `app/api/__init__.py` and carries only its resource prefix
  (`/accounts`); `app.main` mounts `v1_router` once under `/api/v1`. Never
  mount a router on the app directly: the unprefixed paths belong to the
  single-page app on the same origin, and an old path must answer 404. The
  documentation lives there too: `/api/v1/docs`, `/api/v1/redoc`,
  `/api/v1/openapi.json` (`tests/integration/test_api_prefix.py`).
- `middleware.py` binds `request_id`, `path` and `method` to every log line of
  the request and logs `http.request.finished` with its duration.
