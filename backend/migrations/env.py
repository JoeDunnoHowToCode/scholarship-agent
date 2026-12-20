from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.features.auth import models as auth_models
from app.features.costs import models as cost_models  # noqa: F401
from app.features.discovery import models as discovery_models  # noqa: F401
from app.features.matching import models as match_models  # noqa: F401
from app.features.notifications import models as notification_models  # noqa: F401
from app.features.pipeline import models as pipeline_models  # noqa: F401
from app.features.profiles import models as profile_models  # noqa: F401

# 載入資料表類別，Base.metadata 才認得它們
from app.features.scholarships import models as scholarship_models  # noqa: F401
from app.features.search import models as search_models  # noqa: F401
from app.features.search_misses import models as search_miss_models  # noqa: F401
from app.features.settings import models as settings_models  # noqa: F401
from app.features.sources import models as source_models  # noqa: F401
from app.shared.db import Base
from app.shared.settings import settings

_REGISTERED_MODELS = (auth_models,)

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# 連線字串從 app 的設定讀，不寫死在 alembic.ini
config.set_main_option("sqlalchemy.url", settings.database_url)

# autogenerate 會比對 Base.metadata 和資料庫，找出要新增或修改的表
target_metadata = Base.metadata

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
