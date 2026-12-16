"""Zantr: a private research archive built from Dan Zanger's newsletters."""

import os

__version__ = "0.1.0"

# Bump a version when the code behind it changes what it produces. Checkpoints compare these, so only the
# affected stage is redone on the next run.
VERSIONS = {
    "schema": "1",
    "parse": "4",
    "segment": "1",
    "tags": "2",
    "prompts": "1",
    "digest": "2",
    "rules": "3",
    "records": "1",
    "reconcile": "2",
    "metrics": "3",
    "learning": "2",
}

# Should onnxruntime ever be installed next to this package after all (see pyproject.toml), it must not report to Microsoft.
os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")
