"""Configuration Manager for AIAIC Platform Runtime.

Manages runtime configuration with support for YAML/JSON config files,
environment-specific overrides, and runtime reconfiguration.
"""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
from dataclasses import dataclass, field
from enum import Enum
import copy


class ConfigFormat(Enum):
    """Supported configuration formats."""
    JSON = "json"
    YAML = "yaml"


@dataclass
class ConfigSource:
    """Represents a configuration source."""
    path: Path
    format: ConfigFormat
    priority: int
    loaded: bool = False
    error: Optional[str] = None


@dataclass
class ConfigValidationResult:
    """Result of configuration validation."""
    valid: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    missing_keys: List[str] = field(default_factory=list)
    extra_keys: List[str] = field(default_factory=list)


@dataclass
class ServiceConfig:
    """Configuration for a single service."""
    name: str
    enabled: bool = True
    port: int = 8000
    host: str = "0.0.0.0"
    health_check_path: str = "/health"
    health_check_interval: int = 30
    retry_count: int = 3
    retry_delay: float = 1.0
    timeout: float = 30.0
    dependencies: List[str] = field(default_factory=list)
    environment: Dict[str, str] = field(default_factory=dict)


class ConfigurationManager:
    """Manages runtime configuration for the AIAIC platform.
    
    Responsibilities:
    - Load configuration from multiple sources (YAML/JSON)
    - Merge configurations with priority ordering
    - Validate configuration against schema
    - Support runtime reconfiguration
    - Provide typed access to configuration values
    """
    
    DEFAULT_CONFIG = {
        "platform": {
            "name": "AIAIC Platform",
            "version": "1.0.0",
            "environment": "development",
            "debug": False,
        },
        "runtime": {
            "max_workers": 4,
            "shutdown_timeout": 30,
            "health_check_interval": 30,
            "metrics_enabled": True,
            "log_level": "INFO",
        },
        "services": {
            "gateway": {
                "enabled": True,
                "port": 8000,
                "host": "0.0.0.0",
                "health_check_path": "/platform/health",
            },
            "core": {
                "enabled": True,
                "port": 3000,
                "host": "0.0.0.0",
                "health_check_path": "/health",
            },
            "sarathi": {
                "enabled": True,
                "port": 3001,
                "host": "0.0.0.0",
                "health_check_path": "/health",
            },
            "bridge": {
                "enabled": True,
                "port": 3002,
                "host": "0.0.0.0",
                "health_check_path": "/health",
            },
            "execution": {
                "enabled": True,
                "port": 3003,
                "host": "0.0.0.0",
                "health_check_path": "/health",
            },
            "bucket": {
                "enabled": True,
                "port": 3004,
                "host": "0.0.0.0",
                "health_check_path": "/health",
            },
        },
        "observability": {
            "metrics": {
                "enabled": True,
                "port": 9090,
                "path": "/metrics",
            },
            "logging": {
                "level": "INFO",
                "format": "json",
                "output": "stdout",
            },
            "health": {
                "aggregation_enabled": True,
                "check_interval": 30,
            },
        },
        "workers": {
            "max_concurrent": 10,
            "task_timeout": 300,
            "retry_policy": {
                "max_retries": 3,
                "backoff_factor": 2.0,
                "max_delay": 60.0,
            },
        },
    }
    
    REQUIRED_KEYS = [
        "platform.name",
        "platform.version",
        "platform.environment",
        "runtime.log_level",
    ]
    
    def __init__(self, config_dir: Optional[Path] = None):
        """Initialize ConfigurationManager.
        
        Args:
            config_dir: Directory containing configuration files.
                       Defaults to ./config
        """
        self.config_dir = config_dir or Path.cwd() / "config"
        self._config: Dict[str, Any] = copy.deepcopy(self.DEFAULT_CONFIG)
        self._sources: List[ConfigSource] = []
        self._watchers: List[Any] = []
        self._environment = "development"
    
    @property
    def environment(self) -> str:
        """Get current environment."""
        return self._environment
    
    @property
    def sources(self) -> List[ConfigSource]:
        """Get list of configuration sources."""
        return self._sources.copy()
    
    def load(self, environment: Optional[str] = None) -> ConfigValidationResult:
        """Load configuration from files.
        
        Loading order (last wins):
        1. config/base.yaml (base defaults)
        2. config/{environment}.yaml (environment-specific)
        3. config/local.yaml (local overrides, gitignored)
        
        Args:
            environment: Target environment (development/staging/production)
            
        Returns:
            ConfigValidationResult with validation status
        """
        self._environment = environment or "development"
        self._sources.clear()
        
        load_order = [
            ("base", ConfigFormat.YAML, 0),
            (self._environment, ConfigFormat.YAML, 1),
            ("local", ConfigFormat.YAML, 2),
        ]
        
        for name, fmt, priority in load_order:
            config_path = self.config_dir / f"{name}.{fmt.value}"
            source = ConfigSource(
                path=config_path,
                format=fmt,
                priority=priority
            )
            
            if config_path.exists():
                try:
                    config_data = self._load_file(config_path, fmt)
                    self._merge_config(config_data)
                    source.loaded = True
                except Exception as e:
                    source.error = str(e)
            
            self._sources.append(source)
        
        self._config["platform"]["environment"] = self._environment
        
        return self.validate()
    
    def _load_file(self, path: Path, fmt: ConfigFormat) -> Dict[str, Any]:
        """Load configuration from a file.
        
        Args:
            path: Path to configuration file
            fmt: File format
            
        Returns:
            Parsed configuration dictionary
        """
        content = path.read_text(encoding="utf-8")
        
        if fmt == ConfigFormat.JSON:
            return json.loads(content)
        elif fmt == ConfigFormat.YAML:
            try:
                import yaml
                return yaml.safe_load(content) or {}
            except ImportError:
                if content.strip().startswith("{"):
                    return json.loads(content)
                raise ImportError("PyYAML not installed. Install with: pip install pyyaml")
        
        raise ValueError(f"Unsupported format: {fmt}")
    
    def _merge_config(self, new_config: Dict[str, Any], target: Optional[Dict] = None) -> None:
        """Deep merge new configuration into existing.
        
        Args:
            new_config: New configuration to merge
            target: Target dictionary to merge into (defaults to self._config)
        """
        if target is None:
            target = self._config
        
        for key, value in new_config.items():
            if key in target and isinstance(target[key], dict) and isinstance(value, dict):
                self._merge_config(value, target[key])
            else:
                target[key] = value
    
    def validate(self) -> ConfigValidationResult:
        """Validate configuration against required schema.
        
        Returns:
            ConfigValidationResult with validation details
        """
        errors = []
        warnings = []
        missing = []
        
        for key_path in self.REQUIRED_KEYS:
            parts = key_path.split(".")
            current = self._config
            found = True
            
            for part in parts:
                if isinstance(current, dict) and part in current:
                    current = current[part]
                else:
                    found = False
                    break
            
            if not found:
                missing.append(key_path)
                errors.append(f"Required key missing: {key_path}")
        
        if self._config.get("runtime", {}).get("max_workers", 0) > 16:
            warnings.append("max_workers > 16 may cause resource contention")
        
        if self._config.get("platform", {}).get("debug", False):
            warnings.append("Debug mode is enabled - disable in production")
        
        return ConfigValidationResult(
            valid=len(errors) == 0,
            errors=errors,
            warnings=warnings,
            missing_keys=missing
        )
    
    def get(self, key_path: str, default: Any = None) -> Any:
        """Get configuration value by dot-notation path.
        
        Args:
            key_path: Dot-notation path (e.g., "runtime.log_level")
            default: Default value if key not found
            
        Returns:
            Configuration value or default
        """
        parts = key_path.split(".")
        current = self._config
        
        for part in parts:
            if isinstance(current, dict) and part in current:
                current = current[part]
            else:
                return default
        
        return current
    
    def set(self, key_path: str, value: Any) -> None:
        """Set configuration value by dot-notation path.
        
        Args:
            key_path: Dot-notation path (e.g., "runtime.log_level")
            value: Value to set
        """
        parts = key_path.split(".")
        current = self._config
        
        for part in parts[:-1]:
            if part not in current:
                current[part] = {}
            current = current[part]
        
        current[parts[-1]] = value
        self._notify_watchers(key_path, value)
    
    def get_service_config(self, service_name: str) -> Optional[ServiceConfig]:
        """Get configuration for a specific service.
        
        Args:
            service_name: Name of the service
            
        Returns:
            ServiceConfig if found, None otherwise
        """
        service_data = self.get(f"services.{service_name}")
        if service_data is None:
            return None
        
        return ServiceConfig(
            name=service_name,
            enabled=service_data.get("enabled", True),
            port=service_data.get("port", 8000),
            host=service_data.get("host", "0.0.0.0"),
            health_check_path=service_data.get("health_check_path", "/health"),
            health_check_interval=service_data.get("health_check_interval", 30),
            retry_count=service_data.get("retry_count", 3),
            retry_delay=service_data.get("retry_delay", 1.0),
            timeout=service_data.get("timeout", 30.0),
            dependencies=service_data.get("dependencies", []),
            environment=service_data.get("environment", {}),
        )
    
    def get_all_services(self) -> Dict[str, ServiceConfig]:
        """Get configuration for all registered services.
        
        Returns:
            Dictionary mapping service names to ServiceConfig
        """
        services = {}
        services_data = self.get("services", {})
        
        for service_name in services_data:
            config = self.get_service_config(service_name)
            if config:
                services[service_name] = config
        
        return services
    
    def get_runtime_config(self) -> Dict[str, Any]:
        """Get runtime-specific configuration.
        
        Returns:
            Dictionary with runtime configuration
        """
        return copy.deepcopy(self.get("runtime", {}))
    
    def get_workers_config(self) -> Dict[str, Any]:
        """Get worker-specific configuration.
        
        Returns:
            Dictionary with worker configuration
        """
        return copy.deepcopy(self.get("workers", {}))
    
    def add_watcher(self, callback: Any) -> None:
        """Add a configuration change watcher.
        
        Args:
            callback: Function to call when config changes
        """
        self._watchers.append(callback)
    
    def _notify_watchers(self, key_path: str, value: Any) -> None:
        """Notify watchers of configuration change.
        
        Args:
            key_path: Path that changed
            value: New value
        """
        for watcher in self._watchers:
            try:
                watcher(key_path, value)
            except Exception:
                pass
    
    def to_dict(self) -> Dict[str, Any]:
        """Export current configuration as dictionary.
        
        Returns:
            Deep copy of current configuration
        """
        return copy.deepcopy(self._config)
    
    def save(self, path: Optional[Path] = None) -> None:
        """Save current configuration to file.
        
        Args:
            path: Output path (defaults to config/{environment}.yaml)
        """
        if path is None:
            path = self.config_dir / f"{self._environment}.json"
        
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self._config, indent=2, default=str),
            encoding="utf-8"
        )
