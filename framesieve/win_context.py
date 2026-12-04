"""Windows Explorer & third-party file manager context-menu integration for Frame by Frame (fbf).

Solves the classic Windows Explorer multi-file selection issue:
When a user selects N video files in Windows Explorer and clicks
"Process with Frame by Frame", Explorer spawns N separate processes simultaneously.

`fbf-context` coordinates those concurrent invocations using a short
debounce staging folder in `%TEMP%/fbf_batch_queue`:
1. Every invocation atomically appends its file path to the active batch file.
2. The first invocation acquires a leader lock, waits `debounce_ms` (default 350ms)
   for all sibling Explorer invocations to register their files, deduplicates the
   manifest, and opens ONE single terminal window (`wt`, `powershell`, or `cmd`)
   running `fbf --batch-file <manifest>`.
3. Third-party file managers that pass all selected files at once (`%*`) also work
   seamlessly through the same entry point.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Iterable, List, Optional


DEFAULT_VIDEO_EXTENSIONS = [
    "mp4",
    "mkv",
    "mov",
    "avi",
    "webm",
    "m4v",
    "wmv",
    "flv",
    "ts",
]


def _escape_reg_value(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def build_context_command(executable_path: str = "fbf-context") -> str:
    """Build the registry command invoked by Windows Explorer."""
    if executable_path.lower().endswith(".py") or executable_path.lower().endswith(".pyw"):
        pythonw = shutil.which("pythonw") or "pythonw"
        return f'"{pythonw}" "{executable_path}" "%1"'
    return f'"{executable_path}" "%1"'


def generate_install_reg(
    label: str = "Process with Frame by Frame",
    extensions: Optional[Iterable[str]] = None,
    scope: str = "hkcu",
    executable_path: str = "fbf-context",
    icon_path: Optional[str] = None,
) -> str:
    """Generate a valid Windows Registry (.reg) script for Explorer & 3rd-party shells."""
    exts = [e.strip().lstrip(".").lower() for e in (extensions or DEFAULT_VIDEO_EXTENSIONS) if e.strip()]
    root = "HKEY_LOCAL_MACHINE\\SOFTWARE\\Classes" if scope.lower() == "hklm" else "HKEY_CURRENT_USER\\Software\\Classes"
    command_str = _escape_reg_value(build_context_command(executable_path))
    label_escaped = _escape_reg_value(label)
    icon_escaped = _escape_reg_value(icon_path or "shell32.dll,115")

    lines = [
        "Windows Registry Editor Version 5.00",
        "",
        f"; Frame by Frame (fbf) Windows Explorer Context Menu ({scope.upper()})",
        "; Supports multi-file selection in a single terminal window via fbf-context",
        "",
    ]

    targets = [f"SystemFileAssociations\\.{ext}" for ext in exts] + ["Directory"]
    for target in targets:
        key_base = f"{root}\\{target}\\shell\\FrameByFrame"
        lines.extend(
            [
                f"[{key_base}]",
                f'@="{label_escaped}"',
                f'"Icon"="{icon_escaped}"',
                '"MultiSelectModel"="Player"',
                "",
                f"[{key_base}\\command]",
                f'@="{command_str}"',
                "",
            ]
        )

    return "\n".join(lines)


def generate_uninstall_reg(
    extensions: Optional[Iterable[str]] = None,
    scope: str = "hkcu",
) -> str:
    """Generate a .reg script that cleanly removes all Frame by Frame context menu entries."""
    exts = [e.strip().lstrip(".").lower() for e in (extensions or DEFAULT_VIDEO_EXTENSIONS) if e.strip()]
    root = "HKEY_LOCAL_MACHINE\\SOFTWARE\\Classes" if scope.lower() == "hklm" else "HKEY_CURRENT_USER\\Software\\Classes"

    lines = [
        "Windows Registry Editor Version 5.00",
        "",
        f"; Remove Frame by Frame (fbf) Windows Explorer Context Menu ({scope.upper()})",
        "",
    ]
    for ext in exts:
        lines.append(f"[-{root}\\SystemFileAssociations\\.{ext}\\shell\\FrameByFrame]")
    lines.append(f"[-{root}\\Directory\\shell\\FrameByFrame]")
    lines.append("")
    return "\n".join(lines)


def install_windows_registry(
    label: str = "Process with Frame by Frame",
    extensions: Optional[Iterable[str]] = None,
    scope: str = "hkcu",
    executable_path: Optional[str] = None,
) -> int:
    """Install context menu directly via winreg on Windows."""
    if os.name != "nt":
        raise RuntimeError(
            "Direct registry installation requires Windows. Use `fbf context-menu export-reg` on macOS/Linux."
        )
    import winreg  # type: ignore

    exts = [e.strip().lstrip(".").lower() for e in (extensions or DEFAULT_VIDEO_EXTENSIONS) if e.strip()]
    hive = winreg.HKEY_LOCAL_MACHINE if scope.lower() == "hklm" else winreg.HKEY_CURRENT_USER
    prefix = "SOFTWARE\\Classes" if scope.lower() == "hklm" else "Software\\Classes"

    exe = executable_path or shutil.which("fbf-context") or f"{sys.executable} -m framesieve.win_context"
    cmd_val = f'"{exe}" "%1"' if " -m " not in exe else f'{exe} "%1"'

    targets = [f"SystemFileAssociations\\.{ext}" for ext in exts] + ["Directory"]
    for target in targets:
        base_key_path = f"{prefix}\\{target}\\shell\\FrameByFrame"
        with winreg.CreateKey(hive, base_key_path) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, label)
            winreg.SetValueEx(key, "Icon", 0, winreg.REG_SZ, "shell32.dll,115")
            winreg.SetValueEx(key, "MultiSelectModel", 0, winreg.REG_SZ, "Player")
        with winreg.CreateKey(hive, f"{base_key_path}\\command") as cmd_key:
            winreg.SetValueEx(cmd_key, "", 0, winreg.REG_SZ, cmd_val)
    return len(targets)


def uninstall_windows_registry(
    extensions: Optional[Iterable[str]] = None,
    scope: str = "hkcu",
) -> int:
    """Remove Frame by Frame context menu entries from Windows Registry."""
    if os.name != "nt":
        raise RuntimeError("Direct registry removal requires Windows.")
    import winreg  # type: ignore

    exts = [e.strip().lstrip(".").lower() for e in (extensions or DEFAULT_VIDEO_EXTENSIONS) if e.strip()]
    hive = winreg.HKEY_LOCAL_MACHINE if scope.lower() == "hklm" else winreg.HKEY_CURRENT_USER
    prefix = "SOFTWARE\\Classes" if scope.lower() == "hklm" else "Software\\Classes"

    removed = 0
    targets = [f"SystemFileAssociations\\.{ext}" for ext in exts] + ["Directory"]
    for target in targets:
        base_key_path = f"{prefix}\\{target}\\shell\\FrameByFrame"
        for sub in (f"{base_key_path}\\command", base_key_path):
            try:
                winreg.DeleteKey(hive, sub)
                removed += 1
            except FileNotFoundError:
                pass
    return removed


def build_terminal_launch_args(
    batch_file: Path,
    shell: str = "wt",
    keep_open: bool = True,
    extra_args: Optional[List[str]] = None,
) -> List[str]:
    """Build command array to launch Frame by Frame (fbf) inside Windows Terminal, PowerShell, or CMD."""
    fbf_cmd = shutil.which("fbf") or f'"{sys.executable}" -m fbf'
    extra = " ".join(extra_args or [])
    inner_cmd = f'{fbf_cmd} --batch-file "{batch_file}" {extra}'.strip()

    shell_norm = shell.lower().strip()
    if shell_norm == "wt" and shutil.which("wt"):
        ps_flag = "-NoExit" if keep_open else ""
        return ["wt", "powershell", ps_flag, "-Command", inner_cmd] if ps_flag else [
            "wt",
            "powershell",
            "-Command",
            inner_cmd,
        ]
    if shell_norm in ("powershell", "pwsh"):
        ps_bin = shutil.which("pwsh") or "powershell"
        args = [ps_bin]
        if keep_open:
            args.append("-NoExit")
        args.extend(["-Command", inner_cmd])
        return args

    cmd_flag = "/k" if keep_open else "/c"
    return ["cmd.exe", cmd_flag, inner_cmd]


def collect_multiselect_batch(
    incoming_paths: List[str],
    queue_dir: Optional[Path] = None,
    debounce_ms: int = 350,
) -> Optional[List[str]]:
    """Aggregate simultaneous Explorer invocations into one deduplicated file list."""
    staging_root = queue_dir or (Path(tempfile.gettempdir()) / "fbf_batch_queue")
    staging_root.mkdir(parents=True, exist_ok=True)
    lock_file = staging_root / "leader.lock"
    items_file = staging_root / "pending_paths.txt"

    with open(items_file, "a", encoding="utf-8") as handle:
        for path in incoming_paths:
            if path.strip():
                handle.write(f"{path.strip()}\n")

    try:
        fd = os.open(str(lock_file), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode("ascii"))
        os.close(fd)
    except FileExistsError:
        return None

    try:
        time.sleep(max(0.05, debounce_ms / 1000.0))
        if not items_file.exists():
            return []
        raw_lines = items_file.read_text(encoding="utf-8").splitlines()
        try:
            items_file.unlink()
        except OSError:
            pass
    finally:
        try:
            lock_file.unlink()
        except OSError:
            pass

    seen: set[str] = set()
    unique: List[str] = []
    for line in raw_lines:
        clean = line.strip()
        if clean and clean not in seen:
            seen.add(clean)
            unique.append(clean)
    return unique


def context_entry_main(argv: Optional[List[str]] = None) -> int:
    """Entry point for `fbf-context` called by Windows Explorer context menu."""
    from framesieve.config import load_config

    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        return 0

    config, _ = load_config()
    win_cfg = config.get("windows", {})
    debounce_ms = int(win_cfg.get("debounce-ms", 350))
    shell = str(win_cfg.get("shell", "wt"))
    keep_open = bool(win_cfg.get("keep-open", True))

    batch = collect_multiselect_batch(args, debounce_ms=debounce_ms)
    if not batch:
        return 0

    manifest_path = Path(tempfile.gettempdir()) / f"fbf_batch_{int(time.time() * 1000)}.txt"
    manifest_path.write_text("\n".join(batch) + "\n", encoding="utf-8")

    launch_cmd = build_terminal_launch_args(
        batch_file=manifest_path,
        shell=shell,
        keep_open=keep_open,
    )
    creation_flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    subprocess.Popen(launch_cmd, creationflags=creation_flags)
    return 0


if __name__ == "__main__":
    sys.exit(context_entry_main())
