from logging.config import fileConfig
from sqlalchemy import create_engine
from alembic import context
from app.core.config import settings
from app.core.database import Base, build_engine_kwargs
import app.models.entities  # noqa: F401

config = context.config

# Respect explicit sqlalchemy.url overrides from test harnesses when set to a non-default URL;
# otherwise use DIRECT_DATABASE_URL (direct/session connection for Supabase) falling back to DATABASE_URL.
configured_url = (config.get_main_option("sqlalchemy.url") or "").strip()
default_ini_placeholder = "postgresql+psycopg://billcraft:billcraft@localhost:5432/billcraft"
effective_url = (
    configured_url
    if configured_url and configured_url != default_ini_placeholder
    else settings.effective_migration_database_url
)
# Escape '%' when writing back to Alembic's ConfigParser so percent-encoded passwords
# (e.g. %25, %2B, %40) never trigger ConfigParser interpolation errors.
config.set_main_option("sqlalchemy.url", effective_url.replace("%", "%%"))

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=effective_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    target_url, engine_kwargs = build_engine_kwargs(
        settings,
        url_override=effective_url,
        for_migrations=True,
    )
    connectable = create_engine(target_url, **engine_kwargs)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
