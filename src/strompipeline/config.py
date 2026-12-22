"""Configuration, read from environment variables with the prefix STROM or from a .env file."""

from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="STROM_", env_file=".env", extra="ignore")

    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "strom"
    db_user: str = "strom"
    db_password: SecretStr = SecretStr("")
    db_sslmode: str = "prefer"

    landing_uri: str = "landing"
    project_dir: Path = Path()

    http_timeout_seconds: float = 60.0
    http_max_attempts: int = 6

    @property
    def dbt_dir(self) -> Path:
        return self.project_dir / "transform"

    @property
    def sql_dir(self) -> Path:
        return self.project_dir / "sql"

    @property
    def locations_csv(self) -> Path:
        return self.dbt_dir / "seeds" / "weather_locations.csv"

    def dbt_env(self) -> dict[str, str]:
        """Pass the effective settings to dbt, including values that came from the .env file."""
        return {
            "STROM_DB_HOST": self.db_host,
            "STROM_DB_PORT": str(self.db_port),
            "STROM_DB_NAME": self.db_name,
            "STROM_DB_USER": self.db_user,
            "STROM_DB_PASSWORD": self.db_password.get_secret_value(),
            "STROM_DB_SSLMODE": self.db_sslmode,
        }
