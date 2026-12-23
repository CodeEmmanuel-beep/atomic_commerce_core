from pydantic_settings import BaseSettings
from decimal import Decimal


class Settings(BaseSettings):
    DB_NAME: str
    DB_USER: str
    InternalStoreAuth: str
    InternalStoreAuth1: str
    ClientCredential: str
    ClientSecret: str
    Client_ID: str
    Audience: str
    Source: str
    Resource: str
    ALGORITHM: str
    SECRET_KEY: str
    DB_PASSWORD: str
    DB_HOST: str
    DB_PORT: int
    DATABASE_URL: str
    STRIPE_WEBHOOK_SECRET: str
    SYNC_DATABASE_URL: str
    REDIS_URL: str
    AWS_ENDPOINT_URL_S3: str
    AWS_ACCESS_KEY_ID: str
    AWS_SECRET_ACCESS_KEY: str
    AWS_REGION: str
    DOMAIN_NAME: str
    BUCKET: str
    Standard: str
    Premium: str
    Regular: str
    Standard_Price: Decimal
    Regular_Price: Decimal
    Premium_Price: Decimal
    Standard_Product: str
    Regular_Product: str
    Premium_Product: str
    STRIPE_SECRET_KEY: str

    model_config = {"env_file": ".env"}


settings = Settings(**{})
