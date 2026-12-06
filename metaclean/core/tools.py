"""Bundled external binary resolver and safe subprocess runner."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


class CancelledError(Exception):
    """Raised when an operation is cooperatively cancelled."""


@dataclass(slots=True)
class SubprocessResult:
    returncode: int
    stdout: str
    stderr: str
    cancelled: bool = False
    timed_out: bool = False


class ToolResolver:
    """Resolves bundled ExifTool, FFmpeg, and FFprobe paths with offline priority."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self._base_dir = base_dir

    def _candidate_roots(self) -> list[Path]:
        roots: list[Path] = []
        if self._base_dir is not None:
            roots.append(self._base_dir)
        # PyInstaller frozen bundle root (_MEIPASS)
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            roots.append(Path(meipass))
        # Frozen executable directory
        if getattr(sys, "frozen", False):
            exe_dir = Path(sys.executable).resolve().parent
            roots.append(exe_dir)
            roots.append(exe_dir / "_internal")
        # Development repository root (metaclean/core/tools.py -> repo root)
        repo_root = Path(__file__).resolve().parent.parent.parent
        roots.append(repo_root)
        return roots

    def resolve(self, tool_name: str) -> Path:
        """Return absolute path to exiftool, ffmpeg, or ffprobe."""
        rel_candidates: dict[str, list[str]] = {
            "exiftool": [
                "vendor/exiftool/exiftool.exe",
                "vendor/exiftool/ExifTool.exe",
                "vendor/exiftool.exe",
            ],
            "ffmpeg": [
                "vendor/ffmpeg/ffmpeg.exe",
                "vendor/ffmpeg.exe",
            ],
            "ffprobe": [
                "vendor/ffmpeg/ffprobe.exe",
                "vendor/ffprobe.exe",
            ],
        }
        if tool_name not in rel_candidates:
            raise ValueError(f"Unknown tool: {tool_name}")

        for root in self._candidate_roots():
            for rel in rel_candidates[tool_name]:
                candidate = root / rel
                if candidate.is_file():
                    return candidate.resolve()

        # Fallback to PATH in non-frozen / dev environments
        which = shutil.which(tool_name)
        if which:
            return Path(which).resolve()

        raise FileNotFoundError(
            f"Required dependency '{tool_name}' was not found in bundled vendor/ or PATH."
        )

    @property
    def exiftool(self) -> Path:
        return self.resolve("exiftool")

    @property
    def ffmpeg(self) -> Path:
        return self.resolve("ffmpeg")

    @property
    def ffprobe(self) -> Path:
        return self.resolve("ffprobe")

    def verify_all(self) -> dict[str, Path]:
        return {
            "exiftool": self.exiftool,
            "ffmpeg": self.ffmpeg,
            "ffprobe": self.ffprobe,
        }


_DEFAULT_RESOLVER = ToolResolver()


def get_tool_resolver() -> ToolResolver:
    return _DEFAULT_RESOLVER


def _win_creation_flags() -> int:
    if os.name == "nt":
        return subprocess.CREATE_NO_WINDOW
    return 0


def run_subprocess(
    args: list[str],
    *,
    timeout: float | None = 300.0,
    cancel_event: threading.Event | None = None,
    stdout_line_callback: Callable[[str], None] | None = None,
    cwd: Path | None = None,
) -> SubprocessResult:
    """Run an external binary safely without shell=True, supporting cancellation and Unicode."""
    if cancel_event is not None and cancel_event.is_set():
        return SubprocessResult(returncode=-1, stdout="", stderr="Cancelled", cancelled=True)

    env = os.environ.copy()
    env.setdefault("PYTHONIOENCODING", "utf-8")

    proc = subprocess.Popen(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        cwd=str(cwd) if cwd else None,
        env=env,
        creationflags=_win_creation_flags(),
    )

    stdout_chunks: list[str] = []
    stderr_chunks: list[str] = []

    def _read_stdout() -> None:
        assert proc.stdout is not None
        if stdout_line_callback is not None:
            for raw_line in iter(proc.stdout.readline, b""):
                text = raw_line.decode("utf-8", errors="replace")
                stdout_chunks.append(text)
                try:
                    stdout_line_callback(text.strip())
                except Exception:
                    pass
        else:
            data = proc.stdout.read()
            if data:
                stdout_chunks.append(data.decode("utf-8", errors="replace"))
        proc.stdout.close()

    def _read_stderr() -> None:
        assert proc.stderr is not None
        data = proc.stderr.read()
        if data:
            stderr_chunks.append(data.decode("utf-8", errors="replace"))
        proc.stderr.close()

    t_out = threading.Thread(target=_read_stdout, daemon=True)
    t_err = threading.Thread(target=_read_stderr, daemon=True)
    t_out.start()
    t_err.start()

    start = time.monotonic()
    cancelled = False
    timed_out = False

    while True:
        ret = proc.poll()
        if ret is not None:
            break
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            _terminate_proc(proc)
            break
        if timeout is not None and (time.monotonic() - start) > timeout:
            timed_out = True
            _terminate_proc(proc)
            break
        time.sleep(0.05)

    t_out.join(timeout=5.0)
    t_err.join(timeout=5.0)

    return SubprocessResult(
        returncode=proc.returncode if proc.returncode is not None else -1,
        stdout="".join(stdout_chunks),
        stderr="".join(stderr_chunks),
        cancelled=cancelled,
        timed_out=timed_out,
    )


def _terminate_proc(proc: subprocess.Popen[bytes]) -> None:
    try:
        proc.terminate()
        try:
            proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2.0)
    except OSError:
        pass


def run_exiftool(
    args: list[str],
    file_path: Path,
    *,
    resolver: ToolResolver | None = None,
    timeout: float | None = 120.0,
    cancel_event: threading.Event | None = None,
) -> SubprocessResult:
    """Run ExifTool with a UTF-8 argfile (-@) so Windows handles full Unicode paths safely."""
    import tempfile

    resolver = resolver or get_tool_resolver()
    arg_lines = ["-charset", "filename=UTF8", *args, str(file_path)]
    tmp_arg = Path(tempfile.mktemp(prefix="mc_et_", suffix=".args"))
    try:
        tmp_arg.write_text("\n".join(arg_lines) + "\n", encoding="utf-8")
        return run_subprocess(
            [str(resolver.exiftool), "-@", str(tmp_arg)],
            timeout=timeout,
            cancel_event=cancel_event,
        )
    finally:
        try:
            tmp_arg.unlink(missing_ok=True)
        except OSError:
            pass

