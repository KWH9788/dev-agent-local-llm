"""Composition root: register cross-engine lifecycle hooks and run trusted worker CLIs."""

import importlib
import sys

from dev_agent.engines.development.execution import service as execution
from dev_agent.engines.qa.delivery import service as delivery
from dev_agent.engines.qa.verification import execution_feedback
from dev_agent.engines.qa.verification import service as verification
from dev_agent.platform.shared import lifecycle


def wire():
    lifecycle.register_initializer(verification.initialize)
    lifecycle.register_initializer(delivery.initialize)
    lifecycle.register_lock_recovery(verification.recover)
    lifecycle.register_lock_recovery(execution.recover)
    lifecycle.register_execution_listener(execution_feedback.on_execution_finished)


def main():
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python -m dev_agent.wiring <module> [args...]")
    wire()
    module_name = sys.argv[1]
    module = importlib.import_module(module_name)
    sys.argv = [module_name, *sys.argv[2:]]
    try:
        module.main()
    except Exception as error:
        if type(error).__name__ in ("HTTPException", "ValueError"):
            raise SystemExit(str(error)) from None
        raise


if __name__ == "__main__":
    main()
