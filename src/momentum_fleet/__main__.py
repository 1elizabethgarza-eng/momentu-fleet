"""Entry point: ``python -m momentum_fleet`` (add ``--check`` to validate config without connecting)."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from . import config as config_mod
from . import logging_setup


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="momentum_fleet")
    parser.add_argument("--check", action="store_true", help="validate configuration and database, then exit")
    args = parser.parse_args(argv)

    try:
        cfg = config_mod.load(Path.cwd())
    except config_mod.ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    logging_setup.setup(cfg.db_path.parent / "logs", secrets=(cfg.token,))
    log = logging.getLogger("momentum_fleet")
    for w in cfg.warnings:
        log.warning(w)
    log.info("Starting %r", cfg)

    if args.check:
        from .db.connection import Database

        async def check() -> None:
            db = await Database.open(cfg.db_path)
            log.info("Database OK at schema version %d", await db.schema_version())
            await db.close()

        asyncio.run(check())
        return 0

    from .bot import MomentumBot

    bot = MomentumBot(cfg)
    bot.run(cfg.token, log_handler=None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
