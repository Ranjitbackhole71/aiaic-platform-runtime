# AIAIC Platform Runtime

Standalone production platform for AI-assisted infrastructure control. This repository contains the core runtime components that will later be consumed by TANTRA as a dependency.

## Architecture

```
aiaic_runtime/
├── runtime/           # Core platform runtime
│   ├── platform_runtime.py      # Central orchestrator
│   ├── configuration_manager.py # Configuration management
│   ├── environment_loader.py    # Environment variable management
│   ├── service_registry.py      # Service registration and discovery
│   ├── worker_manager.py        # Background worker management
│   └── runtime_supervisor.py    # Runtime supervision
├── observability/     # Observability package
│   ├── health_aggregator.py     # Health status aggregation
│   ├── metrics_collector.py     # Metrics collection
│   ├── structured_logger.py     # Structured JSON logging
│   └── telemetry_service.py     # Telemetry collection
└── operations/        # Operations package
    ├── scheduler_supervisor.py  # Scheduled task management
    ├── background_worker_controller.py  # Worker control
    ├── retry_manager.py         # Retry logic
    └── recovery_manager.py      # Recovery management
```

## Installation

```bash
pip install -e ".[dev]"
```

## Development

```bash
# Install development dependencies
pip install -r requirements-dev.txt

# Run tests
pytest

# Run linting
ruff check .

# Run type checking
mypy aiaic_runtime/
```

## Usage

```python
from aiaic_runtime.runtime import PlatformRuntime

# Initialize and start the platform
runtime = PlatformRuntime(environment="production")
await runtime.start()

# Get platform status
status = runtime.get_status()
print(f"Platform version: {status.version}")
print(f"Environment: {status.environment}")
```

## License

MIT
