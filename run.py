"""Launch script for LogWatch server with pre-flight MySQL verification."""

import sys

import uvicorn

from app.core.config import get_settings
from app.core.logging_config import setup_logging
from app.database.init_db import DatabaseInitializationError, initialize_database


def main() -> int:
    settings = get_settings()
    setup_logging(level=settings.app_log_level)

    try:
        initialize_database(settings=settings, seed=True)
    except DatabaseInitializationError as exc:
        print("\n" + "=" * 72, file=sys.stderr)
        print("ERROR: LogWatch could not initialize MySQL database.", file=sys.stderr)
        print("=" * 72, file=sys.stderr)
        print(str(exc), file=sys.stderr)
        print("=" * 72 + "\n", file=sys.stderr)
        return 1

    uvicorn.run(
        "app.main:app",
        host=settings.app_host,
        port=settings.app_port,
        reload=False,
        log_level=settings.app_log_level.lower(),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
