"""Write the API's OpenAPI schema to frontend/src/shared/api/openapi.json (no server needed)."""

import json
import sys
from pathlib import Path

from swing_edge.core.config import Settings
from swing_edge.entrypoints.api.app import create_app


def main() -> None:
    target = Path(sys.argv[1])
    app = create_app(Settings(_env_file=None, db_url="sqlite:///:memory:"))  # type: ignore[call-arg]
    target.write_text(json.dumps(app.openapi(), indent=2) + "\n")


if __name__ == "__main__":
    main()
