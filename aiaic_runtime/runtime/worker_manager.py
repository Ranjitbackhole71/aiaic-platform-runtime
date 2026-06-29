"""Worker Manager for AIAIC Platform Runtime.

Manages background workers, task execution, and worker lifecycle.
"""

import asyncio
import time
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Coroutine, Dict, List, Optional
from dataclasses import dataclass, field
import uuid
import traceback


class WorkerStatus(Enum):
    """Worker lifecycle states."""
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPING = "stopping"
    STOPPED = "stopped"
    FAILED = "failed"


class TaskStatus(Enum):
    """Task execution states."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RETRYING = "retrying"


@dataclass
class WorkerInfo:
    """Information about a worker."""
    worker_id: str
    name: str
    status: WorkerStatus = WorkerStatus.IDLE
    current_task: Optional[str] = None
    tasks_completed: int = 0
    tasks_failed: int = 0
    started_at: Optional[datetime] = None
    last_activity: Optional[datetime] = None
    error_message: Optional[str] = None


@dataclass
class TaskInfo:
    """Information about a task."""
    task_id: str
    name: str
    status: TaskStatus = TaskStatus.PENDING
    worker_id: Optional[str] = None
    created_at: datetime = field(default_factory=datetime.utcnow)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    result: Any = None
    error: Optional[str] = None
    retry_count: int = 0
    max_retries: int = 3
    timeout: float = 300.0
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class RetryPolicy:
    """Configuration for task retry behavior."""
    max_retries: int = 3
    backoff_factor: float = 2.0
    max_delay: float = 60.0
    retry_on: Optional[List[type]] = None


TaskFunction = Callable[..., Coroutine[Any, Any, Any]]


class WorkerManager:
    """Manages background workers and task execution.
    
    Responsibilities:
    - Worker lifecycle management
    - Task queuing and execution
    - Retry policy enforcement
    - Worker health monitoring
    - Graceful shutdown coordination
    """
    
    def __init__(self, max_workers: int = 10, default_retry_policy: Optional[RetryPolicy] = None):
        """Initialize WorkerManager.
        
        Args:
            max_workers: Maximum concurrent workers
            default_retry_policy: Default retry policy for tasks
        """
        self.max_workers = max_workers
        self.default_retry_policy = default_retry_policy or RetryPolicy()
        
        self._workers: Dict[str, WorkerInfo] = {}
        self._tasks: Dict[str, TaskInfo] = {}
        self._task_queue: asyncio.Queue = asyncio.Queue()
        self._running = False
        self._shutdown_event = asyncio.Event()
        self._worker_tasks: Dict[str, asyncio.Task] = {}
    
    @property
    def workers(self) -> Dict[str, WorkerInfo]:
        """Get all registered workers."""
        return self._workers.copy()
    
    @property
    def tasks(self) -> Dict[str, TaskInfo]:
        """Get all tasks."""
        return self._tasks.copy()
    
    @property
    def pending_tasks(self) -> List[TaskInfo]:
        """Get all pending tasks."""
        return [t for t in self._tasks.values() if t.status == TaskStatus.PENDING]
    
    @property
    def running_tasks(self) -> List[TaskInfo]:
        """Get all running tasks."""
        return [t for t in self._tasks.values() if t.status == TaskStatus.RUNNING]
    
    async def start(self) -> None:
        """Start the worker manager and spawn worker tasks."""
        if self._running:
            return
        
        self._running = True
        self._shutdown_event.clear()
        
        for i in range(self.max_workers):
            worker_id = f"worker-{i+1}"
            worker = WorkerInfo(
                worker_id=worker_id,
                name=f"BackgroundWorker-{i+1}",
                status=WorkerStatus.IDLE,
            )
            self._workers[worker_id] = worker
            self._worker_tasks[worker_id] = asyncio.create_task(
                self._worker_loop(worker_id)
            )
    
    async def stop(self, timeout: float = 30.0) -> None:
        """Stop all workers gracefully.
        
        Args:
            timeout: Maximum time to wait for workers to stop
        """
        if not self._running:
            return
        
        self._running = False
        self._shutdown_event.set()
        
        for worker_id, worker in self._workers.items():
            worker.status = WorkerStatus.STOPPING
        
        done, pending = await asyncio.wait(
            self._worker_tasks.values(),
            timeout=timeout
        )
        
        for task in pending:
            task.cancel()
        
        for worker_id, worker in self._workers.items():
            worker.status = WorkerStatus.STOPPED
    
    async def _worker_loop(self, worker_id: str) -> None:
        """Main loop for a worker.
        
        Args:
            worker_id: Worker identifier
        """
        worker = self._workers.get(worker_id)
        if not worker:
            return
        
        while self._running:
            try:
                task_entry = await asyncio.wait_for(
                    self._task_queue.get(),
                    timeout=1.0
                )
            except asyncio.TimeoutError:
                continue
            
            task_id, task_func, args, kwargs, retry_policy = task_entry
            
            task = self._tasks.get(task_id)
            if not task or task.status == TaskStatus.CANCELLED:
                continue
            
            worker.status = WorkerStatus.RUNNING
            worker.current_task = task_id
            worker.last_activity = datetime.utcnow()
            
            task.status = TaskStatus.RUNNING
            task.worker_id = worker_id
            task.started_at = datetime.utcnow()
            
            try:
                result = await asyncio.wait_for(
                    task_func(*args, **kwargs),
                    timeout=task.timeout
                )
                
                task.status = TaskStatus.COMPLETED
                task.result = result
                task.completed_at = datetime.utcnow()
                worker.tasks_completed += 1
                
            except asyncio.TimeoutError:
                task.status = TaskStatus.FAILED
                task.error = f"Task timed out after {task.timeout}s"
                task.completed_at = datetime.utcnow()
                worker.tasks_failed += 1
                
            except Exception as e:
                if task.retry_count < retry_policy.max_retries:
                    task.retry_count += 1
                    task.status = TaskStatus.RETRYING
                    
                    delay = min(
                        retry_policy.backoff_factor ** task.retry_count,
                        retry_policy.max_delay
                    )
                    
                    await asyncio.sleep(delay)
                    
                    task.status = TaskStatus.PENDING
                    await self._task_queue.put(
                        (task_id, task_func, args, kwargs, retry_policy)
                    )
                else:
                    task.status = TaskStatus.FAILED
                    task.error = f"{type(e).__name__}: {str(e)}"
                    task.completed_at = datetime.utcnow()
                    worker.tasks_failed += 1
            
            finally:
                worker.current_task = None
                worker.status = WorkerStatus.IDLE
                worker.last_activity = datetime.utcnow()
    
    async def submit_task(
        self,
        name: str,
        func: TaskFunction,
        args: tuple = (),
        kwargs: Optional[Dict[str, Any]] = None,
        timeout: float = 300.0,
        max_retries: Optional[int] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> TaskInfo:
        """Submit a task for execution.
        
        Args:
            name: Task name
            func: Async function to execute
            args: Positional arguments
            kwargs: Keyword arguments
            timeout: Task timeout in seconds
            max_retries: Maximum retry attempts (overrides default)
            metadata: Additional task metadata
            
        Returns:
            TaskInfo for the submitted task
        """
        task_id = str(uuid.uuid4())
        
        retry_policy = RetryPolicy(
            max_retries=max_retries if max_retries is not None else self.default_retry_policy.max_retries,
            backoff_factor=self.default_retry_policy.backoff_factor,
            max_delay=self.default_retry_policy.max_delay,
        )
        
        task = TaskInfo(
            task_id=task_id,
            name=name,
            status=TaskStatus.PENDING,
            timeout=timeout,
            max_retries=retry_policy.max_retries,
            metadata=metadata or {},
        )
        
        self._tasks[task_id] = task
        
        await self._task_queue.put(
            (task_id, func, args, kwargs or {}, retry_policy)
        )
        
        return task
    
    def cancel_task(self, task_id: str) -> bool:
        """Cancel a pending task.
        
        Args:
            task_id: Task identifier
            
        Returns:
            True if task was cancelled, False otherwise
        """
        task = self._tasks.get(task_id)
        if not task:
            return False
        
        if task.status == TaskStatus.PENDING:
            task.status = TaskStatus.CANCELLED
            task.completed_at = datetime.utcnow()
            return True
        
        return False
    
    def get_task(self, task_id: str) -> Optional[TaskInfo]:
        """Get task information.
        
        Args:
            task_id: Task identifier
            
        Returns:
            TaskInfo if found, None otherwise
        """
        return self._tasks.get(task_id)
    
    def get_worker(self, worker_id: str) -> Optional[WorkerInfo]:
        """Get worker information.
        
        Args:
            worker_id: Worker identifier
            
        Returns:
            WorkerInfo if found, None otherwise
        """
        return self._workers.get(worker_id)
    
    def get_stats(self) -> Dict[str, Any]:
        """Get worker manager statistics.
        
        Returns:
            Dictionary with worker and task statistics
        """
        total_tasks = len(self._tasks)
        completed = len([t for t in self._tasks.values() if t.status == TaskStatus.COMPLETED])
        failed = len([t for t in self._tasks.values() if t.status == TaskStatus.FAILED])
        running = len([t for t in self._tasks.values() if t.status == TaskStatus.RUNNING])
        pending = len([t for t in self._tasks.values() if t.status == TaskStatus.PENDING])
        
        active_workers = len([w for w in self._workers.values() if w.status == WorkerStatus.RUNNING])
        idle_workers = len([w for w in self._workers.values() if w.status == WorkerStatus.IDLE])
        
        return {
            "total_workers": len(self._workers),
            "active_workers": active_workers,
            "idle_workers": idle_workers,
            "total_tasks": total_tasks,
            "completed_tasks": completed,
            "failed_tasks": failed,
            "running_tasks": running,
            "pending_tasks": pending,
            "queue_size": self._task_queue.qsize(),
        }
    
    async def drain(self, timeout: float = 60.0) -> bool:
        """Wait for all pending tasks to complete.
        
        Args:
            timeout: Maximum time to wait
            
        Returns:
            True if all tasks completed, False if timed out
        """
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            if self._task_queue.empty() and not self.running_tasks:
                return True
            await asyncio.sleep(0.1)
        
        return False
