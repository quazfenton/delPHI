"""
delPHI Oracle - Enhanced Configuration Management
Pydantic v2 based configuration with proper secret handling
"""

import os
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field, validator, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from pathlib import Path
import yaml


class NitterConfig(BaseModel):
    """Nitter instance configuration"""
    instances: List[str] = Field(
        default_factory=lambda: [
            "https://nitter.net",
            "https://nitter.lol",
            "https://nitter.lu"
        ]
    )
    self_hosted: Dict[str, Any] = Field(
        default_factory=lambda: {
            "enabled": False,
            "url": "http://localhost:8080",
            "auth_tokens": []
        }
    )
    max_retries: int = Field(default=3, ge=1, le=10)
    timeout: int = Field(default=15, ge=5, le=60)
    
    @validator('instances')
    def validate_instances(cls, v):
        """Validate Nitter instance URLs"""
        if not v:
            raise ValueError("At least one Nitter instance must be configured")
        for url in v:
            if not url.startswith(('http://', 'https://')):
                raise ValueError(f"Invalid URL format: {url}")
        return v


class StorageConfig(BaseModel):
    """Database and storage configuration"""
    sqlite_db: str = Field(default="data/delPHI.db")
    redis_url: str = Field(default="redis://localhost:6379/0")
    chroma_persist_dir: str = Field(default="data/vectors")
    
    @validator('sqlite_db')
    def validate_sqlite_path(cls, v):
        """Ensure SQLite path is valid"""
        path = Path(v)
        # Don't create file, just validate directory exists or can be created
        return v


class LLMConfig(BaseModel):
    """LLM provider configuration"""
    preferred_provider: str = Field(default="auto")  # auto, openai, ollama, anthropic, gemini
    ollama_base_url: str = Field(default="http://localhost:11434")
    ollama_model: str = Field(default="llama3.1")
    openai_model: str = Field(default="gpt-4o-mini")
    anthropic_model: str = Field(default="claude-3-sonnet-20240229")
    gemini_model: str = Field(default="gemini-pro")


class APIKeysConfig(BaseModel):
    """API keys with secret handling"""
    openai: Optional[SecretStr] = Field(default=None)
    anthropic: Optional[SecretStr] = Field(default=None)
    gemini: Optional[SecretStr] = Field(default=None)
    twitter_bearer: Optional[SecretStr] = Field(default=None)
    mastodon_token: Optional[SecretStr] = Field(default=None)
    bluesky_identifier: Optional[str] = Field(default=None)
    bluesky_password: Optional[SecretStr] = Field(default=None)
    jwt_secret: Optional[SecretStr] = Field(default=None)
    
    def get_secret(self, key: str) -> Optional[str]:
        """Get secret value safely"""
        value = getattr(self, key, None)
        if isinstance(value, SecretStr):
            return value.get_secret_value()
        return value


class SecurityConfig(BaseModel):
    """Security configuration"""
    require_auth: bool = Field(default=False)
    allowed_origins: List[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://localhost:8000"]
    )
    jwt_expiry_hours: int = Field(default=24, ge=1, le=168)
    rate_limit_enabled: bool = Field(default=True)
    rate_limit_default: int = Field(default=60, ge=10, le=1000)  # requests per minute


class SchedulerConfig(BaseModel):
    """Scheduler configuration"""
    enabled: bool = Field(default=True)
    check_interval_seconds: int = Field(default=30, ge=10, le=300)
    max_retries: int = Field(default=3, ge=1, le=10)


class AnalyticsConfig(BaseModel):
    """Analytics configuration"""
    enabled: bool = Field(default=True)
    prediction_confidence_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    default_analysis_days: int = Field(default=30, ge=7, le=365)


