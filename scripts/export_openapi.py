import argparse
import hashlib
import json
import os
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from unipulse.api import create_app
from unipulse.config import Settings

DESTINATION = Path(__file__).resolve().parents[1] / "docs" / "openapi.json"


def openapi_bytes() -> bytes:
    names = {name.upper() for name in Settings.model_fields}
    environment = {name: value for name, value in os.environ.items() if name.upper() not in names}
    with (
        patch.dict(os.environ, environment, clear=True),
        TemporaryDirectory(prefix="unipulse-openapi-") as temporary,
    ):
        root = Path(temporary)
        config = Settings(
            app_env="test",
            jwt_secret=secrets.token_urlsafe(48),
            database_path=root / "unused.sqlite3",
            document_root=root / "documents",
            model_cache_dir=root / "models",
            telemetry_backend="local",
        )
        app = create_app(config)
        schema: dict[str, object] = app.openapi()
        if any(root.iterdir()):
            raise RuntimeError("OpenAPI export initialized runtime state.")
        return (json.dumps(schema, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export or check deterministic UniPulse REST OpenAPI."
    )
    parser.add_argument("--check", action="store_true")
    arguments = parser.parse_args()
    content = openapi_bytes()
    if arguments.check:
        if not DESTINATION.is_file() or DESTINATION.read_bytes() != content:
            print(
                "OpenAPI drift: regenerate with uv run --no-sync python scripts/export_openapi.py"
            )
            return 1
    else:
        DESTINATION.write_bytes(content)
    print("OpenAPI SHA256 " + hashlib.sha256(content).hexdigest())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
