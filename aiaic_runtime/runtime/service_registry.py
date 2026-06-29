"""Service Registry for AIAIC Platform Runtime.

Manages service registration, discovery, and lifecycle tracking
for all platform services.
"""

import asyncio
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Set
from dataclasses import dataclass, field
import uuid


class ServiceStatus(Enum):
    """Service lifecycle states."""
    REGISTERED = "registered"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    FAILED = "failed"
    UNKNOWN = "unknown"


class ServiceHealth(Enum):
    """Service health states."""
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"


@dataclass
class ServiceInfo:
    """Information about a registered service."""
    name: str
    service_id: str
    status: ServiceStatus = ServiceStatus.REGISTERED
    health: ServiceHealth = ServiceHealth.UNKNOWN
    host: str = "0.0.0.0"
    port: int = 8000
    health_check_path: str = "/health"
    dependencies: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    registered_at: datetime = field(default_factory=datetime.utcnow)
    last_health_check: Optional[datetime] = None
    last_status_change: Optional[datetime] = None
    error_message: Optional[str] = None
    restart_count: int = 0
    max_restarts: int = 3


@dataclass
class ServiceDependency:
    """Represents a dependency between services."""
    source: str
    target: str
    required: bool = True
    timeout: float = 30.0


class ServiceRegistry:
    """Registry for managing platform services.
    
    Responsibilities:
    - Service registration and deregistration
    - Service discovery
    - Dependency tracking
    - Health monitoring coordination
    - Lifecycle state management
    """
    
    def __init__(self):
        """Initialize ServiceRegistry."""
        self._services: Dict[str, ServiceInfo] = {}
        self._dependencies: List[ServiceDependency] = []
        self._health_check_callbacks: Dict[str, Callable] = {}
        self._status_change_listeners: List[Callable] = []
    
    @property
    def services(self) -> Dict[str, ServiceInfo]:
        """Get all registered services."""
        return self._services.copy()
    
    @property
    def dependencies(self) -> List[ServiceDependency]:
        """Get all registered dependencies."""
        return self._dependencies.copy()
    
    def register_service(
        self,
        name: str,
        host: str = "0.0.0.0",
        port: int = 8000,
        health_check_path: str = "/health",
        dependencies: Optional[List[str]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        max_restarts: int = 3,
    ) -> ServiceInfo:
        """Register a new service.
        
        Args:
            name: Unique service name
            host: Service host
            port: Service port
            health_check_path: Health check endpoint path
            dependencies: List of service names this service depends on
            metadata: Additional service metadata
            max_restarts: Maximum restart attempts before marking as failed
            
        Returns:
            ServiceInfo for the registered service
        """
        if name in self._services:
            raise ValueError(f"Service '{name}' is already registered")
        
        service_id = str(uuid.uuid4())
        
        service = ServiceInfo(
            name=name,
            service_id=service_id,
            status=ServiceStatus.REGISTERED,
            host=host,
            port=port,
            health_check_path=health_check_path,
            dependencies=dependencies or [],
            metadata=metadata or {},
            max_restarts=max_restarts,
        )
        
        self._services[name] = service
        
        for dep_name in (dependencies or []):
            self._dependencies.append(ServiceDependency(
                source=name,
                target=dep_name,
                required=True
            ))
        
        self._emit_status_change(service, None, ServiceStatus.REGISTERED)
        
        return service
    
    def deregister_service(self, name: str) -> bool:
        """Remove a service from the registry.
        
        Args:
            name: Service name to deregister
            
        Returns:
            True if service was deregistered, False if not found
        """
        if name not in self._services:
            return False
        
        service = self._services[name]
        old_status = service.status
        
        del self._services[name]
        
        self._dependencies = [
            dep for dep in self._dependencies
            if dep.source != name and dep.target != name
        ]
        
        self._health_check_callbacks.pop(name, None)
        
        self._emit_status_change(service, old_status, ServiceStatus.STOPPED)
        
        return True
    
    def get_service(self, name: str) -> Optional[ServiceInfo]:
        """Get service information by name.
        
        Args:
            name: Service name
            
        Returns:
            ServiceInfo if found, None otherwise
        """
        return self._services.get(name)
    
    def get_services_by_status(self, status: ServiceStatus) -> List[ServiceInfo]:
        """Get all services with a specific status.
        
        Args:
            status: Service status to filter by
            
        Returns:
            List of matching services
        """
        return [s for s in self._services.values() if s.status == status]
    
    def get_services_by_health(self, health: ServiceHealth) -> List[ServiceInfo]:
        """Get all services with a specific health state.
        
        Args:
            health: Service health to filter by
            
        Returns:
            List of matching services
        """
        return [s for s in self._services.values() if s.health == health]
    
    def update_service_status(
        self,
        name: str,
        status: ServiceStatus,
        error_message: Optional[str] = None
    ) -> Optional[ServiceInfo]:
        """Update service status.
        
        Args:
            name: Service name
            status: New status
            error_message: Optional error message for failed state
            
        Returns:
            Updated ServiceInfo if found, None otherwise
        """
        service = self._services.get(name)
        if not service:
            return None
        
        old_status = service.status
        service.status = status
        service.last_status_change = datetime.utcnow()
        service.error_message = error_message
        
        if status == ServiceStatus.FAILED and error_message:
            service.error_message = error_message
        
        self._emit_status_change(service, old_status, status)
        
        return service
    
    def update_service_health(
        self,
        name: str,
        health: ServiceHealth,
        details: Optional[Dict[str, Any]] = None
    ) -> Optional[ServiceInfo]:
        """Update service health status.
        
        Args:
            name: Service name
            health: New health status
            details: Optional health check details
            
        Returns:
            Updated ServiceInfo if found, None otherwise
        """
        service = self._services.get(name)
        if not service:
            return None
        
        service.health = health
        service.last_health_check = datetime.utcnow()
        
        if details:
            service.metadata["last_health_details"] = details
        
        return service
    
    def register_health_check(self, name: str, callback: Callable) -> None:
        """Register a health check callback for a service.
        
        Args:
            name: Service name
            callback: Async function that returns health status
        """
        self._health_check_callbacks[name] = callback
    
    async def check_service_health(self, name: str) -> Optional[ServiceHealth]:
        """Run health check for a specific service.
        
        Args:
            name: Service name
            
        Returns:
            ServiceHealth if check performed, None if no callback registered
        """
        callback = self._health_check_callbacks.get(name)
        if not callback:
            return None
        
        try:
            if asyncio.iscoroutinefunction(callback):
                health = await callback()
            else:
                health = callback()
            
            self.update_service_health(name, health)
            return health
        except Exception as e:
            self.update_service_health(name, ServiceHealth.UNHEALTHY, {"error": str(e)})
            return ServiceHealth.UNHEALTHY
    
    async def check_all_health(self) -> Dict[str, ServiceHealth]:
        """Run health checks for all registered services.
        
        Returns:
            Dictionary mapping service names to health status
        """
        results = {}
        
        for name in self._services:
            health = await self.check_service_health(name)
            if health:
                results[name] = health
        
        return results
    
    def get_dependencies(self, service_name: str) -> List[ServiceDependency]:
        """Get all dependencies for a service.
        
        Args:
            service_name: Service name
            
        Returns:
            List of dependencies where this service is the source
        """
        return [dep for dep in self._dependencies if dep.source == service_name]
    
    def get_dependents(self, service_name: str) -> List[ServiceDependency]:
        """Get all services that depend on a given service.
        
        Args:
            service_name: Service name
            
        Returns:
            List of dependencies where this service is the target
        """
        return [dep for dep in self._dependencies if dep.target == service_name]
    
    def are_dependencies_met(self, service_name: str) -> bool:
        """Check if all required dependencies for a service are met.
        
        Args:
            service_name: Service name
            
        Returns:
            True if all required dependencies are running
        """
        deps = self.get_dependencies(service_name)
        
        for dep in deps:
            if dep.required:
                target_service = self._services.get(dep.target)
                if not target_service or target_service.status != ServiceStatus.RUNNING:
                    return False
        
        return True
    
    def get_startup_order(self) -> List[str]:
        """Calculate the order in which services should be started.
        
        Uses topological sort based on dependencies.
        
        Returns:
            List of service names in startup order
        """
        in_degree: Dict[str, int] = {name: 0 for name in self._services}
        graph: Dict[str, List[str]] = {name: [] for name in self._services}
        
        for dep in self._dependencies:
            if dep.target in graph:
                graph[dep.target].append(dep.source)
                in_degree[dep.source] = in_degree.get(dep.source, 0) + 1
        
        queue = [name for name, degree in in_degree.items() if degree == 0]
        order = []
        
        while queue:
            queue.sort()
            node = queue.pop(0)
            order.append(node)
            
            for neighbor in graph.get(node, []):
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    queue.append(neighbor)
        
        if len(order) != len(self._services):
            raise RuntimeError("Circular dependency detected in service registry")
        
        return order
    
    def add_status_change_listener(self, listener: Callable) -> None:
        """Add a listener for service status changes.
        
        Args:
            listener: Callback function(service, old_status, new_status)
        """
        self._status_change_listeners.append(listener)
    
    def _emit_status_change(
        self,
        service: ServiceInfo,
        old_status: Optional[ServiceStatus],
        new_status: ServiceStatus
    ) -> None:
        """Notify listeners of status change.
        
        Args:
            service: Service that changed
            old_status: Previous status
            new_status: New status
        """
        for listener in self._status_change_listeners:
            try:
                listener(service, old_status, new_status)
            except Exception:
                pass
    
    def to_dict(self) -> Dict[str, Any]:
        """Export registry state as dictionary.
        
        Returns:
            Dictionary representation of registry
        """
        return {
            "services": {
                name: {
                    "name": svc.name,
                    "service_id": svc.service_id,
                    "status": svc.status.value,
                    "health": svc.health.value,
                    "host": svc.host,
                    "port": svc.port,
                    "dependencies": svc.dependencies,
                    "metadata": svc.metadata,
                    "registered_at": svc.registered_at.isoformat(),
                    "last_health_check": svc.last_health_check.isoformat() if svc.last_health_check else None,
                    "error_message": svc.error_message,
                    "restart_count": svc.restart_count,
                }
                for name, svc in self._services.items()
            },
            "dependencies": [
                {
                    "source": dep.source,
                    "target": dep.target,
                    "required": dep.required,
                }
                for dep in self._dependencies
            ],
        }
