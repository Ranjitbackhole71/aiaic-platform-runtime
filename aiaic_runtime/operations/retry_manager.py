"""Retry Manager for AIAIC Platform Runtime.

Manages retry policies and execution for failed operations.
"""

import asyncio
import time
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Coroutine, Dict, List, Optional
from dataclasses import dataclass, field
import uuid


class RetryState(Enum):
    """Retry states."""
    PENDING = "pending"
    RETRYING = "retrying"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class RetryPolicy:
    """Configuration for retry behavior."""
    max_retries: int = 3
    base_delay: float = 1.0
    max_delay: float = 60.0
    backoff_factor: float = 2.0
    jitter: bool = True
    retry_on: Optional[List[type]] = None


@dataclass
class RetryAttempt:
    """Information about a retry attempt."""
    attempt: int
    timestamp: datetime
    delay: float
    error: Optional[str] = None


@dataclass
class RetryOperation:
    """A retryable operation."""
    operation_id: str
    name: str
    func: Callable[..., Coroutine[Any, Any, Any]]
    args: tuple = ()
    kwargs: Dict[str, Any] = field(default_factory=dict)
    policy: RetryPolicy = field(default_factory=RetryPolicy)
    state: RetryState = RetryState.PENDING
    attempts: List[RetryAttempt] = field(default_factory=list)
    result: Any = None
    created_at: datetime = field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None


class RetryManager:
    """Manages retry operations with configurable policies.
    
    Responsibilities:
    - Execute operations with retry logic
    - Apply backoff and jitter
    - Track retry attempts
    - Provide retry statistics
    """
    
    def __init__(self, default_policy: Optional[RetryPolicy] = None):
        """Initialize RetryManager.
        
        Args:
            default_policy: Default retry policy
        """
        self._default_policy = default_policy or RetryPolicy()
        self._operations: Dict[str, RetryOperation] = {}
        self._running = False
    
    @property
    def operations(self) -> Dict[str, RetryOperation]:
        """Get all tracked operations."""
        return self._operations.copy()
    
    def execute_with_retry(
        self,
        name: str,
        func: Callable[..., Coroutine[Any, Any, Any]],
        args: tuple = (),
        kwargs: Optional[Dict[str, Any]] = None,
        policy: Optional[RetryPolicy] = None,
    ) -> RetryOperation:
        """Queue an operation for execution with retry.
        
        Args:
            name: Operation name
            func: Async function to execute
            args: Positional arguments
            kwargs: Keyword arguments
            policy: Retry policy (uses default if not specified)
            
        Returns:
            RetryOperation instance
        """
        operation_id = str(uuid.uuid4())
        
        operation = RetryOperation(
            operation_id=operation_id,
            name=name,
            func=func,
            args=args,
            kwargs=kwargs or {},
            policy=policy or self._default_policy,
        )
        
        self._operations[operation_id] = operation
        
        asyncio.create_task(self._execute_operation(operation))
        
        return operation
    
    async def _execute_operation(self, operation: RetryOperation) -> None:
        """Execute an operation with retry logic.
        
        Args:
            operation: Operation to execute
        """
        policy = operation.policy
        attempt = 0
        
        while attempt <= policy.max_retries:
            try:
                operation.state = RetryState.RETRYING
                operation.attempts.append(RetryAttempt(
                    attempt=attempt,
                    timestamp=datetime.utcnow(),
                    delay=0,
                ))
                
                result = await operation.func(*operation.args, **operation.kwargs)
                
                operation.state = RetryState.COMPLETED
                operation.result = result
                operation.completed_at = datetime.utcnow()
                return
                
            except asyncio.CancelledError:
                operation.state = RetryState.CANCELLED
                return
                
            except Exception as e:
                if policy.retry_on and not any(
                    isinstance(e, exc_type) for exc_type in policy.retry_on
                ):
                    operation.state = RetryState.FAILED
                    operation.completed_at = datetime.utcnow()
                    operation.attempts[-1].error = str(e)
                    return
                
                if attempt < policy.max_retries:
                    delay = self._calculate_delay(attempt, policy)
                    operation.attempts[-1].error = str(e)
                    
                    await asyncio.sleep(delay)
                    
                    attempt += 1
                else:
                    operation.state = RetryState.FAILED
                    operation.completed_at = datetime.utcnow()
                    operation.attempts[-1].error = str(e)
                    return
    
    def _calculate_delay(self, attempt: int, policy: RetryPolicy) -> float:
        """Calculate retry delay with backoff and jitter.
        
        Args:
            attempt: Current attempt number
            policy: Retry policy
            
        Returns:
            Delay in seconds
        """
        import random
        
        delay = min(
            policy.base_delay * (policy.backoff_factor ** attempt),
            policy.max_delay
        )
        
        if policy.jitter:
            delay = delay * (0.5 + random.random())
        
        return delay
    
    def cancel_operation(self, operation_id: str) -> bool:
        """Cancel a retry operation.
        
        Args:
            operation_id: Operation identifier
            
        Returns:
            True if operation was cancelled
        """
        operation = self._operations.get(operation_id)
        if not operation:
            return False
        
        if operation.state in (RetryState.COMPLETED, RetryState.FAILED, RetryState.CANCELLED):
            return False
        
        operation.state = RetryState.CANCELLED
        operation.completed_at = datetime.utcnow()
        return True
    
    def get_operation_status(self, operation_id: str) -> Optional[Dict[str, Any]]:
        """Get operation status.
        
        Args:
            operation_id: Operation identifier
            
        Returns:
            Operation status dictionary or None
        """
        operation = self._operations.get(operation_id)
        if not operation:
            return None
        
        return {
            "operation_id": operation.operation_id,
            "name": operation.name,
            "state": operation.state.value,
            "attempts": len(operation.attempts),
            "max_retries": operation.policy.max_retries,
            "created_at": operation.created_at.isoformat(),
            "completed_at": operation.completed_at.isoformat() if operation.completed_at else None,
            "result": str(operation.result) if operation.result else None,
        }
    
    def get_stats(self) -> Dict[str, Any]:
        """Get retry manager statistics.
        
        Returns:
            Statistics dictionary
        """
        states = {}
        for op in self._operations.values():
            state = op.state.value
            states[state] = states.get(state, 0) + 1
        
        total_attempts = sum(len(op.attempts) for op in self._operations.values())
        
        return {
            "total_operations": len(self._operations),
            "total_attempts": total_attempts,
            "states": states,
        }
