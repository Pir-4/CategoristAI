"""User and auth test data: the values the suite sends and expects.

Kept next to `revolut_cases.py` for the same reason - defined once, used by
both layers, so a unit assertion and an integration assertion can never
drift apart.
"""

DEFAULT_PASSWORD = "auto_test_password"

# The complete public surface of a user. Asserted literally, never derived
# from ``UserRead.model_fields`` - a field added to the schema by mistake
# would then be "expected" by the very test meant to catch it.
USER_READ_FIELDS = frozenset({"id", "login", "created_at"})

# The refresh token's cookie (ADR-0007). Written out, not imported from the
# app: the name and the path are the contract the browser and the frontend
# rely on, so changing them in the app must break the suite.
REFRESH_COOKIE = "refresh_token"
REFRESH_COOKIE_PATH = "/api/v1/auth"
