"""Administrator commands. Run them from backend/:

    uv run python -m app.admin create-user alice --lrn 123456789012
    uv run python -m app.admin reset-password alice

In Docker:

    docker compose exec backend python -m app.admin create-user alice
"""

import argparse
import logging
import sys

from sqlmodel import Session

from app import accounts
from app.db import engine

# Configure logging once at the entry point
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)

logger = logging.getLogger(__name__)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.admin")
    commands = parser.add_subparsers(dest="command", required=True)

    create = commands.add_parser("create-user", help="create an account")
    create.add_argument("username")
    create.add_argument("--lrn", help="the learner's 12-digit LRN (staff have none)")

    reset = commands.add_parser(
        "reset-password", help="give a user a new temporary password"
    )
    reset.add_argument("username")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run one command. Returns the exit code: 0 on success, 1 if it was refused."""
    args = _build_parser().parse_args(argv)
    try:
        with Session(engine) as session:
            if args.command == "create-user":
                password = accounts.create_user(session, args.username, args.lrn)
                logger.info(f"Created the user {args.username!r}.")
            else:
                password = accounts.reset_password(session, args.username)
                logger.info(
                    f"Reset the password of {args.username!r}. Every session ended, and any "
                    "Google link was removed."
                )
    except accounts.AccountError as error:
        print(f"error: {error}", file=sys.stderr)
        logger.exception(error)
        return 1

    # Printed only on success, and only once: the database keeps just a hash.
    print(f"Temporary password (shown once): {password}")
    logger.info("Temporary password generated.")
    logger.info("The user must choose a new password at the first login.")
    return 0


# Runs only when started with `python -m app.admin`, not when imported (the tests do).
if __name__ == "__main__":
    sys.exit(main())
