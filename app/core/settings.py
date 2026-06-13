import os
from dataclasses import dataclass


def _load_dotenv(path: str = ".env") -> None:
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as file:
        for line in file:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


@dataclass(frozen=True)
class Settings:
    username: str = os.getenv("MANAGEBOARD_USERNAME", "admin")
    password_hash: str = os.getenv("MANAGEBOARD_PASSWORD_HASH", "")
    secret_key: str = os.getenv("MANAGEBOARD_SECRET_KEY", "dev-only-change-me")
    session_max_age: int = int(os.getenv("MANAGEBOARD_SESSION_MAX_AGE", "86400"))
    env: str = os.getenv("MANAGEBOARD_ENV", "development")

    @property
    def secure_cookie(self) -> bool:
        return self.env.lower() == "production"


settings = Settings()
