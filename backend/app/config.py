from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "sqlite:///./moneyflow.db"
    jwt_secret: str = "development-only-change-me"
    access_token_minutes: int = 60
    environment: str = "development"
    seed_demo_data: bool = False
    cors_origins: str = "http://localhost:3000,https://samuelsudeepayyala.github.io"
    # Linking banks stays off until the keys and at least one allowed email are set.
    plaid_client_id: str = ""
    plaid_secret: str = ""
    plaid_env: Literal["sandbox", "production"] = "sandbox"
    bank_link_emails: str = ""
    app_url: str = "https://samuelsudeepayyala.github.io/money-management/"
    render_external_url: str = ""  # Render sets this itself.
    encryption_key: str = Field(default="", validation_alias="MONEYFLOW_ENCRYPTION_KEY")

    @property
    def allowed_origins(self) -> list[str]:
        origins = [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]
        production_origin = "https://samuelsudeepayyala.github.io"
        return origins if production_origin in origins else [*origins, production_origin]

    @property
    def bank_link_allowed(self) -> set[str]:
        return {email.strip().lower() for email in self.bank_link_emails.split(",") if email.strip()}

    @property
    def bank_link_ready(self) -> bool:
        return bool(self.plaid_client_id and self.plaid_secret and self.bank_link_allowed)

    @property
    def sqlalchemy_database_url(self) -> str:
        """Use the installed Psycopg 3 driver for generic Postgres URLs."""
        if self.database_url.startswith("postgres://"):
            return self.database_url.replace("postgres://", "postgresql+psycopg://", 1)
        if self.database_url.startswith("postgresql://"):
            return self.database_url.replace("postgresql://", "postgresql+psycopg://", 1)
        return self.database_url

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")


settings = Settings()
