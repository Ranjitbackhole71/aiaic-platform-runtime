"""Health Aggregator for AIAIC Platform Runtime.

Aggregates health status from multiple components and provides
a unified health view for the platform.
"""

import asyncio
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Set
from dataclasses import dataclass, field


class HealthStatus(Enum):
    """Health status states."""
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    WARNING = "warning"
    FAILED = "failed"
    UNKNOWN = "unknown"


@dataclass
class ComponentHealth:
    """Health information for a single component."""
    name: str
    status: HealthStatus
    message: str
    timestamp: datetime = field(default_factory=datetime.utcnow)
    latency_ms: Optional[float] = None
    details: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None


@dataclass
class AggregatedHealth:
    """Aggregated health across all components."""
    overall_status: HealthStatus
    timestamp: datetime = field(default_factory=datetime.utcnow)
    components: Dict[str, ComponentHealth] = field(default_factory=dict)
    healthy_count: int = 0
    degraded_count: int = 0
    warning_count: int = 0
    failed_count: int = 0
    unknown_count: int = 0
    total_count: int = 0
    uptime_seconds: float = 0.0


class HealthAggregator:
    """Aggregates health status from multiple platform components.
    
    Responsibilities:
    - Collect health status from registered components
    - Aggregate into overall platform health
    - Track health history
    - Provide health summaries
    """
    
    def __init__(self):
        """Initialize HealthAggregator."""
        self._health_checks: Dict[str, Callable] = {}
        self._component_health: Dict[str, ComponentHealth] = {}
        self._health_history: List[AggregatedHealth] = []
        self._start_time = datetime.utcnow()
        self._max_history = 100
    
    @property
    def components(self) -> Dict[str, ComponentHealth]:
        """Get latest health for all components."""
        return self._component_health.copy()
    
    @property
    def history(self) -> List[AggregatedHealth]:
        """Get health history."""
        return self._health_history.copy()
    
    def register_health_check(
        self,
        name: str,
        check_fn: Callable[..., Any]
    ) -> None:
        """Register a health check function for a component.
        
        Args:
            name: Component name
            check_fn: Async function returning ComponentHealth or dict
        """
        self._health_checks[name] = check_fn
    
    def unregister_health_check(self, name: str) -> None:
        """Unregister a health check.
        
        Args:
            name: Component name
        """
        self._health_checks.pop(name, None)
        self._component_health.pop(name, None)
    
    async def check_component(self, name: str) -> ComponentHealth:
        """Check health of a single component.
        
        Args:
            name: Component name
            
        Returns:
            ComponentHealth for the component
        """
        check_fn = self._health_checks.get(name)
        if not check_fn:
            return ComponentHealth(
                name=name,
                status=HealthStatus.UNKNOWN,
                message="No health check registered"
            )
        
        try:
            start_time = datetime.utcnow()
            
            if asyncio.iscoroutinefunction(check_fn):
                result = await check_fn()
            else:
                result = check_fn()
            
            latency_ms = (datetime.utcnow() - start_time).total_seconds() * 1000
            
            if isinstance(result, ComponentHealth):
                result.latency_ms = latency_ms
                self._component_health[name] = result
                return result
            
            if isinstance(result, dict):
                health = ComponentHealth(
                    name=name,
                    status=HealthStatus(result.get("status", "unknown")),
                    message=result.get("message", ""),
                    latency_ms=latency_ms,
                    details=result.get("details", {}),
                )
                self._component_health[name] = health
                return health
            
            return ComponentHealth(
                name=name,
                status=HealthStatus.HEALTHY,
                message="Health check passed",
                latency_ms=latency_ms,
            )
            
        except Exception as e:
            health = ComponentHealth(
                name=name,
                status=HealthStatus.FAILED,
                message=f"Health check failed: {str(e)}",
                error=str(e),
            )
            self._component_health[name] = health
            return health
    
    async def check_all(self) -> AggregatedHealth:
        """Check health of all registered components.
        
        Returns:
            AggregatedHealth with overall status
        """
        tasks = [
            self.check_component(name)
            for name in self._health_checks
        ]
        
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        
        return self.aggregate()
    
    def aggregate(self) -> AggregatedHealth:
        """Aggregate current health status.
        
        Returns:
            AggregatedHealth with computed overall status
        """
        healthy = 0
        degraded = 0
        warning = 0
        failed = 0
        unknown = 0
        
        for health in self._component_health.values():
            if health.status == HealthStatus.HEALTHY:
                healthy += 1
            elif health.status == HealthStatus.DEGRADED:
                degraded += 1
            elif health.status == HealthStatus.WARNING:
                warning += 1
            elif health.status == HealthStatus.FAILED:
                failed += 1
            else:
                unknown += 1
        
        total = len(self._component_health)
        
        if failed > 0:
            overall = HealthStatus.FAILED
        elif degraded > 0:
            overall = HealthStatus.DEGRADED
        elif warning > 0:
            overall = HealthStatus.WARNING
        elif healthy == total and total > 0:
            overall = HealthStatus.HEALTHY
        else:
            overall = HealthStatus.UNKNOWN
        
        uptime = (datetime.utcnow() - self._start_time).total_seconds()
        
        aggregated = AggregatedHealth(
            overall_status=overall,
            components=self._component_health.copy(),
            healthy_count=healthy,
            degraded_count=degraded,
            warning_count=warning,
            failed_count=failed,
            unknown_count=unknown,
            total_count=total,
            uptime_seconds=uptime,
        )
        
        self._health_history.append(aggregated)
        if len(self._health_history) > self._max_history:
            self._health_history.pop(0)
        
        return aggregated
    
    def get_summary(self) -> Dict[str, Any]:
        """Get health summary as dictionary.
        
        Returns:
            Dictionary with health summary
        """
        aggregated = self.aggregate()
        
        return {
            "overall_status": aggregated.overall_status.value,
            "timestamp": aggregated.timestamp.isoformat(),
            "uptime_seconds": aggregated.uptime_seconds,
            "components": {
                "total": aggregated.total_count,
                "healthy": aggregated.healthy_count,
                "degraded": aggregated.degraded_count,
                "warning": aggregated.warning_count,
                "failed": aggregated.failed_count,
                "unknown": aggregated.unknown_count,
            },
            "details": {
                name: {
                    "status": health.status.value,
                    "message": health.message,
                    "latency_ms": health.latency_ms,
                    "timestamp": health.timestamp.isoformat(),
                }
                for name, health in self._component_health.items()
            },
        }
    
    def get_unhealthy_components(self) -> List[ComponentHealth]:
        """Get list of unhealthy components.
        
        Returns:
            List of ComponentHealth with non-healthy status
        """
        return [
            health for health in self._component_health.values()
            if health.status not in (HealthStatus.HEALTHY,)
        ]
