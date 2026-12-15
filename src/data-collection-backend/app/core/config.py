import tempfile

from dotenv import load_dotenv
from pydantic_settings import BaseSettings

load_dotenv()


class Config(BaseSettings):
    app_name: str = "Data-Collection-Backend"
    debug: bool = False
    db_user: str = "postgres"
    db_password: str = "postgres"
    db_name: str = "slep"
    db_host: str = "postgres"
    db_port: int = 5432
    redis_url: str = "redis://redis:6379/0"
    s3_url: str = "http://s3:9000"
    # Adres S3 widoczny z przeglądarki; gdy pusty, budowany z hosta requestu (http://<host>:9000).
    s3_public_url: str | None = None
    s3_user: str = "minioadmin"
    s3_password: str = "minioadmin"
    s3_bucket: str = "slep-bucket"
    # Scratch space for worker tasks; the Docker image sets TMP_DIR=/tmp-dir.
    tmp_dir: str = tempfile.gettempdir()
    # Signs the access tokens; the default is for development only, set JWT_SECRET elsewhere.
    jwt_secret: str = "slep-data-collection-dev-secret-change-me-32+chars"
    access_token_minutes: int = 60
    refresh_token_days: int = 7

    @property
    def db_url(self) -> str:
        return f"postgresql+asyncpg://{self.db_user}:{self.db_password}@{self.db_host}:{self.db_port}/{self.db_name}"

    @property
    def db_url_sync(self) -> str:
        return f"postgresql+psycopg2://{self.db_user}:{self.db_password}@{self.db_host}:{self.db_port}/{self.db_name}"

config = Config()