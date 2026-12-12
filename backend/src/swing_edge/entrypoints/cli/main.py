"""`swing-edge` command line. Commands parse input, call one function, report the result."""

import typer

from swing_edge.core.config import get_settings
from swing_edge.core.log import configure_logging, get_logger
from swing_edge.infrastructure.persistence import migrations

app = typer.Typer(help="Swing Edge command line.", no_args_is_help=True)
db_app = typer.Typer(help="Database commands.", no_args_is_help=True)
app.add_typer(db_app, name="db")


@app.callback()
def _setup() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, json=settings.log_json)


@db_app.command("upgrade")
def db_upgrade(revision: str = typer.Argument("head", help="Target revision.")) -> None:
    """Create or update the database schema."""
    migrations.upgrade(get_settings().database_url, revision)
    get_logger(__name__).info("db_upgraded", revision=revision)
