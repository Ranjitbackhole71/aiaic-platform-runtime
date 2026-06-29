"""Metrics Collector for AIAIC Platform Runtime.

Collects, aggregates, and exposes platform metrics.
"""

import time
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Union
from dataclasses import dataclass, field
from collections import defaultdict
import threading


class MetricType(Enum):
    """Metric types."""
    COUNTER = "counter"
    GAUGE = "gauge"
    HISTOGRAM = "histogram"
    SUMMARY = "summary"


@dataclass
class Metric:
    """Single metric data point."""
    name: str
    value: Union[int, float]
    metric_type: MetricType
    labels: Dict[str, str] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.utcnow)
    help_text: str = ""


@dataclass
class MetricSeries:
    """Time series of metrics."""
    name: str
    metric_type: MetricType
    values: List[tuple] = field(default_factory=list)
    labels: Dict[str, str] = field(default_factory=dict)


class MetricsCollector:
    """Collects and manages platform metrics.
    
    Responsibilities:
    - Collect metrics from various sources
    - Store metric time series
    - Aggregate metrics
    - Export metrics in Prometheus format
    """
    
    def __init__(self):
        """Initialize MetricsCollector."""
        self._metrics: Dict[str, MetricSeries] = {}
        self._counters: Dict[str, int] = defaultdict(int)
        self._gauges: Dict[str, float] = {}
        self._histograms: Dict[str, List[float]] = defaultdict(list)
        self._lock = threading.Lock()
        self._start_time = time.time()
    
    def increment_counter(
        self,
        name: str,
        value: int = 1,
        labels: Optional[Dict[str, str]] = None
    ) -> None:
        """Increment a counter metric.
        
        Args:
            name: Metric name
            value: Increment value
            labels: Optional labels
        """
        key = self._make_key(name, labels)
        with self._lock:
            self._counters[key] += value
            self._record_metric(name, self._counters[key], MetricType.COUNTER, labels)
    
    def set_gauge(
        self,
        name: str,
        value: float,
        labels: Optional[Dict[str, str]] = None
    ) -> None:
        """Set a gauge metric.
        
        Args:
            name: Metric name
            value: Gauge value
            labels: Optional labels
        """
        key = self._make_key(name, labels)
        with self._lock:
            self._gauges[key] = value
            self._record_metric(name, value, MetricType.GAUGE, labels)
    
    def observe_histogram(
        self,
        name: str,
        value: float,
        labels: Optional[Dict[str, str]] = None
    ) -> None:
        """Record a histogram observation.
        
        Args:
            name: Metric name
            value: Observation value
            labels: Optional labels
        """
        key = self._make_key(name, labels)
        with self._lock:
            self._histograms[key].append(value)
            self._record_metric(name, value, MetricType.HISTOGRAM, labels)
    
    def _record_metric(
        self,
        name: str,
        value: Union[int, float],
        metric_type: MetricType,
        labels: Optional[Dict[str, str]]
    ) -> None:
        """Record a metric in the time series.
        
        Args:
            name: Metric name
            value: Metric value
            metric_type: Type of metric
            labels: Optional labels
        """
        key = self._make_key(name, labels)
        
        if key not in self._metrics:
            self._metrics[key] = MetricSeries(
                name=name,
                metric_type=metric_type,
                labels=labels or {},
            )
        
        self._metrics[key].values.append(
            (time.time(), value)
        )
        
        if len(self._metrics[key].values) > 1000:
            self._metrics[key].values = self._metrics[key].values[-1000:]
    
    def _make_key(self, name: str, labels: Optional[Dict[str, str]]) -> str:
        """Create a unique key for a metric.
        
        Args:
            name: Metric name
            labels: Optional labels
            
        Returns:
            Unique key string
        """
        if not labels:
            return name
        label_str = ",".join(f"{k}={v}" for k, v in sorted(labels.items()))
        return f"{name}{{{label_str}}}"
    
    def get_counter(self, name: str, labels: Optional[Dict[str, str]] = None) -> int:
        """Get current counter value.
        
        Args:
            name: Metric name
            labels: Optional labels
            
        Returns:
            Current counter value
        """
        key = self._make_key(name, labels)
        return self._counters.get(key, 0)
    
    def get_gauge(self, name: str, labels: Optional[Dict[str, str]] = None) -> float:
        """Get current gauge value.
        
        Args:
            name: Metric name
            labels: Optional labels
            
        Returns:
            Current gauge value
        """
        key = self._make_key(name, labels)
        return self._gauges.get(key, 0.0)
    
    def get_histogram_stats(
        self,
        name: str,
        labels: Optional[Dict[str, str]] = None
    ) -> Dict[str, float]:
        """Get histogram statistics.
        
        Args:
            name: Metric name
            labels: Optional labels
            
        Returns:
            Dictionary with histogram stats
        """
        key = self._make_key(name, labels)
        values = self._histograms.get(key, [])
        
        if not values:
            return {"count": 0, "sum": 0, "avg": 0, "min": 0, "max": 0}
        
        return {
            "count": len(values),
            "sum": sum(values),
            "avg": sum(values) / len(values),
            "min": min(values),
            "max": max(values),
        }
    
    def collect_platform_metrics(self) -> Dict[str, Any]:
        """Collect platform-specific metrics.
        
        Returns:
            Dictionary with platform metrics
        """
        uptime = time.time() - self._start_time
        
        return {
            "platform_uptime_seconds": uptime,
            "total_metrics": len(self._metrics),
            "total_counters": len(self._counters),
            "total_gauges": len(self._gauges),
            "total_histograms": len(self._histograms),
        }
    
    def export_prometheus(self) -> str:
        """Export metrics in Prometheus format.
        
        Returns:
            Prometheus-formatted metrics string
        """
        lines = []
        
        with self._lock:
            for key, series in self._metrics.items():
                if series.values:
                    latest_value = series.values[-1][1]
                    help_text = f"# HELP {series.name} {series.help_text or series.name}"
                    type_line = f"# TYPE {series.name} {series.metric_type.value}"
                    
                    lines.append(help_text)
                    lines.append(type_line)
                    
                    labels_str = ""
                    if series.labels:
                        label_pairs = [f'{k}="{v}"' for k, v in series.labels.items()]
                        labels_str = "{" + ",".join(label_pairs) + "}"
                    
                    lines.append(f"{series.name}{labels_str} {latest_value}")
        
        return "\n".join(lines)
    
    def get_all_metrics(self) -> Dict[str, Any]:
        """Get all collected metrics.
        
        Returns:
            Dictionary with all metrics
        """
        return {
            "counters": dict(self._counters),
            "gauges": dict(self._gauges),
            "histograms": {
                name: {
                    "count": len(values),
                    "sum": sum(values),
                    "avg": sum(values) / len(values) if values else 0,
                }
                for name, values in self._histograms.items()
            },
            "platform": self.collect_platform_metrics(),
        }
    
    def reset(self) -> None:
        """Reset all metrics."""
        with self._lock:
            self._metrics.clear()
            self._counters.clear()
            self._gauges.clear()
            self._histograms.clear()
            self._start_time = time.time()
