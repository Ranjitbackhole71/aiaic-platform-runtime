"""Structured Logger for AIAIC Platform Runtime.

Provides structured JSON logging with context propagation.
"""

import json
import logging
import sys
from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional, Union
from dataclasses import dataclass


class LogLevel(Enum):
    """Log levels."""
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


@dataclass
class LogContext:
    """Additional context for log entries."""
    service: str = ""
    component: str = ""
    trace_id: str = ""
    span_id: str = ""
    user_id: str = ""
    request_id: str = ""
    extra: Dict[str, Any] = None
    
    def __post_init__(self):
        if self.extra is None:
            self.extra = {}


class JSONFormatter(logging.Formatter):
    """Formats log records as JSON."""
    
    def format(self, record: logging.LogRecord) -> str:
        """Format log record as JSON.
        
        Args:
            record: Log record to format
            
        Returns:
            JSON-formatted log string
        """
        log_entry = {
            "timestamp": datetime.utcnow().isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
        }
        
        if hasattr(record, "context"):
            context = record.context
            if isinstance(context, LogContext):
                log_entry["context"] = {
                    "service": context.service,
                    "component": context.component,
                    "trace_id": context.trace_id,
                    "span_id": context.span_id,
                    "user_id": context.user_id,
                    "request_id": context.request_id,
                }
                if context.extra:
                    log_entry["context"]["extra"] = context.extra
        
        if record.exc_info:
            log_entry["exception"] = {
                "type": record.exc_info[0].__name__ if record.exc_info[0] else None,
                "message": str(record.exc_info[1]) if record.exc_info[1] else None,
                "traceback": self.formatException(record.exc_info),
            }
        
        return json.dumps(log_entry, default=str)


class StructuredLogger:
    """Structured logger for platform operations.
    
    Responsibilities:
    - Provide structured JSON logging
    - Support context propagation
    - Enable log filtering and searching
    - Integrate with metrics collection
    """
    
    def __init__(
        self,
        name: str,
        level: LogLevel = LogLevel.INFO,
        service: str = "",
        component: str = "",
    ):
        """Initialize StructuredLogger.
        
        Args:
            name: Logger name
            level: Log level
            service: Service name for context
            component: Component name for context
        """
        self._logger = logging.getLogger(name)
        self._logger.setLevel(getattr(logging, level.value))
        
        self._context = LogContext(service=service, component=component)
        
        if not self._logger.handlers:
            handler = logging.StreamHandler(sys.stdout)
            handler.setFormatter(JSONFormatter())
            self._logger.addHandler(handler)
            self._logger.propagate = False
    
    @property
    def context(self) -> LogContext:
        """Get current log context."""
        return self._context
    
    def _log(
        self,
        level: LogLevel,
        message: str,
        extra: Optional[Dict[str, Any]] = None,
        exc_info: Optional[Exception] = None,
    ) -> None:
        """Internal log method.
        
        Args:
            level: Log level
            message: Log message
            extra: Additional context
            exc_info: Exception info
        """
        if extra:
            self._context.extra.update(extra)
        
        record = self._logger.makeRecord(
            name=self._logger.name,
            level=getattr(logging, level.value),
            fn="",
            lno=0,
            msg=message,
            args=(),
            exc_info=exc_info,
        )
        record.context = self._context
        
        self._logger.handle(record)
        
        if extra:
            for key in extra:
                self._context.extra.pop(key, None)
    
    def debug(self, message: str, **kwargs: Any) -> None:
        """Log debug message.
        
        Args:
            message: Log message
            **kwargs: Additional context
        """
        self._log(LogLevel.DEBUG, message, extra=kwargs if kwargs else None)
    
    def info(self, message: str, **kwargs: Any) -> None:
        """Log info message.
        
        Args:
            message: Log message
            **kwargs: Additional context
        """
        self._log(LogLevel.INFO, message, extra=kwargs if kwargs else None)
    
    def warning(self, message: str, **kwargs: Any) -> None:
        """Log warning message.
        
        Args:
            message: Log message
            **kwargs: Additional context
        """
        self._log(LogLevel.WARNING, message, extra=kwargs if kwargs else None)
    
    def error(self, message: str, exc_info: Optional[Exception] = None, **kwargs: Any) -> None:
        """Log error message.
        
        Args:
            message: Log message
            exc_info: Exception to include
            **kwargs: Additional context
        """
        self._log(LogLevel.ERROR, message, extra=kwargs if kwargs else None, exc_info=exc_info)
    
    def critical(self, message: str, exc_info: Optional[Exception] = None, **kwargs: Any) -> None:
        """Log critical message.
        
        Args:
            message: Log message
            exc_info: Exception to include
            **kwargs: Additional context
        """
        self._log(LogLevel.CRITICAL, message, extra=kwargs if kwargs else None, exc_info=exc_info)
    
    def with_context(
        self,
        service: Optional[str] = None,
        component: Optional[str] = None,
        trace_id: Optional[str] = None,
        span_id: Optional[str] = None,
        user_id: Optional[str] = None,
        request_id: Optional[str] = None,
    ) -> "StructuredLogger":
        """Create a logger with additional context.
        
        Args:
            service: Service name
            component: Component name
            trace_id: Trace identifier
            span_id: Span identifier
            user_id: User identifier
            request_id: Request identifier
            
        Returns:
            New logger with updated context
        """
        new_logger = StructuredLogger(
            name=self._logger.name,
            level=LogLevel(self._logger.level),
            service=service or self._context.service,
            component=component or self._context.component,
        )
        new_logger._context.trace_id = trace_id or self._context.trace_id
        new_logger._context.span_id = span_id or self._context.span_id
        new_logger._context.user_id = user_id or self._context.user_id
        new_logger._context.request_id = request_id or self._context.request_id
        
        return new_logger
    
    def log_event(
        self,
        event_type: str,
        message: str,
        severity: LogLevel = LogLevel.INFO,
        **kwargs: Any,
    ) -> None:
        """Log a structured event.
        
        Args:
            event_type: Type of event
            message: Event message
            severity: Event severity
            **kwargs: Event data
        """
        self._log(
            severity,
            message,
            extra={"event_type": event_type, **kwargs} if kwargs else {"event_type": event_type},
        )
    
    def log_metric(
        self,
        metric_name: str,
        value: Union[int, float],
        unit: str = "",
        **kwargs: Any,
    ) -> None:
        """Log a metric event.
        
        Args:
            metric_name: Metric name
            value: Metric value
            unit: Metric unit
            **kwargs: Additional context
        """
        self.info(
            f"Metric: {metric_name} = {value} {unit}".strip(),
            metric_name=metric_name,
            metric_value=value,
            metric_unit=unit,
            **kwargs,
        )
