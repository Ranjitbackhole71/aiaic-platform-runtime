"""Scheduler Supervisor for AIAIC Platform Runtime.

Manages scheduled tasks and periodic operations.
"""

import asyncio
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Callable, Coroutine, Dict, List, Optional
from dataclasses import dataclass, field
import uuid


class TaskState(Enum):
    """Scheduled task states."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    PAUSED = "paused"
    CANCELLED = "cancelled"


@dataclass
class ScheduledTask:
    """A scheduled task definition."""
    task_id: str
    name: str
    func: Callable[..., Coroutine[Any, Any, Any]]
    interval_seconds: float
    args: tuple = ()
    kwargs: Dict[str, Any] = field(default_factory=dict)
    state: TaskState = TaskState.PENDING
    last_run: Optional[datetime] = None
    next_run: Optional[datetime] = None
    run_count: int = 0
    failure_count: int = 0
    max_failures: int = 3
    enabled: bool = True
    metadata: Dict[str, Any] = field(default_factory=dict)


class SchedulerSupervisor:
    """Supervises scheduled and periodic tasks.
    
    Responsibilities:
    - Schedule periodic tasks
    - Monitor task execution
    - Handle task failures
    - Provide task status and metrics
    """
    
    def __init__(self):
        """Initialize SchedulerSupervisor."""
        self._tasks: Dict[str, ScheduledTask] = {}
        self._running = False
        self._scheduler_task: Optional[asyncio.Task] = None
        self._running_tasks: Dict[str, asyncio.Task] = {}
    
    @property
    def tasks(self) -> Dict[str, ScheduledTask]:
        """Get all scheduled tasks."""
        return self._tasks.copy()
    
    @property
    def running(self) -> bool:
        """Check if scheduler is running."""
        return self._running
    
    def schedule_task(
        self,
        name: str,
        func: Callable[..., Coroutine[Any, Any, Any]],
        interval_seconds: float,
        args: tuple = (),
        kwargs: Optional[Dict[str, Any]] = None,
        max_failures: int = 3,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> ScheduledTask:
        """Schedule a periodic task.
        
        Args:
            name: Task name
            func: Async function to execute
            interval_seconds: Execution interval in seconds
            args: Positional arguments
            kwargs: Keyword arguments
            max_failures: Maximum consecutive failures before disabling
            metadata: Additional task metadata
            
        Returns:
            ScheduledTask instance
        """
        task_id = str(uuid.uuid4())
        
        task = ScheduledTask(
            task_id=task_id,
            name=name,
            func=func,
            interval_seconds=interval_seconds,
            args=args,
            kwargs=kwargs or {},
            max_failures=max_failures,
            next_run=datetime.utcnow() + timedelta(seconds=interval_seconds),
            metadata=metadata or {},
        )
        
        self._tasks[task_id] = task
        return task
    
    def unschedule_task(self, task_id: str) -> bool:
        """Remove a scheduled task.
        
        Args:
            task_id: Task identifier
            
        Returns:
            True if task was removed
        """
        if task_id in self._tasks:
            task = self._tasks[task_id]
            task.state = TaskState.CANCELLED
            
            if task_id in self._running_tasks:
                self._running_tasks[task_id].cancel()
                del self._running_tasks[task_id]
            
            del self._tasks[task_id]
            return True
        return False
    
    def pause_task(self, task_id: str) -> bool:
        """Pause a scheduled task.
        
        Args:
            task_id: Task identifier
            
        Returns:
            True if task was paused
        """
        task = self._tasks.get(task_id)
        if task:
            task.state = TaskState.PAUSED
            task.enabled = False
            return True
        return False
    
    def resume_task(self, task_id: str) -> bool:
        """Resume a paused task.
        
        Args:
            task_id: Task identifier
            
        Returns:
            True if task was resumed
        """
        task = self._tasks.get(task_id)
        if task and task.state == TaskState.PAUSED:
            task.state = TaskState.PENDING
            task.enabled = True
            task.next_run = datetime.utcnow() + timedelta(seconds=task.interval_seconds)
            return True
        return False
    
    async def start(self) -> None:
        """Start the scheduler."""
        if self._running:
            return
        
        self._running = True
        self._scheduler_task = asyncio.create_task(self._scheduler_loop())
    
    async def stop(self) -> None:
        """Stop the scheduler."""
        self._running = False
        
        if self._scheduler_task:
            self._scheduler_task.cancel()
            try:
                await self._scheduler_task
            except asyncio.CancelledError:
                pass
        
        for task_id, async_task in self._running_tasks.items():
            async_task.cancel()
        
        self._running_tasks.clear()
    
    async def _scheduler_loop(self) -> None:
        """Main scheduler loop."""
        while self._running:
            try:
                now = datetime.utcnow()
                
                for task_id, task in list(self._tasks.items()):
                    if not task.enabled:
                        continue
                    
                    if task.next_run and now >= task.next_run:
                        if task_id not in self._running_tasks:
                            self._running_tasks[task_id] = asyncio.create_task(
                                self._execute_task(task)
                            )
                
                await asyncio.sleep(1.0)
                
            except asyncio.CancelledError:
                break
            except Exception:
                await asyncio.sleep(1.0)
    
    async def _execute_task(self, task: ScheduledTask) -> None:
        """Execute a scheduled task.
        
        Args:
            task: Task to execute
        """
        task.state = TaskState.RUNNING
        task.last_run = datetime.utcnow()
        
        try:
            await task.func(*task.args, **task.kwargs)
            
            task.state = TaskState.COMPLETED
            task.run_count += 1
            task.failure_count = 0
            
        except Exception as e:
            task.failure_count += 1
            
            if task.failure_count >= task.max_failures:
                task.state = TaskState.FAILED
                task.enabled = False
            else:
                task.state = TaskState.FAILED
        
        finally:
            task.next_run = datetime.utcnow() + timedelta(seconds=task.interval_seconds)
            
            if task.task_id in self._running_tasks:
                del self._running_tasks[task.task_id]
    
    def get_task_status(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Get status of a scheduled task.
        
        Args:
            task_id: Task identifier
            
        Returns:
            Task status dictionary or None
        """
        task = self._tasks.get(task_id)
        if not task:
            return None
        
        return {
            "task_id": task.task_id,
            "name": task.name,
            "state": task.state.value,
            "enabled": task.enabled,
            "interval_seconds": task.interval_seconds,
            "last_run": task.last_run.isoformat() if task.last_run else None,
            "next_run": task.next_run.isoformat() if task.next_run else None,
            "run_count": task.run_count,
            "failure_count": task.failure_count,
        }
    
    def get_all_status(self) -> List[Dict[str, Any]]:
        """Get status of all scheduled tasks.
        
        Returns:
            List of task status dictionaries
        """
        return [
            self.get_task_status(task_id)
            for task_id in self._tasks
        ]
    
    def get_stats(self) -> Dict[str, Any]:
        """Get scheduler statistics.
        
        Returns:
            Scheduler statistics dictionary
        """
        states = {}
        for task in self._tasks.values():
            state = task.state.value
            states[state] = states.get(state, 0) + 1
        
        return {
            "total_tasks": len(self._tasks),
            "running_tasks": len(self._running_tasks),
            "states": states,
            "is_running": self._running,
        }
