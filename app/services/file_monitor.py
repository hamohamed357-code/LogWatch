"""Continuous file monitoring service using Watchdog + resilient polling fallback."""

import hashlib
import logging
import os
import stat as stat_mod
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy.exc import SQLAlchemyError
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from app.core.config import get_settings
from app.database.database import db_session
from app.database.models import AppSetting, MonitoredFile
from app.services.log_processor import process_log_lines

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {".log", ".txt"}
HEADER_HASH_BYTES = 512
DEFAULT_BATCH_LIMIT = 500


def is_supported_log_file(path: Path) -> bool:
    """Return True if path has a supported log file extension (.log or .txt)."""
    return path.suffix.lower() in SUPPORTED_EXTENSIONS


def compute_header_hash(file_path: Path) -> Optional[str]:
    """Compute SHA-256 hash of the initial bytes of a file to detect rotation/replacement."""
    try:
        with file_path.open("rb") as fh:
            chunk = fh.read(HEADER_HASH_BYTES)
        if not chunk:
            return None
        return hashlib.sha256(chunk).hexdigest()
    except OSError:
        return None


def _read_new_lines(
    file_path: Path,
    start_offset: int,
    max_lines: int,
) -> tuple[list[tuple[int, str]], int]:
    """Read up to max_lines from file_path starting at byte offset start_offset."""
    lines_with_offsets: list[tuple[int, str]] = []
    with file_path.open("rb") as fh:
        fh.seek(start_offset)
        for _ in range(max_lines):
            current_offset = fh.tell()
            raw_bytes = fh.readline()
            if not raw_bytes:
                break
            decoded = raw_bytes.decode("utf-8", errors="replace")
            lines_with_offsets.append((current_offset, decoded))
        new_offset = fh.tell()
    return lines_with_offsets, new_offset


