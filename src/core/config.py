"""
delPHI Oracle - Core Configuration Module
Provides type-safe configuration management with environment variable support
"""

import os
import yaml
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, validator
from pydantic_settings import BaseSettings
from pathlib import Path

class NitterConfig(BaseModel):
    """Nitter instance configuration"""
    instances: List[str] = Field(default=[
        "https://nitter.net",
        "https://nitter.it", 
        "https://nitter.1d4.us"
    ])
    self_hosted: Dict[str, Any] = Field(default={
        "enabled": True,
        "url": "http://localhost:8080",
        "auth_tokens": []
    })
    max_retries: int = Field(default=3, ge=1, le=10)
    timeout: int = Field(default=15, ge=5, le=60)
    rate_limit_per_instance: int = Field(default=60, ge=10, le=300)
    backoff_factor: float = Field(default=1.5, ge=1.0, le=5.0)

class StorageConfig(BaseModel):
    """Database and storage configuration"""
    sqlite: Dict[str, str] = Field(default={"path": "data/delPHI.db"})
    elasticsearch: Dict[str, Any] = Field(default={
        "host": "http://localhost:9200",
        "index": "delPHI_posts",
        "timeout": 30
    })
    redis: Dict[str, Any] = Field(default={
        "url": "redis://localhost:6379/0",
        "ttl": 3600
    })
    neo4j: Dict[str, str] = Field(default={
        "uri": "bolt://localhost:7687",
        "user": "neo4j",
        "password": "delPHI2025"
    })

class ProcessingConfig(BaseModel):
    """Data processing configuration"""
    embedding_model: str = Field(default="sentence-transformers/all-MiniLM-L6-v2")
    batch_size: int = Field(default=32, ge=1, le=128)
    max_content_length: int = Field(default=2000, ge=100, le=10000)
    sentiment_threshold: float = Field(default=0.1, ge=0.0, le=1.0)
    topic_clustering: Dict[str, Any] = Field(default={
        "min_clusters": 3,
        "max_clusters": 20,
        "algorithm": "kmeans"
    })

class APIKeysConfig(BaseModel):
    """API keys configuration with environment variable support"""
    openai: Optional[str] = Field(default=None)
    x_bearer: Optional[str] = Field(default=None)
    x_consumer_key: Optional[str] = Field(default=None)
    x_consumer_secret: Optional[str] = Field(default=None)
    x_access_token: Optional[str] = Field(default=None)
    x_access_secret: Optional[str] = Field(default=None)
    mastodon_token: Optional[str] = Field(default=None)
    pixelfed_token: Optional[str] = Field(default=None)
    lemmy_jwt: Optional[str] = Field(default=None)

class IntegrationsConfig(BaseModel):
    """Third-party platform integrations"""
    mastodon: Dict[str, Any] = Field(default={
        "enabled": True,
        "instance": "https://mastodon.social"
    })
    pixelfed: Dict[str, Any] = Field(default={
        "enabled": True,
        "instance": "https://pixelfed.social"
    })
    lemmy: Dict[str, Any] = Field(default={
        "enabled": True,
        "instance": "https://lemmy.ml"
    })
    invidious: Dict[str, Any] = Field(default={
        "enabled": True,
        "instance": "https://invidious.io"
    })
    teddit: Dict[str, Any] = Field(default={
        "enabled": True,
        "instance": "https://teddit.net"
    })

class MonitoringConfig(BaseModel):
    """Monitoring and logging configuration"""
    prometheus: Dict[str, Any] = Field(default={
        "enabled": True,
        "port": 8001
    })
    logging: Dict[str, str] = Field(default={
        "level": "INFO",
        "format": "json",
        "file": "logs/delPHI.log"
    })

class AutomationConfig(BaseModel):
    """Automation settings"""
    aggregation_interval_hours: int = Field(default=48, ge=1, le=168)
    posting_interval_hours: int = Field(default=24, ge=1, le=72)
    media_collection_limit: int = Field(default=20, ge=5, le=100)
    thread_max_length: int = Field(default=280, ge=100, le=500)
    cross_post_platforms: List[str] = Field(default=["mastodon", "lemmy"])

class SecurityConfig(BaseModel):
    """Security and privacy settings"""
    api_key_required: bool = Field(default=False)
    rate_limiting: Dict[str, Any] = Field(default={
        "enabled": True,
        "requests_per_minute": 100
    })
    anonymization: Dict[str, bool] = Field(default={
        "hash_user_ids": True,
        "store_pii": False
    })

class DelPHIConfig(BaseSettings):
    """Main configuration class for delPHI Oracle"""

    app: Dict[str, Any] = Field(default={
        "name": "delPHI Oracle",
        "version": "5.0",
        "debug": False,
        "port": 8000
    })

    nitter: NitterConfig = Field(default_factory=NitterConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)
    processing: ProcessingConfig = Field(default_factory=ProcessingConfig)
    api_keys: APIKeysConfig = Field(default_factory=APIKeysConfig)
    integrations: IntegrationsConfig = Field(default_factory=IntegrationsConfig)
    monitoring: MonitoringConfig = Field(default_factory=MonitoringConfig)
    automation: AutomationConfig = Field(default_factory=AutomationConfig)
    security: SecurityConfig = Field(default_factory=SecurityConfig)

    class Config:
        env_file = ".env"
        env_nested_delimiter = "__"
        case_sensitive = False

    @validator('api_keys', pre=True)
    def load_api_keys_from_env(cls, v):
        """Load API keys from environment variables"""
        if isinstance(v, dict):
            for key, value in v.items():
                if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
                    env_var = value[2:-1]
                    v[key] = os.getenv(env_var)
        return v
    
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
    """Load configuration from YAML file with environment variable overrides"""
    
    config_file = Path(config_path)
    
    if config_file.exists():
        with open(config_file, 'r') as f:
            yaml_config = yaml.safe_load(f)
        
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
        
        yaml_config = process_env_vars(yaml_config)
        return DelPHIConfig(**yaml_config)
    else:
        # Return default configuration
        return DelPHIConfig()

# Global configuration instance
config = load_config()

# Utility functions for configuration access
def get_nitter_instances() -> List[str]:
    """Get list of available Nitter instances"""
    instances = config.nitter.instances.copy()
    if config.nitter.self_hosted["enabled"]:
        instances.insert(0, config.nitter.self_hosted["url"])
    return instances

def get_storage_path(filename: str) -> Path:
    """Get full path for storage file"""
    return Path(config.storage.sqlite["path"]).parent / filename

def is_integration_enabled(platform: str) -> bool:
    """Check if a platform integration is enabled"""
    integration = getattr(config.integrations, platform, None)
    return integration and integration.get("enabled", False)

def get_api_key(service: str) -> Optional[str]:
    """Get API key for a service"""
    return getattr(config.api_keys, service, None)
