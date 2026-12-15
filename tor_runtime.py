"""Private, bounded cleanup of application-owned Tor working directories."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

import psutil
import secure_config

PREFIX = '.meshbridge-tor-'
MARKER = '.meshbridge-owner.json'


def profile_id(profile):
    """Bind cleanup ownership to a profile without recording its pathname."""
    return hashlib.sha256(str(Path(profile).resolve()).casefold().encode()).hexdigest()


def create(profile):
    """Create a private work directory only for an explicitly saved session."""
    parent = Path(profile).resolve().parent
    parent.mkdir(parents=True, exist_ok=True)
    path = Path(tempfile.mkdtemp(prefix=PREFIX, dir=parent)).resolve()
    if path.parent != parent:
        raise ValueError('Invalid Tor working directory')
    try:
        secure_config._private_acl(path, directory=True)
        (path / MARKER).write_text(json.dumps(dict(profile=profile_id(profile), pid=os.getpid())), encoding='ascii')
    except Exception:
        if not path.is_symlink() and not path.is_junction() and path.resolve().parent == parent:
            shutil.rmtree(path)
        raise
    return path


def owned(profile):
    """Find stopped or current-process work directories for this profile only."""
    if not profile:
        return []
    parent = Path(profile).resolve().parent
    result = []
    for path in parent.glob(PREFIX + '*'):
        if path.is_symlink() or path.is_junction() or not path.is_dir() or path.resolve().parent != parent:
            continue
        marker = path / MARKER
        try:
            if marker.is_symlink() or marker.is_junction() or not marker.is_file() or marker.stat().st_size > 1024:
                continue
            value = json.loads(marker.read_text(encoding='ascii'))
            if not isinstance(value, dict):
                continue
            pid = value.get('pid')
            if value.get('profile') != profile_id(profile) or type(pid) is not int or pid < 1:
                continue
            if pid != os.getpid() and psutil.pid_exists(pid):
                continue
            result.append(path)
        except (OSError, ValueError):
            continue
    return result


def erase(profile):
    """Remove verified owned trees, never following a substituted root link."""
    failed = []
    parent = Path(profile).resolve().parent if profile else None
    if parent:
        failed.extend(path for path in parent.glob(PREFIX + '*') if path.is_symlink() or path.is_junction())
    for path in owned(profile):
        try:
            # Resolve the final target immediately before a recursive delete.
            if path.is_symlink() or path.is_junction() or path.resolve().parent != parent:
                raise OSError('Tor working directory ownership changed')
            # Keep the ownership marker until all substantive data is gone,
            # so a locked file does not make a later cleanup impossible.
            for child in path.iterdir():
                if child.name == MARKER:
                    continue
                if child.is_symlink():
                    child.unlink()
                elif child.is_junction():
                    child.rmdir()
                elif child.is_dir():
                    if not child.resolve().is_relative_to(path.resolve()):
                        raise OSError('Tor child directory escaped its owner')
                    shutil.rmtree(child)
                else:
                    child.unlink()
            marker = path / MARKER
            ownership = marker.read_bytes()
            marker.unlink()
            try:
                path.rmdir()
            except OSError:
                # Windows may retain a terminated child's cwd briefly. Keep
                # cleanup retryable even when only the directory is locked.
                if path.is_dir() and not path.is_symlink() and not path.is_junction() and path.resolve().parent == parent:
                    marker.write_bytes(ownership)
                raise
        except OSError:
            failed.append(path)
    return failed