class _LogWatchdogHandler(FileSystemEventHandler):
    """Watchdog event handler that triggers incremental processing on file changes."""

    def __init__(self, monitor_service: "FileMonitorService") -> None:
        super().__init__()
        self.monitor_service = monitor_service

    def _handle_path(self, raw_path: str) -> None:
        if not raw_path:
            return
        path = Path(raw_path).resolve()
        if is_supported_log_file(path):
            self.monitor_service.trigger_path(path)

    def on_modified(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._handle_path(event.src_path)

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._handle_path(event.src_path)

    def on_moved(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            dest_path = getattr(event, "dest_path", None)
            if dest_path:
                self._handle_path(dest_path)
            self._handle_path(event.src_path)

    def on_deleted(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._handle_path(event.src_path)


class FileMonitorService:
    """Manages Watchdog directory observers and incremental log file tailing."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._pending_paths: set[str] = set()
        self._watched_dirs: set[str] = set()
        self._observer: Optional[Observer] = None
        self._worker_thread: Optional[threading.Thread] = None
        self._started = False

    def start(self) -> None:
        """Start Watchdog observer and background processing loop."""
        with self._lock:
            if self._started:
                return
            self._stop_event.clear()
            self._wake_event.clear()
            self._observer = Observer()
            self._observer.start()
            self._refresh_watched_directories()
            self._worker_thread = threading.Thread(
                target=self._run_loop,
                name="LogWatch-FileMonitor",
                daemon=True,
            )
            self._worker_thread.start()
            self._started = True
            # Trigger an initial scan immediately
            self._wake_event.set()
            logger.info("FileMonitorService started.")

    def stop(self) -> None:
        """Stop Watchdog observer and background processing thread cleanly."""
        with self._lock:
            if not self._started:
                return
            self._stop_event.set()
            self._wake_event.set()
            observer = self._observer
            worker = self._worker_thread
            self._observer = None
            self._worker_thread = None
            self._watched_dirs.clear()
            self._started = False

        if observer is not None:
            try:
                observer.stop()
                observer.join(timeout=5)
            except Exception as exc:
                logger.warning("Error stopping Watchdog observer: %s", exc)

        if worker is not None:
            worker.join(timeout=5)
        logger.info("FileMonitorService stopped.")

    def trigger_path(self, path: Path) -> None:
        """Queue a modified/created file path for immediate incremental processing."""
        with self._lock:
            self._pending_paths.add(str(path.resolve()))
        self._wake_event.set()

    def trigger_all(self) -> None:
        """Refresh watched directories and wake worker to scan all active files."""
        self._refresh_watched_directories()
        self._wake_event.set()

    def register_default_directory(self) -> int:
        """Register any existing .log/.txt files in the default monitored_logs directory."""
        settings = get_settings()
        logs_dir = settings.get_monitored_logs_path()
        if not logs_dir.exists() or not logs_dir.is_dir():
            return 0
        return self.register_path(str(logs_dir), read_from_beginning=True)

    def register_path(
        self,
        raw_path: str,
        is_active: bool = True,
        read_from_beginning: bool = True,
    ) -> int:
        """Register a single .log/.txt file or all supported files in a directory."""
        target = Path(raw_path).expanduser()
        if not target.is_absolute():
            target = (Path.cwd() / target).resolve()
        else:
            target = target.resolve()

        files_to_add: list[Path] = []
        if target.is_dir():
            for child in sorted(target.iterdir()):
                if child.is_file() and is_supported_log_file(child):
                    files_to_add.append(child.resolve())
        else:
            if not is_supported_log_file(target):
                raise ValueError(
                    f"Unsupported file extension for '{target.name}'. Only .log and .txt files are supported."
                )
            files_to_add.append(target)

        added_count = 0
        with db_session() as db:
            for file_path in files_to_add:
                normalized_path = str(file_path)
                existing = (
                    db.query(MonitoredFile)
                    .filter(MonitoredFile.file_path == normalized_path)
                    .first()
                )
                if existing is not None:
                    continue

                initial_pos = 0
                header_hash = None
                status = "MISSING"
                mtime = None

                try:
                    file_stat = file_path.stat()
                    if stat_mod.S_ISREG(file_stat.st_mode):
                        status = "OK"
                        mtime = datetime.fromtimestamp(file_stat.st_mtime, tz=timezone.utc).replace(tzinfo=None)
                        header_hash = compute_header_hash(file_path)
                        if not read_from_beginning:
                            initial_pos = file_stat.st_size
                except PermissionError:
                    status = "PERMISSION_DENIED"
                except FileNotFoundError:
                    status = "MISSING"
                except OSError:
                    status = "ERROR"

                record = MonitoredFile(
                    file_path=normalized_path,
                    file_name=file_path.name,
                    is_active=is_active,
                    last_read_position=initial_pos,
                    file_header_hash=header_hash,
                    last_status=status,
                    last_modified_at=mtime,
                )
                db.add(record)
                added_count += 1

        self.trigger_all()
        return added_count

    def _refresh_watched_directories(self) -> None:
        """Ensure Watchdog watches every parent directory of active monitored files."""
        if self._observer is None:
            return

        try:
            with db_session() as db:
                active_files = (
                    db.query(MonitoredFile)
                    .filter(MonitoredFile.is_active.is_(True))
                    .all()
                )
                dirs = {str(Path(f.file_path).parent) for f in active_files}
        except SQLAlchemyError as exc:
            logger.warning("Could not query monitored directories: %s", exc)
            return

        handler = _LogWatchdogHandler(self)
        with self._lock:
            for directory in dirs:
                if directory in self._watched_dirs:
                    continue
                try:
                    if os.path.isdir(directory):
                        self._observer.schedule(handler, directory, recursive=False)
                        self._watched_dirs.add(directory)
                        logger.debug("Watchdog scheduled directory: %s", directory)
                except OSError as exc:
                    logger.warning("Failed to watch directory '%s': %s", directory, exc)

    def _get_runtime_config(self) -> tuple[float, int]:
        """Read polling interval and batch limit from MySQL settings with safe defaults."""
        default_interval = get_settings().monitor_interval_seconds
        batch_limit = DEFAULT_BATCH_LIMIT
        try:
            with db_session() as db:
                interval_row = (
                    db.query(AppSetting)
                    .filter(AppSetting.setting_key == "monitor_interval_seconds")
                    .first()
                )
                if interval_row:
                    default_interval = max(0.5, float(interval_row.setting_value))

                batch_row = (
                    db.query(AppSetting)
                    .filter(AppSetting.setting_key == "max_lines_per_batch")
                    .first()
                )
                if batch_row:
                    batch_limit = max(10, int(float(batch_row.setting_value)))
        except Exception:
            pass
        return default_interval, batch_limit

    def _run_loop(self) -> None:
        """Background worker loop processing triggered paths and periodic fallback scans."""
        while not self._stop_event.is_set():
            interval, batch_limit = self._get_runtime_config()
            with self._lock:
                triggered = list(self._pending_paths)
                self._pending_paths.clear()

            try:
                if triggered:
                    self.process_specific_paths(triggered, max_lines=batch_limit)
                else:
                    self.scan_all_active_files(max_lines=batch_limit)
            except SQLAlchemyError as exc:
                logger.error("Transient MySQL error in monitor loop (will retry): %s", exc)
            except Exception as exc:
                logger.exception("Unexpected error in FileMonitorService loop: %s", exc)

            self._wake_event.wait(timeout=interval)
            self._wake_event.clear()

    def process_specific_paths(self, paths: list[str], max_lines: int = DEFAULT_BATCH_LIMIT) -> int:
        """Process only the given file paths if they are registered and active."""
        total_inserted = 0
        normalized_set = {str(Path(p).resolve()) for p in paths}
        with db_session() as db:
            files = (
                db.query(MonitoredFile)
                .filter(
                    MonitoredFile.is_active.is_(True),
                    MonitoredFile.file_path.in_(normalized_set),
                )
                .all()
            )
            for mf in files:
                try:
                    total_inserted += self.process_single_file(db, mf, max_lines=max_lines)
                except Exception as exc:
                    logger.warning("Skipping %s after error: %s", mf.file_path, exc)
        return total_inserted

    def scan_all_active_files(self, max_lines: int = DEFAULT_BATCH_LIMIT) -> int:
        """Scan all active monitored files once and process any newly appended lines."""
        total_inserted = 0
        with db_session() as db:
            files = (
                db.query(MonitoredFile)
                .filter(MonitoredFile.is_active.is_(True))
                .all()
            )
            for mf in files:
                try:
                    total_inserted += self.process_single_file(db, mf, max_lines=max_lines)
                except Exception as exc:
                    logger.warning("Skipping %s after error: %s", mf.file_path, exc)
        return total_inserted

    def process_single_file(
        self,
        db,
        monitored_file: MonitoredFile,
        max_lines: int = DEFAULT_BATCH_LIMIT,
    ) -> int:
        """Read and process new lines from one MonitoredFile, handling rotation & errors."""
        path = Path(monitored_file.file_path)

        try:
            file_stat = path.stat()
        except FileNotFoundError:
            if monitored_file.last_status != "MISSING":
                monitored_file.last_status = "MISSING"
                db.flush()
            return 0
        except PermissionError:
            if monitored_file.last_status != "PERMISSION_DENIED":
                monitored_file.last_status = "PERMISSION_DENIED"
                db.flush()
                logger.warning("Permission denied accessing %s", path)
            return 0
        except OSError as exc:
            if monitored_file.last_status != "ERROR":
                monitored_file.last_status = "ERROR"
                db.flush()
                logger.warning("OS error inspecting %s: %s", path, exc)
            return 0

        if not stat_mod.S_ISREG(file_stat.st_mode):
            if monitored_file.last_status != "MISSING":
                monitored_file.last_status = "MISSING"
                db.flush()
            return 0

        file_size = file_stat.st_size
        file_mtime = datetime.fromtimestamp(file_stat.st_mtime, tz=timezone.utc).replace(tzinfo=None)

        if file_size == 0:
            # Empty or newly truncated file
            monitored_file.last_read_position = 0
            monitored_file.file_header_hash = None
            monitored_file.last_status = "OK"
            monitored_file.last_modified_at = file_mtime
            db.flush()
            return 0

        current_header_hash = compute_header_hash(path)
        read_offset = monitored_file.last_read_position

        # Detect truncation or file rotation/replacement
        if file_size < read_offset:
            logger.info(
                "Detected truncation/rotation for %s (size %d < offset %d); resetting offset to 0.",
                path,
                file_size,
                read_offset,
            )
            read_offset = 0
        elif (
            read_offset > 0
            and monitored_file.file_header_hash is not None
            and current_header_hash is not None
            and current_header_hash != monitored_file.file_header_hash
        ):
            logger.info(
                "Detected file replacement/rotation via header hash change for %s; resetting offset to 0.",
                path,
            )
            read_offset = 0

        if read_offset == file_size:
            if monitored_file.last_status != "OK":
                monitored_file.last_status = "OK"
                db.flush()
            return 0

        total_inserted = 0
        # Drain in bounded batches until EOF so large files are processed completely without OOM
        while read_offset < file_size:
            try:
                batch, new_offset = _read_new_lines(path, read_offset, max_lines=max_lines)
            except PermissionError:
                monitored_file.last_status = "PERMISSION_DENIED"
                db.flush()
                logger.warning("Permission denied reading %s", path)
                return total_inserted
            except OSError as exc:
                monitored_file.last_status = "ERROR"
                db.flush()
                logger.warning("Read error on %s: %s", path, exc)
                return total_inserted

            if not batch or new_offset == read_offset:
                break

            result = process_log_lines(
                db=db,
                monitored_file=monitored_file,
                lines_with_offsets=batch,
                new_position=new_offset,
                header_hash=current_header_hash,
                file_mtime=file_mtime,
            )
            total_inserted += result["inserted"]
            read_offset = new_offset

            if len(batch) < max_lines:
                break

        return total_inserted


# Global singleton service managed by FastAPI lifespan
file_monitor_service = FileMonitorService()
