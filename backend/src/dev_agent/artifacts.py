"""Supported generated application formats and fixed execution commands."""

RUNTIMES = {
    "python-3.12-stdlib": {
        "files": {"app.py", "test_app.py", "README.md"},
        "image": "python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258",
        "run_command": ["python", "app.py"],
        "test_command": ["python", "-m", "unittest", "test_app"],
    },
    "node-22-stdlib": {
        "files": {"app.mjs", "test_app.mjs", "README.md"},
        "image": "node:22-bookworm-slim@sha256:c3de60bf2f9dd0ac6370e6117950ff62d6e339527e7472301c9c78a017978392",
        "run_command": ["node", "app.mjs"],
        "test_command": ["node", "--test", "test_app.mjs"],
    },
}


def validate(files, implementation):
    runtime = "python-3.12-stdlib"
    if implementation is not None:
        if (not isinstance(implementation, dict) or set(implementation) != {"runtime", "reason"}
                or not isinstance(implementation["reason"], str)
                or not 1 <= len(implementation["reason"].strip()) <= 4000):
            raise ValueError("Invalid implementation decision")
        runtime = implementation["runtime"]
    if not isinstance(runtime, str) or runtime not in RUNTIMES:
        raise ValueError("Unsupported runtime")
    if (not isinstance(files, dict) or set(files) != RUNTIMES[runtime]["files"]
            or any(not isinstance(value, str) or not value.strip() or len(value) > 50000
                   for value in files.values())):
        raise ValueError("Invalid generated files")
    return runtime
