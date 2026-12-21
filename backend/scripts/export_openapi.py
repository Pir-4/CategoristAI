"""Write the API's OpenAPI document to a file, without starting the server.

    uv run python -m scripts.export_openapi <output.json>

`make client` runs it with the frontend's generated-client directory as the
output. Run it as a module from backend/, so `app` imports the way it does
for the server and the tests.

The frontend generates its API types from this file (`make client`), so the
Pydantic schemas stay the one source of truth for the contract (ADR-0006).
`app.openapi()` builds the document from the routes alone: no database, no
running server, so this works in CI and in a hook. Importing the app still
loads the settings, so their variables must be set (the `.env` at the
repository root, or the environment in CI); their values never reach the
document.

The output is deterministic (sorted keys, fixed indent, one trailing newline):
`make client-check` regenerates it and fails on any git difference, and a
reordering that changed nothing must not count as one.
"""

import json
import sys
from pathlib import Path

from app.main import app


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("usage: python -m scripts.export_openapi <output.json>")
    output = Path(sys.argv[1])
    document = json.dumps(
        app.openapi(), indent=2, sort_keys=True, ensure_ascii=False
    )
    output.write_text(document + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
