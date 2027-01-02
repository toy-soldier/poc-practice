"""The FastAPI application: the middleware and the routers."""

from fastapi import FastAPI
from starlette.middleware.sessions import SessionMiddleware

from app import config
from app.routers import auth, google_auth

config.setup_logging()

# The application object. The endpoints are in app/routers/.
app = FastAPI()

# A signed cookie that carries a Google sign-in from its start to Google's answer.
# Only the Google endpoints use it. Without Google there is no SESSION_SECRET, so a
# throwaway key stands in.
app.add_middleware(
    SessionMiddleware,
    secret_key=config.SESSION_SECRET,
    session_cookie="google_sign_in",
    max_age=600,  # ten minutes to finish at Google
    same_site="lax",  # still sent when Google redirects the browser back
    https_only=config.PUBLIC_API_URL.startswith("https://"),
)

app.include_router(auth.router)
app.include_router(google_auth.public_router)
app.include_router(google_auth.router)
