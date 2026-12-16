"""Starts and stops pipeline runs from the site. One at a time, in a process of its own, so the site stays quick."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading

from ..config import ROOT, Settings

COMMANDS = {
    "process": ["process"],                         # everything that is new, with AI if it is switched on
    "process-without-ai": ["process", "--no-ai"],
    "sample": ["process", "--sample", "20"],        # a first taste before paying for the whole archive
    "rebuild": ["rebuild"],
}


class Busy(RuntimeError):
    pass


class Jobs:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.lock = threading.Lock()
        self.proc: subprocess.Popen | None = None
        self.kind: str | None = None
        self.next: str | None = None                # what to start when the present run ends

    @property
    def running(self) -> str | None:
        return self.kind if self.proc is not None and self.proc.poll() is None else None

    def start(self, kind: str) -> None:
        with self.lock:
            if self.running:
                raise Busy("A run is already in progress.")
            self._launch(kind)

    def rebuild_soon(self) -> str:
        return self.soon("rebuild")

    def soon(self, kind: str) -> str:
        """After an answer or a correction. Several in a row cause one more run, not one each, and none is forgotten."""
        with self.lock:
            if self.running:
                self.next = "process-without-ai" if "process-without-ai" in (kind, self.next) else kind
                return "queued"
            self._launch(kind)
            return "started"

    def stop(self) -> bool:
        """Asks the run this site started to stop. It finishes the unit in hand and keeps everything done so far."""
        with self.lock:
            if not self.running:
                return False
            self.next = None
            self.proc.send_signal(signal.SIGINT)
            return True

    def _launch(self, kind: str) -> None:
        self.settings.data_dir.mkdir(parents=True, exist_ok=True)
        log = (self.settings.data_dir / "run.log").open("ab")
        self.kind = kind
        self.proc = subprocess.Popen([sys.executable, "-m", "zantr.cli", "--workspace", self.settings.workspace, *COMMANDS[kind]], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, env={**os.environ, "PYTHONUNBUFFERED": "1"})
        threading.Thread(target=self._wait, args=(self.proc, log), daemon=True).start()

    def _wait(self, proc: subprocess.Popen, log) -> None:
        proc.wait()
        log.close()
        with self.lock:
            if self.next and self.proc is proc:
                kind, self.next = self.next, None
                self._launch(kind)
