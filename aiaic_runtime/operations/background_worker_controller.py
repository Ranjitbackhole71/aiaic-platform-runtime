"""Background Worker Controller for AIAIC Platform Runtime.

Manages background worker processes with supervision and recovery.
"""

import asyncio
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Coroutine, Dict, List, Optional
from dataclasses import dataclass, field
import uuid


class WorkerState(Enum):
    """Worker states."""
    IDLE = "idle"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    FAILED = "failed"
    RECOVERING = "recovering"


@dataclass
class WorkerConfig:
    """Worker configuration."""
    name: str
    func: Callable[..., Coroutine[Any, Any, Any]]
    args: tuple = ()
    kwargs: Dict[str, Any] = field(default_factory=dict)
    auto_restart: bool = True
    max_restarts: int = 3
    restart_delay: float = 5.0
    health_check_interval: float = 30.0


@dataclass
class WorkerInfo:
    """Worker runtime information."""
    worker_id: str
    config: WorkerConfig
    state: WorkerState = WorkerState.IDLE
    started_at: Optional[datetime] = None
    stopped_at: Optional[datetime] = None
    restart_count: int = 0
    last_error: Optional[str] = None
    task: Optional[asyncio.Task] = None


class BackgroundWorkerController:
    """Controls and supervises background workers.
    
    Responsibilities:
    - Start and stop background workers
    - Monitor worker health
    - Automatically restart failed workers
    - Provide worker status and metrics
    """
    
    def __init__(self):
        """Initialize BackgroundWorkerController."""
        self._workers: Dict[str, WorkerInfo] = {}
        self._running = False
    
    @property
    def workers(self) -> Dict[str, WorkerInfo]:
        """Get all registered workers."""
        return self._workers.copy()
    
    @property
    def running(self) -> bool:
        """Check if controller is running."""
        return self._running
    
    def register_worker(
        self,
        name: str,
        func: Callable[..., Coroutine[Any, Any, Any]],
        args: tuple = (),
        kwargs: Optional[Dict[str, Any]] = None,
        auto_restart: bool = True,
        max_restarts: int = 3,
        restart_delay: float = 5.0,
    ) -> str:
        """Register a background worker.
        
        Args:
            name: Worker name
            func: Async function to run
            args: Positional arguments
            kwargs: Keyword arguments
            auto_restart: Enable auto-restart on failure
            max_restarts: Maximum restart attempts
            restart_delay: Delay between restarts
            
        Returns:
            Worker ID
        """
        worker_id = str(uuid.uuid4())
        
        config = WorkerConfig(
            name=name,
            func=func,
            args=args,
            kwargs=kwargs or {},
            auto_restart=auto_restart,
            max_restarts=max_restarts,
            restart_delay=restart_delay,
        )
        
        worker = WorkerInfo(
            worker_id=worker_id,
            config=config,
        )
        
        self._workers[worker_id] = worker
        return worker_id
    
    def unregister_worker(self, worker_id: str) -> bool:
        """Unregister a worker.
        
        Args:
            worker_id: Worker identifier
            
        Returns:
            True if worker was unregistered
        """
        worker = self._workers.get(worker_id)
        if not worker:
            return False
        
        if worker.task and not worker.task.done():
            worker.task.cancel()
        
        del self._workers[worker_id]
        return True
    
    async def start_worker(self, worker_id: str) -> bool:
        """Start a specific worker.
        
        Args:
            worker_id: Worker identifier
            
        Returns:
            True if worker started successfully
        """
        worker = self._workers.get(worker_id)
        if not worker:
            return False
        
        if worker.state == WorkerState.RUNNING:
            return True
        
        worker.state = WorkerState.STARTING
        worker.started_at = datetime.utcnow()
        
        worker.task = asyncio.create_task(
            self._run_worker(worker)
        )
        
        return True
    
    async def stop_worker(self, worker_id: str, timeout: float = 10.0) -> bool:
        """Stop a specific worker.
        
        Args:
            worker_id: Worker identifier
            timeout: Timeout for graceful shutdown
            
        Returns:
            True if worker stopped successfully
        """
        worker = self._workers.get(worker_id)
        if not worker:
            return False
        
        if worker.state != WorkerState.RUNNING:
            return True
        
        worker.state = WorkerState.STOPPING
        
        if worker.task and not worker.task.done():
            worker.task.cancel()
            try:
                await asyncio.wait_for(worker.task, timeout=timeout)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                pass
        
        worker.state = WorkerState.STOPPED
        worker.stopped_at = datetime.utcnow()
        return True
    
    async def _run_worker(self, worker: WorkerInfo) -> None:
        """Run a worker with supervision.
        
        Args:
            worker: Worker to run
        """
        while True:
            try:
                worker.state = WorkerState.RUNNING
                
                await worker.config.func(
                    *worker.config.args,
                    **worker.config.kwargs
                )
                
                break
                
            except asyncio.CancelledError:
                worker.state = WorkerState.STOPPED
                break
                
            except Exception as e:
                worker.last_error = str(e)
                
                if (
                    worker.config.auto_restart
                    and worker.restart_count < worker.config.max_restarts
                ):
                    worker.state = WorkerState.RECOVERING
                    worker.restart_count += 1
                    
                    await asyncio.sleep(worker.config.restart_delay)
                    
                else:
                    worker.state = WorkerState.FAILED
                    break
    
    async def start_all(self) -> None:
        """Start all registered workers."""
        self._running = True
        
        for worker_id in self._workers:
            await self.start_worker(worker_id)
    
    async def stop_all(self) -> None:
        """Stop all running workers."""
        self._running = False
        
        for worker_id in list(self._workers.keys()):
            await self.stop_worker(worker_id)
    
    def get_worker_status(self, worker_id: str) -> Optional[Dict[str, Any]]:
        """Get worker status.
        
        Args:
            worker_id: Worker identifier
            
        Returns:
            Worker status dictionary or None
        """
        worker = self._workers.get(worker_id)
        if not worker:
            return None
        
        return {
            "worker_id": worker.worker_id,
            "name": worker.config.name,
            "state": worker.state.value,
            "started_at": worker.started_at.isoformat() if worker.started_at else None,
            "stopped_at": worker.stopped_at.isoformat() if worker.stopped_at else None,
            "restart_count": worker.restart_count,
            "last_error": worker.last_error,
            "auto_restart": worker.config.auto_restart,
        }
    
    def get_all_status(self) -> List[Dict[str, Any]]:
        """Get status of all workers.
        
        Returns:
            List of worker status dictionaries
        """
        return [
            self.get_worker_status(worker_id)
            for worker_id in self._workers
        ]
    
    def get_stats(self) -> Dict[str, Any]:
        """Get controller statistics.
        
        Returns:
            Statistics dictionary
        """
        states = {}
        for worker in self._workers.values():
            state = worker.state.value
            states[state] = states.get(state, 0) + 1
        
        return {
            "total_workers": len(self._workers),
            "is_running": self._running,
            "states": states,
        }
