"""Generate an allowlist of literal logging call sites, never dynamic messages."""
import ast
import pprint
from pathlib import Path


def generate(root):
    """Collect literal log templates and code locations into the privacy allowlist."""
    entries = []
    for path in sorted(root.rglob('*.py')):
        if any(part in {'.git', '.venv', 'work', 'var', 'build', 'dist', 'tests'} for part in path.relative_to(root).parts):
            continue
        tree = ast.parse(path.read_text('utf8'), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if node.func.attr not in {'debug', 'info', 'warning', 'error', 'critical', 'exception'} or not node.args:
                continue
            if isinstance(node.func.value, ast.Name) and node.func.value.id in {'log', 'logger'}:
                message = node.args[0]
                if isinstance(message, ast.Constant) and isinstance(message.value, str):
                    entries.append((path.name, node.lineno, message.value))
    data = '"""Generated literal logging call sites; run tools/generate_diagnostic_catalog.py."""\nTEMPLATES = frozenset(\n' + pprint.pformat(sorted(entries), width=100) + '\n)\n'
    (root / 'diagnostic_catalog.py').write_bytes(data.encode('utf8'))


if __name__ == '__main__':
    generate(Path(__file__).resolve().parents[1])