class DelPHIConfig(BaseSettings):
    """
    Main delPHI configuration class.
    
    Loads from:
    1. YAML config file
    2. Environment variables (DELPHI_* prefix)
    3. Default values
    """
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        case_sensitive=False,
        extra="ignore"
    )
    
    # App settings
    app_name: str = Field(default="delPHI Oracle")
    app_version: str = Field(default="3.0.0")
    debug: bool = Field(default=False)
    production: bool = Field(default=False)
    port: int = Field(default=8000, ge=1, le=65535)
    host: str = Field(default="0.0.0.0")
    
    # Sub-configs
    nitter: NitterConfig = Field(default_factory=NitterConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    api_keys: APIKeysConfig = Field(default_factory=APIKeysConfig)
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    scheduler: SchedulerConfig = Field(default_factory=SchedulerConfig)
    analytics: AnalyticsConfig = Field(default_factory=AnalyticsConfig)
    
    # Directories
    data_dir: str = Field(default="data")
    media_dir: str = Field(default="media")
    exports_dir: str = Field(default="exports")
    logs_dir: str = Field(default="logs")
    
    @validator('data_dir', 'media_dir', 'exports_dir', 'logs_dir')
    def validate_directories(cls, v):
        """Ensure directories exist"""
        path = Path(v)
        path.mkdir(parents=True, exist_ok=True)
        return str(path)
    
    def ensure_directories(self):
        """Create all required directories"""
        for dir_attr in ['data_dir', 'media_dir', 'exports_dir', 'logs_dir']:
            dir_path = Path(getattr(self, dir_attr))
            dir_path.mkdir(parents=True, exist_ok=True)
    
    def is_llm_key_configured(self, provider: str) -> bool:
        """Check if LLM provider has API key configured"""
        key_map = {
            'openai': 'openai',
            'anthropic': 'anthropic',
            'gemini': 'gemini'
        }
        key_name = key_map.get(provider)
        if not key_name:
            return False
        
        key = self.api_keys.get_secret(key_name)
        return key is not None and len(key) > 0
    
    def get_llm_key(self, provider: str) -> Optional[str]:
        """Get LLM API key for provider"""
        return self.api_keys.get_secret(provider)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert config to dict (without secrets)"""
        return {
            'app_name': self.app_name,
            'app_version': self.app_version,
            'debug': self.debug,
            'production': self.production,
            'port': self.port,
            'nitter': {
                'instances': self.nitter.instances,
                'max_retries': self.nitter.max_retries,
                'timeout': self.nitter.timeout
            },
            'storage': {
                'sqlite_db': self.storage.sqlite_db,
                'redis_url': self.storage.redis_url,
                'chroma_persist_dir': self.storage.chroma_persist_dir
            },
            'llm': {
                'preferred_provider': self.llm.preferred_provider,
                'ollama_model': self.llm.ollama_model
            },
            'security': {
                'require_auth': self.security.require_auth,
                'rate_limit_enabled': self.security.rate_limit_enabled
            },
            'scheduler': {
                'enabled': self.scheduler.enabled,
                'check_interval': self.scheduler.check_interval_seconds
            }
        }
    
    def get(self, key: str, default: Any = None) -> Any:
        """
        Get config value by key (for backward compatibility).
        
        Args:
            key: Configuration key (e.g., 'media_dir', 'mastodon.instance_url')
            default: Default value if key not found
        
        Returns:
            Configuration value or default
        """
        # Direct attribute access
        if hasattr(self, key):
            return getattr(self, key, default)
        
        # Nested access (e.g., 'mastodon.instance_url')
        if '.' in key:
            parts = key.split('.')
            value = self
            for part in parts:
                if isinstance(value, dict):
                    value = value.get(part, default)
                elif hasattr(value, part):
                    value = getattr(value, part, default)
                else:
                    return default
            return value
        
        return default


def load_config(config_path: str = "config.yaml") -> DelPHIConfig:
    """
    Load configuration from YAML file with environment variable overrides.
    
    Args:
        config_path: Path to YAML config file
    
    Returns:
        DelPHIConfig instance
    """
    config_data = {}
    
    # Load from YAML if exists
    yaml_path = Path(config_path)
    if yaml_path.exists():
        with open(yaml_path, 'r') as f:
            yaml_data = yaml.safe_load(f)
            if yaml_data:
                config_data.update(yaml_data)
    
    # Process environment variable substitutions
    def process_env_vars(obj):
        if isinstance(obj, dict):
            return {k: process_env_vars(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [process_env_vars(item) for item in obj]
        elif isinstance(obj, str) and obj.startswith("${") and obj.endswith("}"):
            env_var = obj[2:-1]
            return os.getenv(env_var, obj)
        return obj
    
    config_data = process_env_vars(config_data)
    
    # Create config instance
    config = DelPHIConfig(**config_data)
    
    # Ensure directories exist
    config.ensure_directories()
    
    return config


# Global config instance
config = None


def get_config() -> DelPHIConfig:
    """Get global config instance, loading if necessary"""
    global config
    if config is None:
        config = load_config()
    return config


def reload_config() -> DelPHIConfig:
    """Reload configuration from file"""
    global config
    config = load_config()
    return config


# Utility functions
def validate_config(config: DelPHIConfig) -> List[str]:
    """
    Validate configuration and return list of warnings.
    
    Returns:
        List of warning messages
    """
    warnings = []
    
    # Check LLM providers
    if not config.is_llm_key_configured('openai'):
        warnings.append("OpenAI API key not configured - AI rewording will use fallback")
    
    # Check Nitter instances
    if len(config.nitter.instances) < 2:
        warnings.append("Only one Nitter instance configured - no failover available")
    
    # Check security in production
    if config.production:
        if not config.api_keys.get_secret('jwt_secret'):
            warnings.append("JWT secret not configured in production - security risk")
        if not config.security.require_auth:
            warnings.append("Authentication not required in production - security risk")
    
    return warnings


# Initialize on module load
try:
    config = load_config()
    warnings = validate_config(config)
    if warnings:
        print("Configuration warnings:")
        for w in warnings:
            print(f"  - {w}")
except Exception as e:
    print(f"Failed to load configuration: {e}")
    config = DelPHIConfig()
