"""Environment Loader for AIAIC Platform Runtime.

Loads, validates, and provides access to environment variables
with support for .env files and environment-specific overrides.
"""

import os
from pathlib import Path
from typing import Any, Dict, List, Optional
from dataclasses import dataclass, field
from enum import Enum


class Environment(Enum):
    """Supported runtime environments."""
    DEVELOPMENT = "development"
    STAGING = "staging"
    PRODUCTION = "production"
    TESTING = "testing"


@dataclass
class EnvironmentVariable:
    """Represents a single environment variable."""
    name: str
    value: Any
    source: str
    required: bool = False
    default: Any = None
    description: str = ""


@dataclass
class EnvironmentValidationResult:
    """Result of environment validation."""
    valid: bool
    missing_required: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    loaded_count: int = 0
    errors: List[str] = field(default_factory=list)


class EnvironmentLoader:
    """Loads and manages environment variables for the platform runtime.
    
    Responsibilities:
    - Load .env files with priority ordering
    - Validate required variables
    - Provide typed access to environment values
    - Support environment-specific overrides
    """
    
    REQUIRED_PLATFORM_VARS = [
        "AIAIC_ENV",
        "AIAIC_LOG_LEVEL",
    ]
    
    OPTIONAL_PLATFORM_VARS = [
        "AIAIC_PORT",
        "AIAIC_HOST",
        "AIAIC_WORKERS",
        "AIAIC_DEBUG",
        "AIAIC_METRICS_ENABLED",
        "AIAIC_HEALTH_CHECK_INTERVAL",
    ]
    
    def __init__(self, base_path: Optional[Path] = None):
        """Initialize EnvironmentLoader.
        
        Args:
            base_path: Base directory for .env file resolution.
                      Defaults to current working directory.
        """
        self.base_path = base_path or Path.cwd()
        self._variables: Dict[str, EnvironmentVariable] = {}
        self._environment = Environment.DEVELOPMENT
        self._loaded_files: List[Path] = []
    
    @property
    def environment(self) -> Environment:
        """Get current runtime environment."""
        return self._environment
    
    @property
    def loaded_files(self) -> List[Path]:
        """Get list of loaded .env files."""
        return self._loaded_files.copy()
    
    def load(self, env_file: Optional[str] = None) -> EnvironmentValidationResult:
        """Load environment variables from .env files.
        
        Loading order (last wins):
        1. .env (base)
        2. .env.{environment} (environment-specific)
        3. Custom env_file if specified
        
        Args:
            env_file: Optional custom .env file path
            
        Returns:
            EnvironmentValidationResult with validation status
        """
        self._variables.clear()
        self._loaded_files.clear()
        
        load_order = [
            self.base_path / ".env",
            self.base_path / f".env.{self._detect_environment()}",
        ]
        
        if env_file:
            custom_path = Path(env_file)
            if custom_path.is_absolute():
                load_order.append(custom_path)
            else:
                load_order.append(self.base_path / custom_path)
        
        for env_path in load_order:
            if env_path.exists():
                self._load_file(env_path)
                self._loaded_files.append(env_path)
        
        self._environment = Environment(self._detect_environment())
        
        return self.validate()
    
    def _detect_environment(self) -> str:
        """Detect current environment from AIAIC_ENV or fallback."""
        return os.getenv("AIAIC_ENV", "development").lower()
    
    def _load_file(self, file_path: Path) -> None:
        """Parse and load a .env file."""
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                for line_num, line in enumerate(f, 1):
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    
                    if "=" not in line:
                        continue
                    
                    key, _, value = line.partition("=")
                    key = key.strip()
                    value = value.strip()
                    
                    if value.startswith('"') and value.endswith('"'):
                        value = value[1:-1]
                    elif value.startswith("'") and value.endswith("'"):
                        value = value[1:-1]
                    
                    if key in os.environ:
                        source = "system"
                    else:
                        source = str(file_path.name)
                    
                    self._variables[key] = EnvironmentVariable(
                        name=key,
                        value=value,
                        source=source,
                        description=f"Loaded from {file_path.name}"
                    )
                    
                    os.environ[key] = value
        except Exception as e:
            raise EnvironmentError(f"Failed to load {file_path}: {e}")
    
    def validate(self) -> EnvironmentValidationResult:
        """Validate that all required variables are present.
        
        Returns:
            EnvironmentValidationResult with validation details
        """
        missing = []
        warnings = []
        errors = []
        
        for var_name in self.REQUIRED_PLATFORM_VARS:
            if var_name not in os.environ:
                missing.append(var_name)
        
        for var_name in self.OPTIONAL_PLATFORM_VARS:
            if var_name not in os.environ:
                warnings.append(f"Optional variable {var_name} not set")
        
        loaded_count = len(self._variables)
        
        return EnvironmentValidationResult(
            valid=len(missing) == 0,
            missing_required=missing,
            warnings=warnings,
            loaded_count=loaded_count,
            errors=errors
        )
    
    def get(self, key: str, default: Any = None) -> Any:
        """Get environment variable value.
        
        Args:
            key: Variable name
            default: Default value if not set
            
        Returns:
            Variable value or default
        """
        return os.environ.get(key, default)
    
    def get_int(self, key: str, default: int = 0) -> int:
        """Get environment variable as integer.
        
        Args:
            key: Variable name
            default: Default value if not set or invalid
            
        Returns:
            Integer value or default
        """
        value = os.environ.get(key)
        if value is None:
            return default
        try:
            return int(value)
        except ValueError:
            return default
    
    def get_bool(self, key: str, default: bool = False) -> bool:
        """Get environment variable as boolean.
        
        Args:
            key: Variable name
            default: Default value if not set
            
        Returns:
            Boolean value or default
        """
        value = os.environ.get(key)
        if value is None:
            return default
        return value.lower() in ("true", "1", "yes", "on")
    
    def get_list(self, key: str, default: Optional[List[str]] = None) -> List[str]:
        """Get environment variable as list (comma-separated).
        
        Args:
            key: Variable name
            default: Default value if not set
            
        Returns:
            List of strings or default
        """
        value = os.environ.get(key)
        if value is None:
            return default or []
        return [item.strip() for item in value.split(",") if item.strip()]
    
    def set(self, key: str, value: Any, source: str = "runtime") -> None:
        """Set an environment variable.
        
        Args:
            key: Variable name
            value: Value to set
            source: Source identifier for tracking
        """
        os.environ[key] = str(value)
        self._variables[key] = EnvironmentVariable(
            name=key,
            value=value,
            source=source,
            description=f"Set at runtime from {source}"
        )
    
    def get_all(self) -> Dict[str, EnvironmentVariable]:
        """Get all loaded environment variables.
        
        Returns:
            Dictionary of all loaded variables
        """
        result = {}
        for key, var in self._variables.items():
            result[key] = EnvironmentVariable(
                name=var.name,
                value=var.value,
                source=var.source,
                required=var.required,
                default=var.default,
                description=var.description
            )
        return result
    
    def get_platform_config(self) -> Dict[str, Any]:
        """Get platform-specific configuration values.
        
        Returns:
            Dictionary with typed platform configuration
        """
        return {
            "environment": self._environment.value,
            "port": self.get_int("AIAIC_PORT", 8000),
            "host": self.get("AIAIC_HOST", "0.0.0.0"),
            "workers": self.get_int("AIAIC_WORKERS", 1),
            "debug": self.get_bool("AIAIC_DEBUG", False),
            "metrics_enabled": self.get_bool("AIAIC_METRICS_ENABLED", True),
            "health_check_interval": self.get_int("AIAIC_HEALTH_CHECK_INTERVAL", 30),
        }
