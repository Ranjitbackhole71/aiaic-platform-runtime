"""Platform Runtime for AIAIC Platform.

Central orchestrator that manages the entire platform lifecycle,
coordinating all runtime components and providing a unified interface.
"""

import asyncio
from datetime import datetime
from typing import Any, Dict, List, Optional
from dataclasses import dataclass, field

from runtime.environment_loader import EnvironmentLoader, Environment
from runtime.configuration_manager import ConfigurationManager
from runtime.service_registry import ServiceRegistry, ServiceStatus, ServiceHealth
from runtime.worker_manager import WorkerManager, WorkerStatus
from runtime.runtime_supervisor import RuntimeSupervisor, SupervisorState


@dataclass
class PlatformVersion:
    """Platform version information."""
    major: int = 1
    minor: int = 0
    patch: int = 0
    prerelease: str = ""
    
    def __str__(self) -> str:
        version = f"{self.major}.{self.minor}.{self.patch}"
        if self.prerelease:
            version += f"-{self.prerelease}"
        return version


@dataclass
class PlatformStatus:
    """Current platform status."""
    state: str
    version: str
    environment: str
    uptime_seconds: float
    services_registered: int
    services_running: int
    workers_active: int
    tasks_completed: int
    tasks_failed: int


class PlatformRuntime:
    """Central orchestrator for the AIAIC platform.
    
    The PlatformRuntime coordinates:
    - Environment and configuration loading
    - Service registration and lifecycle
    - Worker management
    - Health monitoring
    - Graceful shutdown
    
    Architecture:
    PlatformRuntime
    ├── EnvironmentLoader
    ├── ConfigurationManager
    ├── ServiceRegistry
    ├── WorkerManager
    └── RuntimeSupervisor
    """
    
    VERSION = PlatformVersion(major=1, minor=0, patch=0)
    
    def __init__(
        self,
        config_dir: Optional[str] = None,
        environment: Optional[str] = None,
    ):
        """Initialize PlatformRuntime.
        
        Args:
            config_dir: Path to configuration directory
            environment: Target environment (development/staging/production)
        """
        from pathlib import Path
        
        config_path = Path(config_dir) if config_dir else None
        
        self._env_loader = EnvironmentLoader(
            base_path=config_path or Path.cwd()
        )
        self._config_manager = ConfigurationManager(config_path)
        self._service_registry = ServiceRegistry()
        self._worker_manager = WorkerManager()
        self._supervisor = RuntimeSupervisor()
        
        self._environment = environment or "development"
        self._started = False
        self._start_time: Optional[datetime] = None
        self._startup_errors: List[str] = []
    
    @property
    def started(self) -> bool:
        """Check if runtime is started."""
        return self._started
    
    @property
    def uptime(self) -> float:
        """Get uptime in seconds."""
        if self._start_time:
            return (datetime.utcnow() - self._start_time).total_seconds()
        return 0.0
    
    @property
    def env_loader(self) -> EnvironmentLoader:
        """Get environment loader."""
        return self._env_loader
    
    @property
    def config_manager(self) -> ConfigurationManager:
        """Get configuration manager."""
        return self._config_manager
    
    @property
    def service_registry(self) -> ServiceRegistry:
        """Get service registry."""
        return self._service_registry
    
    @property
    def worker_manager(self) -> WorkerManager:
        """Get worker manager."""
        return self._worker_manager
    
    @property
    def supervisor(self) -> RuntimeSupervisor:
        """Get runtime supervisor."""
        return self._supervisor
    
    async def initialize(self) -> bool:
        """Initialize the platform runtime.
        
        Returns:
            True if initialization succeeded
        """
        try:
            await self._supervisor.initialize()
            
            env_result = self._env_loader.load()
            if not env_result.valid:
                self._startup_errors.extend(
                    [f"Missing env: {var}" for var in env_result.missing_required]
                )
            
            config_result = self._config_manager.load(self._environment)
            if not config_result.valid:
                self._startup_errors.extend(config_result.errors)
            
            self._register_default_services()
            
            return len(self._startup_errors) == 0
            
        except Exception as e:
            self._startup_errors.append(f"Initialization failed: {str(e)}")
            return False
    
    def _register_default_services(self) -> None:
        """Register default platform services."""
        services_config = self._config_manager.get("services", {})
        
        for service_name, service_config in services_config.items():
            if isinstance(service_config, dict) and service_config.get("enabled", True):
                self._service_registry.register_service(
                    name=service_name,
                    host=service_config.get("host", "0.0.0.0"),
                    port=service_config.get("port", 8000),
                    health_check_path=service_config.get("health_check_path", "/health"),
                    dependencies=service_config.get("dependencies", []),
                )
    
    async def start(self) -> bool:
        """Start the platform runtime.
        
        Returns:
            True if startup succeeded
        """
        if self._started:
            return True
        
        init_success = await self.initialize()
        if not init_success:
            return False
        
        try:
            self._start_time = datetime.utcnow()
            
            await self._supervisor.start()
            
            await self._worker_manager.start()
            
            self._started = True
            
            return True
            
        except Exception as e:
            self._startup_errors.append(f"Startup failed: {str(e)}")
            return False
    
    async def stop(self) -> None:
        """Stop the platform runtime gracefully."""
        if not self._started:
            return
        
        try:
            await self._worker_manager.stop(timeout=self.shutdown_timeout)
            
            await self._supervisor.shutdown()
            
            self._started = False
            
        except Exception as e:
            pass
    
    async def restart(self) -> bool:
        """Restart the platform runtime.
        
        Returns:
            True if restart succeeded
        """
        await self.stop()
        await asyncio.sleep(1.0)
        return await self.start()
    
    def register_service(
        self,
        name: str,
        host: str = "0.0.0.0",
        port: int = 8000,
        health_check_path: str = "/health",
        dependencies: Optional[List[str]] = None,
    ) -> None:
        """Register a service with the platform.
        
        Args:
            name: Service name
            host: Service host
            port: Service port
            health_check_path: Health check endpoint
            dependencies: Service dependencies
        """
        self._service_registry.register_service(
            name=name,
            host=host,
            port=port,
            health_check_path=health_check_path,
            dependencies=dependencies or [],
        )
        self._supervisor.register_component(name)
    
    def start_service(self, name: str) -> bool:
        """Start a registered service.
        
        Args:
            name: Service name
            
        Returns:
            True if service started successfully
        """
        service = self._service_registry.get_service(name)
        if not service:
            return False
        
        if not self._service_registry.are_dependencies_met(name):
            return False
        
        self._service_registry.update_service_status(name, ServiceStatus.RUNNING)
        return True
    
    def stop_service(self, name: str) -> bool:
        """Stop a running service.
        
        Args:
            name: Service name
            
        Returns:
            True if service stopped successfully
        """
        service = self._service_registry.get_service(name)
        if not service:
            return False
        
        self._service_registry.update_service_status(name, ServiceStatus.STOPPED)
        return True
    
    def restart_service(self, name: str) -> bool:
        """Restart a service.
        
        Args:
            name: Service name
            
        Returns:
            True if service restarted successfully
        """
        self.stop_service(name)
        return self.start_service(name)
    
    async def health_check(self) -> Dict[str, Any]:
        """Perform comprehensive health check.
        
        Returns:
            Dictionary with health check results
        """
        service_health = await self._service_registry.check_all_health()
        
        supervisor_health = await self._supervisor.health_check()
        
        worker_stats = self._worker_manager.get_stats()
        
        healthy_services = sum(
            1 for h in service_health.values()
            if h == ServiceHealth.HEALTHY
        )
        total_services = len(service_health)
        
        overall_healthy = (
            healthy_services == total_services
            and self._supervisor.state == SupervisorState.RUNNING
        )
        
        return {
            "overall_healthy": overall_healthy,
            "timestamp": datetime.utcnow().isoformat(),
            "platform_version": str(self.VERSION),
            "environment": self._environment,
            "uptime_seconds": self.uptime,
            "services": {
                "total": total_services,
                "healthy": healthy_services,
                "details": {
                    name: health.value
                    for name, health in service_health.items()
                },
            },
            "workers": worker_stats,
            "supervisor": {
                "state": self._supervisor.state.value,
                "components_monitored": len(self._supervisor._components),
            },
        }
    
    def get_status(self) -> PlatformStatus:
        """Get current platform status.
        
        Returns:
            PlatformStatus with current metrics
        """
        services = self._service_registry.services
        running_services = self._service_registry.get_services_by_status(ServiceStatus.RUNNING)
        worker_stats = self._worker_manager.get_stats()
        
        return PlatformStatus(
            state="running" if self._started else "stopped",
            version=str(self.VERSION),
            environment=self._environment,
            uptime_seconds=self.uptime,
            services_registered=len(services),
            services_running=len(running_services),
            workers_active=worker_stats["active_workers"],
            tasks_completed=worker_stats["completed_tasks"],
            tasks_failed=worker_stats["failed_tasks"],
        )
    
    def get_version(self) -> Dict[str, Any]:
        """Get platform version information.
        
        Returns:
            Dictionary with version details
        """
        return {
            "version": str(self.VERSION),
            "major": self.VERSION.major,
            "minor": self.VERSION.minor,
            "patch": self.VERSION.patch,
            "prerelease": self.VERSION.prerelease,
            "platform": "AIAIC Platform Runtime",
        }
    
    def get_config(self, mask_secrets: bool = True) -> Dict[str, Any]:
        """Get current configuration.
        
        Args:
            mask_secrets: If True, mask sensitive values
            
        Returns:
            Dictionary with configuration
        """
        config = self._config_manager.to_dict()
        
        if mask_secrets:
            config = self._mask_sensitive_config(config)
        
        return config
    
    def _mask_sensitive_config(self, config: Dict[str, Any]) -> Dict[str, Any]:
        """Mask sensitive configuration values.
        
        Args:
            config: Configuration dictionary
            
        Returns:
            Configuration with masked sensitive values
        """
        import copy
        masked = copy.deepcopy(config)
        
        sensitive_keys = {"password", "secret", "token", "key", "api_key"}
        
        def mask_dict(d: Dict[str, Any]) -> Dict[str, Any]:
            for key, value in d.items():
                if isinstance(value, dict):
                    mask_dict(value)
                elif any(s in key.lower() for s in sensitive_keys):
                    if isinstance(value, str) and len(value) > 4:
                        d[key] = value[:2] + "*" * (len(value) - 4) + value[-2:]
            return d
        
        return mask_dict(masked)
