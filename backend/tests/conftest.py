import asyncio
import os
import shutil
import sys
from pathlib import Path

os.environ["DATABASE_URL"] = "sqlite:///./test_iris.db"
os.environ["STORAGE_BACKEND"] = "local"
os.environ["LOCAL_STORAGE_DIR"] = "./test_storage_iris"

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
import pytest

from app.core.config import settings
from app.db.seed import seed_database
from app.db.session import Base, SessionLocal, engine
from app.main import app


class SyncASMIClient:
    """Socket-free synchronous wrapper around httpx.ASGITransport."""

    def __init__(self, asgi_app):
        self.asgi_app = asgi_app

    def request(self, method: str, url: str, **kwargs) -> httpx.Response:
        async def _do():
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self.asgi_app),
                base_url="http://testserver",
            ) as client:
                return await client.request(method, url, **kwargs)

        return asyncio.run(_do())

    def get(self, url: str, **kwargs) -> httpx.Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs) -> httpx.Response:
        return self.request("POST", url, **kwargs)


@pytest.fixture(scope="session", autouse=True)
def setup_test_env():
    settings.STORAGE_BACKEND = "local"
    settings.LOCAL_STORAGE_DIR = "./test_storage_iris"
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_database(db)
    yield
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    for p in [Path("test_iris.db"), Path("t.db")]:
        if p.exists():
            p.unlink()
    storage_dir = Path("test_storage_iris")
    if storage_dir.exists():
        shutil.rmtree(storage_dir)


@pytest.fixture(scope="session")
def client() -> SyncASMIClient:
    return SyncASMIClient(app)
