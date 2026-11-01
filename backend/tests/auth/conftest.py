from tempfile import TemporaryDirectory

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import BACKEND_DIRECTORY, Settings
from tests.auth.support import (
    AuthEnvironment,
    assert_owned_auth_database,
    clear_auth_records,
    migrate,
)


@pytest.fixture(scope="session")
def auth_database_url():
    configured = Settings()
    if configured.auth_test_database_url is None:
        pytest.skip(
            "Start scripts/dev_database.py to create the isolated authentication test database."
        )
    return configured.auth_test_database_url


@pytest_asyncio.fixture
async def auth_env(auth_database_url):
    engine = create_async_engine(auth_database_url.get_secret_value(), poolclass=NullPool)
    verified = False
    try:
        await assert_owned_auth_database(engine, auth_database_url)
        verified = True
        await migrate(auth_database_url, "upgrade", "head")
        await clear_auth_records(engine)
        cache = BACKEND_DIRECTORY.parent / ".cache"
        cache.mkdir(exist_ok=True)
        with TemporaryDirectory(prefix="auth-mail-", dir=cache) as mailbox:
            from pathlib import Path

            yield AuthEnvironment(auth_database_url, engine, Path(mailbox))
    finally:
        try:
            if verified:
                await clear_auth_records(engine)
        finally:
            await engine.dispose()
