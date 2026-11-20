from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.core.config import settings

limiter = Limiter(key_func=get_remote_address)

app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    debug=settings.APP_DEBUG,
    docs_url="/docs" if settings.APP_ENV != "production" else None,
    redoc_url="/redoc" if settings.APP_ENV != "production" else None,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok", "env": settings.APP_ENV}


@app.get(f"{settings.API_V1_PREFIX}/ping", tags=["meta"])
def ping():
    return {"message": "pong"}


from app.api.v1 import auth as auth_router  # noqa: E402
from app.api.v1 import loans as loans_router  # noqa: E402
from app.api.v1 import mpesa as mpesa_router  # noqa: E402
from app.api.v1 import reports as reports_router  # noqa: E402
from app.api.v1 import members as members_router  # noqa: E402
from app.api.v1 import savings as savings_router  # noqa: E402
from app.api.v1 import users as users_router  # noqa: E402
from app.api.v1 import fees as fees_router  # noqa: E402
from app.api.v1 import transactions as transactions_router  # noqa: E402
from app.api.v1 import collections as collections_router  # noqa: E402

app.include_router(auth_router.router, prefix=settings.API_V1_PREFIX)
app.include_router(users_router.router, prefix=settings.API_V1_PREFIX)
app.include_router(members_router.router, prefix=settings.API_V1_PREFIX)
app.include_router(savings_router.router, prefix=settings.API_V1_PREFIX)
app.include_router(loans_router.router, prefix=settings.API_V1_PREFIX)
app.include_router(mpesa_router.router, prefix=settings.API_V1_PREFIX)
app.include_router(reports_router.router, prefix=settings.API_V1_PREFIX)
app.include_router(fees_router.router, prefix=settings.API_V1_PREFIX)
app.include_router(transactions_router.router, prefix=settings.API_V1_PREFIX)
app.include_router(collections_router.router, prefix=settings.API_V1_PREFIX)
