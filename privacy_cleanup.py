"""Delete only recognized application-owned data; never sweep shared temp trees."""
from dataclasses import dataclass, field
import json
from pathlib import Path
import sys

import secure_config


@dataclass
class CleanupResult:
    removed: int = 0
    failed: list = field(default_factory=list, repr=False)


def runtime_directory():
    """Locate application-owned diagnostic files in source and frozen runs."""
    return Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent / 'var'


def profile_candidates(profile, runtime=None):
    """Find recognized profile files without sweeping unrelated user data."""
    paths = {Path(profile).absolute()} if profile else set()
    directory = Path(runtime) if runtime else runtime_directory()
    roots = {directory}
    if runtime is None and not getattr(sys, 'frozen', False):
        roots.add(Path(__file__).resolve().parent)
    if directory.name == 'dist' and directory.parent.name == 'var':
        roots.add(directory.parent.parent)
    elif (directory / 'var/dist').is_dir():
        roots.add(directory / 'var/dist')
    for root in roots:
        for name in ('MeshBridge.config', 'config.json'):
            file = root / name
            if not file.is_file() or file.is_symlink():
                continue
            try:
                if file.stat().st_size > secure_config.MAX_SIZE:
                    continue
                raw = file.read_bytes()
                recognized = raw.startswith((secure_config.MAGIC, secure_config.PASSWORD_MAGIC))
                if not recognized and name == 'config.json':
                    values = json.loads(raw.decode('utf-8-sig'))
                    recognized = isinstance(values, dict) and bool({'bitchat_forward', 'gui_session'} & values.keys())
                if recognized:
                    paths.add(file.absolute())
            except (OSError, ValueError, UnicodeError):
                continue
    return paths


def erase(profile, *, runtime=None, preserve_profile_lock=False):
    """Block stale writers and remove only recognized application-owned data."""
    result = CleanupResult()
    profiles = profile_candidates(profile, runtime)
    held_profile = Path(profile).resolve() if profile and preserve_profile_lock else None
    files = set()
    for path in profiles:
        secure_config.block_writes(path)
        secure_config.forget(path)
        import tor_runtime
        result.failed.extend(tor_runtime.erase(path))
        history = path.with_name(path.stem + '.history')
        public_seen = path.with_name(path.stem + '.public-seen')
        files.update((path, history, public_seen))
        if held_profile is None or path.resolve() != held_profile:
            files.add(path.with_name(path.name + '.lock'))
        for stem in (path.name, history.name, public_seen.name):
            files.update(path.parent.glob('.' + stem + '-*'))
    directory = Path(runtime) if runtime else runtime_directory()
    files.add(directory / 'diagnostics/last-error.txt')
    files.add(directory / 'bridge.log')
    for file in files:
        try:
            if file.is_file() or file.is_symlink():
                file.unlink()
                result.removed += 1
        except OSError:
            result.failed.append(file)
    return result
