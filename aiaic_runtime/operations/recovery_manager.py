"""Recovery Manager for AIAIC Platform Runtime.

Handles automatic recovery from failures and service disruptions.
"""

import asyncio
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Coroutine, Dict, List, Optional
from dataclasses import dataclass, field
import uuid


class RecoveryState(Enum):
    """Recovery states."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class RecoveryAction(Enum):
    """Types of recovery actions."""
    RESTART_SERVICE = "restart_service"
    RESTART_WORKER = "restart_worker"
    FAILOVER = "failover"
    SKIP = "skip"
    ALERT = "alert"


@dataclass
class RecoveryRule:
    """Rule for handling specific failure types."""
    failure_type: str
    actions: List[RecoveryAction]
    max_attempts: int = 3
    cooldown_seconds: float = 60.0


@dataclass
class RecoveryAttempt:
    """Record of a recovery attempt."""
    attempt_id: str
    action: RecoveryAction
    timestamp: datetime
    success: bool
    error: Optional[str] = None


@dataclass
class RecoveryPlan:
    """Recovery plan for a failed component."""
    plan_id: str
    component: str
    failure_type: str
    state: RecoveryState = RecoveryState.PENDING
    attempts: List[RecoveryAttempt] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None


class RecoveryManager:
    """Manages automatic recovery from failures.
    
    Responsibilities:
    - Detect component failures
    - Execute recovery actions
    - Track recovery attempts
    - Enforce recovery limits
    """
    
    def __init__(self):
        """Initialize RecoveryManager."""
        self._rules: Dict[str, RecoveryRule] = {}
        self._plans: Dict[str, RecoveryPlan] = {}
        self._action_handlers: Dict[RecoveryAction, Callable] = {}
        self._failure_counts: Dict[str, int] = {}
        self._last_recovery: Dict[str, datetime] = {}
    
    @property
    def plans(self) -> Dict[str, RecoveryPlan]:
        """Get all recovery plans."""
        return self._plans.copy()
    
    def register_rule(self, rule: RecoveryRule) -> None:
        """Register a recovery rule.
        
        Args:
            rule: Recovery rule to register
        """
        self._rules[rule.failure_type] = rule
    
    def register_action_handler(
        self,
        action: RecoveryAction,
        handler: Callable[..., Coroutine[Any, Any, bool]]
    ) -> None:
        """Register a handler for a recovery action.
        
        Args:
            action: Recovery action type
            handler: Async handler function
        """
        self._action_handlers[action] = handler
    
    async def handle_failure(
        self,
        component: str,
        failure_type: str,
        details: Optional[Dict[str, Any]] = None,
    ) -> Optional[RecoveryPlan]:
        """Handle a component failure.
        
        Args:
            component: Failed component name
            failure_type: Type of failure
            details: Failure details
            
        Returns:
            RecoveryPlan if recovery was initiated, None otherwise
        """
        key = f"{component}:{failure_type}"
        self._failure_counts[key] = self._failure_counts.get(key, 0) + 1
        
        rule = self._rules.get(failure_type)
        if not rule:
            return None
        
        last_recovery = self._last_recovery.get(key)
        if last_recovery:
            elapsed = (datetime.utcnow() - last_recovery).total_seconds()
            if elapsed < rule.cooldown_seconds:
                return None
        
        if self._failure_counts[key] > rule.max_attempts:
            return None
        
        plan = RecoveryPlan(
            plan_id=str(uuid.uuid4()),
            component=component,
            failure_type=failure_type,
        )
        
        self._plans[plan.plan_id] = plan
        
        asyncio.create_task(self._execute_recovery(plan, rule))
        
        return plan
    
    async def _execute_recovery(
        self,
        plan: RecoveryPlan,
        rule: RecoveryRule
    ) -> None:
        """Execute recovery actions.
        
        Args:
            plan: Recovery plan
            rule: Recovery rule to follow
        """
        plan.state = RecoveryState.IN_PROGRESS
        
        for action in rule.actions:
            attempt = RecoveryAttempt(
                attempt_id=str(uuid.uuid4()),
                action=action,
                timestamp=datetime.utcnow(),
                success=False,
            )
            
            try:
                handler = self._action_handlers.get(action)
                if handler:
                    success = await handler(plan.component, plan.failure_type)
                    attempt.success = success
                    
                    if success:
                        plan.state = RecoveryState.COMPLETED
                        plan.completed_at = datetime.utcnow()
                        self._last_recovery[f"{plan.component}:{plan.failure_type}"] = datetime.utcnow()
                        self._failure_counts[f"{plan.component}:{plan.failure_type}"] = 0
                        return
                else:
                    attempt.error = f"No handler registered for action: {action}"
                    
            except Exception as e:
                attempt.error = str(e)
            
            plan.attempts.append(attempt)
        
        plan.state = RecoveryState.FAILED
        plan.completed_at = datetime.utcnow()
    
    def get_recovery_status(self, plan_id: str) -> Optional[Dict[str, Any]]:
        """Get recovery plan status.
        
        Args:
            plan_id: Plan identifier
            
        Returns:
            Plan status dictionary or None
        """
        plan = self._plans.get(plan_id)
        if not plan:
            return None
        
        return {
            "plan_id": plan.plan_id,
            "component": plan.component,
            "failure_type": plan.failure_type,
            "state": plan.state.value,
            "attempts": [
                {
                    "attempt_id": a.attempt_id,
                    "action": a.action.value,
                    "success": a.success,
                    "error": a.error,
                    "timestamp": a.timestamp.isoformat(),
                }
                for a in plan.attempts
            ],
            "created_at": plan.created_at.isoformat(),
            "completed_at": plan.completed_at.isoformat() if plan.completed_at else None,
        }
    
    def get_stats(self) -> Dict[str, Any]:
        """Get recovery manager statistics.
        
        Returns:
            Statistics dictionary
        """
        states = {}
        for plan in self._plans.values():
            state = plan.state.value
            states[state] = states.get(state, 0) + 1
        
        return {
            "total_plans": len(self._plans),
            "total_rules": len(self._rules),
            "states": states,
            "failure_counts": dict(self._failure_counts),
        }
