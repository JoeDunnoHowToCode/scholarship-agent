from logging.config import fileConfig
from pathlib import Path

from alembic import context
from alembic.util import CommandError
from sqlalchemy import engine_from_config, make_url, pool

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


def block_real_db_in_worktree() -> None:
    """worktree 裡不准改本機真實資料庫 scholar（ADR-166）：main 還在用舊欄位，先改會讓它壞掉。"""
    # git worktree 的 .git 是檔案；main checkout 與 CI 的 .git 是資料夾
    in_worktree = (Path(__file__).resolve().parents[2] / ".git").is_file()
    url = make_url(settings.database_url)
    # 沒寫主機時，PostgreSQL 會連本機
    is_real_db = url.database == "scholar" and url.host in (None, "localhost", "127.0.0.1", "::1")
    if not (in_worktree and is_real_db):
        return
    try:
        context.get_revision_argument()
    except KeyError:
        return  # 只有 upgrade、downgrade、stamp 帶目標版本；沒有的（例如 current）不會改資料表
    raise CommandError(
        "worktree 不能對本機真實資料庫 scholar 套用遷移（ADR-166）。\n"
        "請改用另開的測試資料庫（<編號> 換成 issue 編號），在 backend/ 執行：\n"
        "  docker compose -p scholarship-agent exec postgres createdb -U scholar scholar_t<編號>\n"
        "  DATABASE_URL=postgresql+psycopg://scholar:scholar@localhost:5432/scholar_t<編號>"
        " uv run alembic upgrade head\n"
        "真實資料庫等 PR 合併後，在 main checkout 套用。"
    )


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
    block_real_db_in_worktree()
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
