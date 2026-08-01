from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from app.config import Settings, get_settings
from app.database import Base, build_engine, build_session_factory
from app.models import User
from app.routers import admin, auth, branches, members, plugin, reagents, stats
from app.security import hash_password, verify_password


def create_app(settings: Settings | None = None) -> FastAPI:
    active_settings = settings or get_settings()
    engine = build_engine(active_settings.database_url)
    session_factory = build_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        Base.metadata.create_all(engine)
        with session_factory() as db:
            administrator = db.scalar(select(User).where(User.name == "admin"))
            if administrator is None:
                administrator = User(
                    name="admin",
                    campus="管理员",
                    password_hash=hash_password(active_settings.admin_password),
                    is_admin=True,
                )
                db.add(administrator)
            else:
                administrator.is_admin = True
                if not verify_password(active_settings.admin_password, administrator.password_hash):
                    administrator.password_hash = hash_password(active_settings.admin_password)
            db.commit()
        yield
        engine.dispose()

    app = FastAPI(
        title=active_settings.app_name,
        version="1.0.0",
        description="CHTNE 化学试剂管理系统 API",
        lifespan=lifespan,
    )
    app.state.settings = active_settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    prefix = active_settings.api_prefix
    app.include_router(auth.router, prefix=prefix)
    app.include_router(branches.router, prefix=prefix)
    app.include_router(reagents.router, prefix=prefix)
    app.include_router(members.router, prefix=prefix)
    app.include_router(admin.router, prefix=prefix)
    app.include_router(stats.router, prefix=prefix)
    app.include_router(plugin.router, prefix=prefix)

    @app.get(f"{prefix}/health", tags=["系统"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
