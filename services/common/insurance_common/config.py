import os


def env(name: str, default: str) -> str:
    return os.getenv(name, default)


JWT_SECRET = env("JWT_SECRET", "dev-only-change-me-32-bytes-minimum!!")
JWT_ALG = "HS256"
ACCESS_TOKEN_MINUTES = int(env("ACCESS_TOKEN_MINUTES", "120"))

AUTH_URL = env("AUTH_URL", "http://localhost:8001")
POLICY_URL = env("POLICY_URL", "http://localhost:8002")
QUOTE_URL = env("QUOTE_URL", "http://localhost:8003")
CLAIMS_URL = env("CLAIMS_URL", "http://localhost:8004")
PAYMENT_URL = env("PAYMENT_URL", "http://localhost:8005")

CORS_ORIGINS = [o for o in env("CORS_ORIGINS", "http://localhost:5173").split(",") if o]
