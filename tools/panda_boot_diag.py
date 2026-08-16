#!/usr/bin/env python3
"""Boot-time durable diagnostics for Panda/USB/manager failures."""

from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
import traceback
from typing import Any

BASE = Path("/data/panda_diag")
MAX_LOG_BYTES = 16 * 1024 * 1024
BOOT_ID = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
RUN_DIR = BASE / BOOT_ID
STOP = threading.Event()


def now() -> dict[str, float]:
  return {"wall": time.time(), "mono": time.monotonic()}


class DurableWriter:
  def __init__(self, name: str):
    self.path = RUN_DIR / name
    self.f = self.path.open("a", encoding="utf-8", buffering=1)
    self.lock = threading.Lock()
    self.last_sync = 0.0

  def rotate_if_needed(self) -> None:
    if self.f.tell() < MAX_LOG_BYTES:
      return
    self.f.flush()
    os.fsync(self.f.fileno())
    self.f.close()
    previous = self.path.with_suffix(self.path.suffix + ".1")
    try:
      previous.unlink()
    except FileNotFoundError:
      pass
    os.replace(self.path, previous)
    self.f = self.path.open("a", encoding="utf-8", buffering=1)

  def write(self, value: Any, force: bool = False) -> None:
    if not isinstance(value, str):
      value = json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))
    with self.lock:
      self.rotate_if_needed()
      self.f.write(value.rstrip("\n") + "\n")
      self.f.flush()
      t = time.monotonic()
      if force or (t - self.last_sync) >= 0.1:
        os.fsync(self.f.fileno())
        self.last_sync = t

  def close(self) -> None:
    with self.lock:
      self.f.flush()
      os.fsync(self.f.fileno())
      self.f.close()


def atomic_snapshot(path: Path, content: str) -> None:
  tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
  with tmp.open("w", encoding="utf-8") as f:
    f.write(content)
    f.flush()
    os.fsync(f.fileno())
  os.replace(tmp, path)
  dfd = os.open(path.parent, os.O_DIRECTORY)
  try:
    os.fsync(dfd)
  finally:
    os.close(dfd)


def command(args: list[str], timeout: float = 3.0) -> str:
  try:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False).stdout.strip()
  except Exception as e:
    return f"{type(e).__name__}: {e}"


def recorder_log(writer: DurableWriter, message: str, **extra: Any) -> None:
  writer.write({**now(), "message": message, **extra}, force=True)


