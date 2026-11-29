import os
from pydantic_settings import BaseSettings
from typing import Optional, List, Union
from pydantic import field_validator


class Settings(BaseSettings):
    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    DEBUG: bool = True
    ENVIRONMENT: str = "development"
    
    # CORS - accepts comma-separated string or list
    CORS_ORIGINS: Union[str, List[str]] = "http://localhost:5173,http://localhost:8888,http://localhost:3000"
    
    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, v):
        if isinstance(v, str):
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        if isinstance(v, list):
            return v
        return ["http://localhost:5173", "http://localhost:8888", "http://localhost:3000"]
    
    @property
    def cors_origins_list(self) -> List[str]:
        """Get CORS origins as a list."""
        if isinstance(self.CORS_ORIGINS, str):
            return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]
        return self.CORS_ORIGINS
    
    # Redis (for caching)
    REDIS_URL: Optional[str] = None
    CACHE_TTL_SECONDS: int = 180  # 3 minutes
    
    # Database (PostgreSQL)
    DATABASE_URL: Optional[str] = None
    DATABASE_POOL_SIZE: int = 5
    DATABASE_MAX_OVERFLOW: int = 10
    
    # News API Keys
    NEWSAPI_KEY: Optional[str] = None
    GUARDIAN_API_KEY: Optional[str] = None
    MEDIASTACK_API_KEY: Optional[str] = None
    NYTIMES_API_KEY: Optional[str] = None
    
    # NVIDIA NIM (for AI generation)
    NVIDIA_NIM_API_KEY: Optional[str] = None
    NVIDIA_NIM_API_URL: str = "https://integrate.api.nvidia.com/v1/chat/completions"
    DEFAULT_MODEL: str = "mistralai/mistral-large-4-1t-a52b"

    # Sanity (for auth)
    
    # Sanity (for auth)
    SANITY_PROJECT_ID: Optional[str] = None
    SANITY_API_TOKEN: Optional[str] = None
    SANITY_DATASET: str = "production"
    
    # Supabase
    SUPABASE_URL: Optional[str] = None
    SUPABASE_ANON_KEY: Optional[str] = None
    
    # JWT — no insecure default; must be set explicitly in .env
    JWT_SECRET: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRY_HOURS: int = 24
    
    # Rate limiting
    RATE_LIMIT_DEFAULT: str = "100/minute"
    RATE_LIMIT_NEWS: str = "30/minute"
    RATE_LIMIT_AI: str = "10/minute"
    
    # Image upload
    UPLOAD_FOLDER: str = "uploads/images"
    MAX_FILE_SIZE: int = 10485760  # 10MB
    
    class Config:
        env_file = ".env"
        case_sensitive = True


settings = Settings()