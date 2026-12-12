"""Run Alembic migrations from code (used by the CLI and tests)."""

from alembic import command
from alembic.config import Config

from swing_edge.core.config import PROJECT_ROOT

ALEMBIC_INI = PROJECT_ROOT / "backend" / "alembic.ini"


def alembic_config(db_url: str) -> Config:
    config = Config(str(ALEMBIC_INI))
    # ConfigParser treats % as interpolation; escape it (passwords may contain %).
    config.set_main_option("sqlalchemy.url", db_url.replace("%", "%%"))
    return config


def upgrade(db_url: str, revision: str = "head") -> None:
    """Bring the database schema up to `revision`."""
    command.upgrade(alembic_config(db_url), revision)
