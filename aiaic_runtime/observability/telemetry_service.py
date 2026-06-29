"""Telemetry Service for AIAIC Platform Runtime.

Centralized telemetry collection and export service.
"""

import asyncio
import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional
from dataclasses import dataclass, field

from observability.metrics_collector import MetricsCollector, MetricType
from observability.structured_logger import StructuredLogger, LogLevel


@dataclass
class TelemetryEvent:
    """Single telemetry event."""
    event_type: str
    name: str
    data: Dict[str, Any]
    timestamp: datetime = field(default_factory=datetime.utcnow)
    severity: str = "info"
    source: str = ""


class TelemetryService:
    """Centralized telemetry collection service.
    
    Responsibilities:
    - Collect telemetry from all platform components
    - Aggregate metrics
    - Export telemetry data
    - Support distributed tracing
    """
    
    def __init__(
        self,
        metrics_collector: Optional[MetricsCollector] = None,
        logger: Optional[StructuredLogger] = None,
    ):
        """Initialize TelemetryService.
        
        Args:
            metrics_collector: Optional metrics collector instance
            logger: Optional structured logger instance
        """
        self._metrics = metrics_collector or MetricsCollector()
        self._logger = logger or StructuredLogger(
            "telemetry",
            service="platform",
            component="telemetry"
        )
        self._events: List[TelemetryEvent] = []
        self._subscribers: List[Callable] = []
        self._start_time = time.time()
        self._max_events = 10000
    
    @property
    def metrics(self) -> MetricsCollector:
        """Get metrics collector."""
        return self._metrics
    
    @property
    def events(self) -> List[TelemetryEvent]:
        """Get collected events."""
        return self._events.copy()
    
    def record_event(
        self,
        event_type: str,
        name: str,
        data: Optional[Dict[str, Any]] = None,
        severity: str = "info",
        source: str = "",
    ) -> None:
        """Record a telemetry event.
        
        Args:
            event_type: Type of event
            name: Event name
            data: Event data
            severity: Event severity
            source: Event source
        """
        event = TelemetryEvent(
            event_type=event_type,
            name=name,
            data=data or {},
            severity=severity,
            source=source,
        )
        
        self._events.append(event)
        
        if len(self._events) > self._max_events:
            self._events = self._events[-self._max_events:]
        
        self._metrics.increment_counter(
            "telemetry_events_total",
            labels={"type": event_type, "severity": severity}
        )
        
        self._logger.info(
            f"Telemetry event: {event_type}/{name}",
            event_type=event_type,
            event_name=name,
        )
        
        self._notify_subscribers(event)
    
    def record_service_start(self, service_name: str) -> None:
        """Record service start event.
        
        Args:
            service_name: Name of the service
        """
        self.record_event(
            "service",
            "started",
            data={"service": service_name},
            source=service_name,
        )
        self._metrics.increment_counter(
            "service_starts_total",
            labels={"service": service_name}
        )
    
    def record_service_stop(self, service_name: str) -> None:
        """Record service stop event.
        
        Args:
            service_name: Name of the service
        """
        self.record_event(
            "service",
            "stopped",
            data={"service": service_name},
            source=service_name,
        )
        self._metrics.increment_counter(
            "service_stops_total",
            labels={"service": service_name}
        )
    
    def record_service_error(
        self,
        service_name: str,
        error: str,
        error_type: str = "unknown",
    ) -> None:
        """Record service error event.
        
        Args:
            service_name: Name of the service
            error: Error message
            error_type: Type of error
        """
        self.record_event(
            "service",
            "error",
            data={"service": service_name, "error": error, "error_type": error_type},
            severity="error",
            source=service_name,
        )
        self._metrics.increment_counter(
            "service_errors_total",
            labels={"service": service_name, "error_type": error_type}
        )
    
    def record_request(
        self,
        method: str,
        path: str,
        status_code: int,
        duration_ms: float,
    ) -> None:
        """Record HTTP request metric.
        
        Args:
            method: HTTP method
            path: Request path
            status_code: Response status code
            duration_ms: Request duration in milliseconds
        """
        self._metrics.increment_counter(
            "http_requests_total",
            labels={"method": method, "status": str(status_code)}
        )
        self._metrics.observe_histogram(
            "http_request_duration_ms",
            duration_ms,
            labels={"method": method, "path": path}
        )
    
    def record_worker_task(
        self,
        task_name: str,
        status: str,
        duration_ms: float,
    ) -> None:
        """Record worker task execution.
        
        Args:
            task_name: Task name
            status: Task status (completed/failed)
            duration_ms: Task duration in milliseconds
        """
        self._metrics.increment_counter(
            "worker_tasks_total",
            labels={"task": task_name, "status": status}
        )
        self._metrics.observe_histogram(
            "worker_task_duration_ms",
            duration_ms,
            labels={"task": task_name}
        )
    
    def subscribe(self, callback: Callable[[TelemetryEvent], None]) -> None:
        """Subscribe to telemetry events.
        
        Args:
            callback: Function to call for each event
        """
        self._subscribers.append(callback)
    
    def _notify_subscribers(self, event: TelemetryEvent) -> None:
        """Notify subscribers of new event.
        
        Args:
            event: New telemetry event
        """
        for callback in self._subscribers:
            try:
                callback(event)
            except Exception:
                pass
    
    def get_summary(self) -> Dict[str, Any]:
        """Get telemetry summary.
        
        Returns:
            Dictionary with telemetry summary
        """
        uptime = time.time() - self._start_time
        
        event_counts: Dict[str, int] = {}
        for event in self._events:
            key = f"{event.event_type}/{event.name}"
            event_counts[key] = event_counts.get(key, 0) + 1
        
        return {
            "uptime_seconds": uptime,
            "total_events": len(self._events),
            "event_counts": event_counts,
            "metrics": self._metrics.collect_platform_metrics(),
        }
    
    def export_metrics(self, format: str = "prometheus") -> str:
        """Export metrics in specified format.
        
        Args:
            format: Export format (prometheus/json)
            
        Returns:
            Formatted metrics string
        """
        if format == "prometheus":
            return self._metrics.export_prometheus()
        elif format == "json":
            import json
            return json.dumps(self._metrics.get_all_metrics(), indent=2)
        else:
            raise ValueError(f"Unsupported format: {format}")
