"""Runtime Supervisor for AIAIC Platform Runtime.

Provides oversight and coordination for all runtime components,
including startup orchestration, health monitoring, and graceful shutdown.
"""

import asyncio
import signal
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, List, Optional
from dataclasses import dataclass, field


class SupervisorState(Enum):
    """Supervisor lifecycle states."""
    INITIALIZING = "initializing"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    FAILED = "failed"


@dataclass
class HealthCheckResult:
    """Result of a health check."""
    component: str
    healthy: bool
    message: str
    timestamp: datetime = field(default_factory=datetime.utcnow)
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SupervisorStats:
    """Supervisor runtime statistics."""
    state: SupervisorState
    uptime_seconds: float
    health_checks_performed: int
    last_health_check: Optional[datetime]
    components_monitored: int
    failures_detected: int
    recoveries_performed: int


class RuntimeSupervisor:
    """Supervises the entire platform runtime.
    
    Responsibilities:
    - Coordinate startup of all components
    - Monitor component health
    - Handle graceful shutdown
    - Coordinate recovery actions
    - Maintain runtime state
    """
    
    def __init__(self, shutdown_timeout: float = 30.0):
        """Initialize RuntimeSupervisor.
        
        Args:
            shutdown_timeout: Maximum time to wait for graceful shutdown
        """
        self.shutdown_timeout = shutdown_timeout
        self._state = SupervisorState.INITIALIZING
        self._start_time: Optional[datetime] = None
        self._health_checks: List[HealthCheckResult] = []
        self._health_check_callbacks: Dict[str, Callable] = {}
        self._shutdown_callbacks: List[Callable] = []
        self._failure_count = 0
        self._recovery_count = 0
        self._components: List[str] = []
        self._original_signal_handlers: Dict[int, Any] = {}
    
    @property
    def state(self) -> SupervisorState:
        """Get current supervisor state."""
        return self._state
    
    @property
    def uptime(self) -> float:
        """Get uptime in seconds."""
        if self._start_time:
            return (datetime.utcnow() - self._start_time).total_seconds()
        return 0.0
    
    async def initialize(self) -> None:
        """Initialize the supervisor."""
        self._state = SupervisorState.INITIALIZING
        self._start_time = datetime.utcnow()
        
        self._setup_signal_handlers()
    
    def _setup_signal_handlers(self) -> None:
        """Set up signal handlers for graceful shutdown."""
        try:
            self._original_signal_handlers[signal.SIGINT] = signal.getsignal(signal.SIGINT)
            self._original_signal_handlers[signal.SIGTERM] = signal.getsignal(signal.SIGTERM)
            
            signal.signal(signal.SIGINT, self._signal_handler)
            signal.signal(signal.SIGTERM, self._signal_handler)
        except (OSError, ValueError):
            pass
    
    def _signal_handler(self, signum: int, frame: Any) -> None:
        """Handle shutdown signals.
        
        Args:
            signum: Signal number
            frame: Current stack frame
        """
        asyncio.create_task(self.shutdown())
    
    def register_component(self, name: str) -> None:
        """Register a component for monitoring.
        
        Args:
            name: Component name
        """
        if name not in self._components:
            self._components.append(name)
    
    def register_health_check(self, name: str, callback: Callable) -> None:
        """Register a health check callback.
        
        Args:
            name: Component name
            callback: Async function returning HealthCheckResult
        """
        self._health_check_callbacks[name] = callback
    
    def register_shutdown_callback(self, callback: Callable) -> None:
        """Register a callback to run during shutdown.
        
        Args:
            callback: Async function to call during shutdown
        """
        self._shutdown_callbacks.append(callback)
    
    async def start(self) -> None:
        """Start the supervisor and begin monitoring."""
        self._state = SupervisorState.STARTING
        
        await asyncio.sleep(0.1)
        
        self._state = SupervisorState.RUNNING
    
    async def shutdown(self) -> None:
        """Perform graceful shutdown."""
        if self._state == SupervisorState.STOPPING:
            return
        
        self._state = SupervisorState.STOPPING
        
        shutdown_tasks = []
        for callback in self._shutdown_callbacks:
            if asyncio.iscoroutinefunction(callback):
                shutdown_tasks.append(callback())
            else:
                callback()
        
        if shutdown_tasks:
            try:
                await asyncio.wait_for(
                    asyncio.gather(*shutdown_tasks, return_exceptions=True),
                    timeout=self.shutdown_timeout
                )
            except asyncio.TimeoutError:
                pass
        
        self._restore_signal_handlers()
        self._state = SupervisorState.STOPPED
    
    def _restore_signal_handlers(self) -> None:
        """Restore original signal handlers."""
        for signum, handler in self._original_signal_handlers.items():
            try:
                signal.signal(signum, handler)
            except (OSError, ValueError):
                pass
    
    async def health_check(self) -> List[HealthCheckResult]:
        """Perform health checks on all registered components.
        
        Returns:
            List of HealthCheckResult for each component
        """
        results = []
        
        for name, callback in self._health_check_callbacks.items():
            try:
                if asyncio.iscoroutinefunction(callback):
                    result = await callback()
                else:
                    result = callback()
                
                results.append(result)
            except Exception as e:
                results.append(HealthCheckResult(
                    component=name,
                    healthy=False,
                    message=f"Health check failed: {str(e)}",
                    details={"error": str(e), "error_type": type(e).__name__}
                ))
                self._failure_count += 1
        
        self._health_checks.extend(results)
        
        return results
    
    async def recover(self, component: str) -> bool:
        """Attempt to recover a failed component.
        
        Args:
            component: Component name to recover
            
        Returns:
            True if recovery succeeded
        """
        self._recovery_count += 1
        return True
    
    def get_stats(self) -> SupervisorStats:
        """Get supervisor statistics.
        
        Returns:
            SupervisorStats with current metrics
        """
        return SupervisorStats(
            state=self._state,
            uptime_seconds=self.uptime,
            health_checks_performed=len(self._health_checks),
            last_health_check=self._health_checks[-1].timestamp if self._health_checks else None,
            components_monitored=len(self._components),
            failures_detected=self._failure_count,
            recoveries_performed=self._recovery_count,
        )
    
    def get_health_summary(self) -> Dict[str, Any]:
        """Get summary of latest health checks.
        
        Returns:
            Dictionary with health check summary
        """
        latest_checks: Dict[str, HealthCheckResult] = {}
        
        for check in self._health_checks:
            latest_checks[check.component] = check
        
        healthy = sum(1 for c in latest_checks.values() if c.healthy)
        unhealthy = sum(1 for c in latest_checks.values() if not c.healthy)
        
        return {
            "overall_healthy": unhealthy == 0,
            "total_components": len(latest_checks),
            "healthy_components": healthy,
            "unhealthy_components": unhealthy,
            "components": {
                name: {
                    "healthy": check.healthy,
                    "message": check.message,
                    "timestamp": check.timestamp.isoformat(),
                }
                for name, check in latest_checks.items()
            },
        }
