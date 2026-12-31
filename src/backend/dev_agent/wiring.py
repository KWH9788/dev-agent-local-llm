"""Composition root: register cross-engine lifecycle hooks and run trusted worker CLIs."""

import importlib
import sys

from dev_agent.application import projects
from dev_agent.engines.requirements.conversation import service as conversation
from dev_agent.engines.development import storage

from dev_agent.engines.development.execution import service as execution
from dev_agent.engines.qa.delivery import service as delivery
from dev_agent.engines.qa.verification import execution_feedback, schema
from dev_agent.engines.qa.verification import service as verification
from dev_agent.platform.shared import database, lifecycle


def wire():
    lifecycle.check_slot = projects.check_slot
    lifecycle.before_project_delete = projects.before_project_delete
    lifecycle.register_lock_recovery(verification.recover)
    lifecycle.register_lock_recovery(execution.recover)
    lifecycle.register_execution_listener(execution_feedback.on_execution_finished)


def initialize(connect):
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(%s)", (database.LOCK,))
        conversation.initialize(db)
        storage.initialize(db)
        schema.initialize(db)
        delivery.initialize(db)
        storage.recover_pending(db)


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