def kernel_monitor(errors: DurableWriter) -> None:
  out = DurableWriter("kernel.log")
  proc = None
  try:
    proc = subprocess.Popen(["dmesg", "-wT"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, bufsize=1)
    assert proc.stdout is not None
    for line in proc.stdout:
      out.write({**now(), "line": line.rstrip("\n")})
      if STOP.is_set():
        break
  except Exception:
    recorder_log(errors, "kernel monitor failed", traceback=traceback.format_exc())
  finally:
    if proc is not None and proc.poll() is None:
      proc.terminate()
    out.close()


def usb_devices() -> list[dict[str, str]]:
  devices: list[dict[str, str]] = []
  for dev in sorted(Path("/sys/bus/usb/devices").glob("*")):
    if not (dev / "idVendor").exists():
      continue
    item: dict[str, str] = {"path": dev.name}
    for name in ("idVendor", "idProduct", "bcdDevice", "serial", "product", "manufacturer", "authorized"):
      try:
        item[name] = (dev / name).read_text(errors="replace").strip()
      except Exception:
        pass
    devices.append(item)
  return devices


def relevant_processes() -> list[dict[str, Any]]:
  result: list[dict[str, Any]] = []
  needles = ("manager.py", "pandad", "launch_chffrplus", "build.py", "scons")
  for proc in Path("/proc").iterdir():
    if not proc.name.isdigit():
      continue
    try:
      cmd = (proc / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip()
      if cmd and any(x in cmd for x in needles):
        stat = (proc / "stat").read_text().split()
        result.append({"pid": int(proc.name), "ppid": int(stat[3]), "state": stat[2], "cmd": cmd})
    except Exception:
      pass
  return sorted(result, key=lambda x: x["pid"])


def state_monitor(errors: DurableWriter) -> None:
  out = DurableWriter("state-monitor.log")
  previous = None
  last_heartbeat = 0.0
  try:
    while not STOP.is_set():
      state = {
        "usb": usb_devices(),
        "processes": relevant_processes(),
        "proc_uptime": Path("/proc/uptime").read_text().strip(),
      }
      t = time.monotonic()
      if state != previous or (t - last_heartbeat) >= 2.0:
        out.write({**now(), **state}, force=state != previous)
        previous = state
        last_heartbeat = t
      STOP.wait(0.2)
  except Exception:
    recorder_log(errors, "state monitor failed", traceback=traceback.format_exc())
  finally:
    out.close()


def messaging_monitor(service: str, filename: str, errors: DurableWriter) -> None:
  out = DurableWriter(filename)
  while not STOP.is_set():
    try:
      import openpilot.cereal.messaging as messaging
      sock = messaging.sub_sock(service, timeout=500, conflate=False)
      recorder_log(errors, "messaging monitor connected", service=service)
      while not STOP.is_set():
        evt = messaging.recv_one_or_none(sock)
        if evt is None:
          continue
        if service in ("logMessage", "errorLogMessage"):
          payload = getattr(evt, service)
          out.write({"wall": time.time(), "mono": time.monotonic(), "logMonoTime": evt.logMonoTime,
                     "service": service, "payload": str(payload)})
        else:
          try:
            payload = evt.to_dict()
          except Exception:
            payload = str(evt)
          out.write({"wall": time.time(), "mono": time.monotonic(), "logMonoTime": evt.logMonoTime,
                     "service": service, "payload": payload})
    except Exception:
      recorder_log(errors, "messaging monitor retry", service=service, traceback=traceback.format_exc())
      STOP.wait(1.0)
  out.close()


def tmux_monitor(errors: DurableWriter) -> None:
  target = os.getenv("TMUX_PANE")
  if not target:
    recorder_log(errors, "TMUX_PANE is not set; tmux snapshots disabled")
    return
  last = None
  try:
    while not STOP.is_set():
      content = command(["tmux", "capture-pane", "-p", "-t", target, "-S", "-2000"], timeout=2.0)
      if content != last:
        atomic_snapshot(RUN_DIR / "tmux-current.log", content + "\n")
        last = content
      STOP.wait(0.5)
  except Exception:
    recorder_log(errors, "tmux monitor failed", traceback=traceback.format_exc())


def write_metadata() -> None:
  metadata = {
    **now(),
    "boot_id": BOOT_ID,
    "argv": sys.argv,
    "cwd": os.getcwd(),
    "tmux_pane": os.getenv("TMUX_PANE"),
    "uname": command(["uname", "-a"]),
    "sunnypilot_head": command(["git", "-C", "/data/sunnypilot", "rev-parse", "HEAD"]),
    "sunnypilot_status": command(["git", "-C", "/data/sunnypilot", "status", "--short"]),
    "panda_head": command(["git", "-C", "/data/sunnypilot/panda", "rev-parse", "HEAD"]),
    "panda_status": command(["git", "-C", "/data/sunnypilot/panda", "status", "--short"]),
    "continue_sh": Path("/data/continue.sh").read_text(errors="replace"),
  }
  atomic_snapshot(RUN_DIR / "metadata.json", json.dumps(metadata, ensure_ascii=False, indent=2) + "\n")


def main() -> int:
  BASE.mkdir(parents=True, exist_ok=True)
  RUN_DIR.mkdir(parents=True, exist_ok=True)

  lock_file = (RUN_DIR / "recorder.lock").open("a+")
  try:
    fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
  except BlockingIOError:
    return 0

  current_tmp = BASE / f".current.{os.getpid()}"
  try:
    current_tmp.symlink_to(BOOT_ID)
    os.replace(current_tmp, BASE / "current")
  except Exception:
    pass

  errors = DurableWriter("recorder.log")
  write_metadata()
  recorder_log(errors, "recorder started", pid=os.getpid(), run_dir=str(RUN_DIR))

  signal.signal(signal.SIGTERM, lambda *_: STOP.set())
  signal.signal(signal.SIGINT, lambda *_: STOP.set())

  targets = [
    (kernel_monitor, (errors,), "kernel-monitor"),
    (state_monitor, (errors,), "state-monitor"),
    (tmux_monitor, (errors,), "tmux-monitor"),
    (messaging_monitor, ("logMessage", "application.log", errors), "logMessage-monitor"),
    (messaging_monitor, ("errorLogMessage", "errors.log", errors), "errorLogMessage-monitor"),
    (messaging_monitor, ("operatingSystemLog", "os.log", errors), "osLog-monitor"),
    (messaging_monitor, ("pandaStates", "pandaStates.log", errors), "pandaStates-monitor"),
    (messaging_monitor, ("managerState", "managerState.log", errors), "managerState-monitor"),
  ]
  threads = [threading.Thread(target=fn, args=args, name=name, daemon=True) for fn, args, name in targets]
  for thread in threads:
    thread.start()

  reported_dead: set[str] = set()
  try:
    while not STOP.wait(1.0):
      dead = {t.name for t in threads if not t.is_alive()}
      newly_dead = sorted(dead - reported_dead)
      if newly_dead:
        recorder_log(errors, "monitor thread stopped", threads=newly_dead)
        reported_dead.update(newly_dead)
  finally:
    STOP.set()
    for thread in threads:
      thread.join(timeout=2.0)
    recorder_log(errors, "recorder stopped")
    errors.close()
    lock_file.close()
  return 0


if __name__ == "__main__":
  raise SystemExit(main())
