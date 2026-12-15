"""Package Git-indexed source and the current frozen binaries; exclude runtime data."""
from pathlib import Path
import ast
import hashlib
import re
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import bridge


def main():
    """Run the package release entry point and return its exit status."""
    from check_language import check_sources, check_history
    language_failures = check_sources(ROOT) + check_history(ROOT)
    if language_failures:
        raise RuntimeError('English release gate failed: ' + '; '.join(language_failures))
    import build_info
    from source_manifest import source_bytes, source_digest, source_paths
    if source_digest(ROOT) != build_info.SOURCE_DIGEST:
        raise RuntimeError('Source changed after the executable build. Rebuild before packaging.')
    destination = ROOT / 'var/dist'
    destination.mkdir(parents=True, exist_ok=True)
    archive = destination / f'{bridge.APP_NAME}-{bridge.VERSION}-source.zip'
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as output:
        for name in source_paths(ROOT):
            path = ROOT / name
            if not path.is_file():
                continue
            if path.is_symlink() or not path.resolve().is_relative_to(ROOT):
                raise ValueError('Linked source file')
            data = source_bytes(path)
            if path.suffix == '.py':
                ast.parse(data, filename=name)
            if re.search(rb'gh[pousr]_[A-Za-z0-9]{20,}', data):
                raise ValueError('Credential in release source: ' + name)
            output.writestr(name, data)
    names = [bridge.APP_NAME + '.exe', archive.name]
    checksums = []
    for name in names:
        with (destination / name).open('rb') as stream:
            checksums.append(hashlib.file_digest(stream, 'sha256').hexdigest() + '  ' + name)
    (destination / 'SHA256SUMS.txt').write_text('\n'.join(checksums) + '\n', encoding='ascii')
    print('Packaged:', ', '.join(names))


if __name__ == '__main__':
    main()
