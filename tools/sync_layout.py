#!/usr/bin/env python3
"""Keep tools/layout_editor.html's element coordinates in step with the code.

The layout editor's element data lives in a JSON block embedded in the HTML
(<script type="application/json" id="layout-data">), so the page still
works opened straight from disk with no fetch(). Each element stores its
numeric x/y/w/h (and font size) for the browser to use, plus an `expr`
object naming the app/config.py expression each number derives from, e.g.

    "expr": {"x": "BUS_SECTION_X", "y": "BUS_BOX_Y_OFFSET + BUS_BOX_TOP_GAP"}

Every one of x/y/w/h (and font.size, when the element has a font) must be
accounted for in exactly one of:

    expr     derived from config.py constants (checked/synced here)
    literal  a bare number in the render code itself, e.g. daytime's y=150
    approx   an editor-only estimate, e.g. a text box's width, which really
             depends on the rendered string

Usage:
    python3 tools/sync_layout.py          # rewrite stored numbers from config.py
    python3 tools/sync_layout.py --check  # exit 1 listing any drift, change nothing

--check also fails on an unclassified number, an expression that no longer
evaluates (a renamed constant), and an element whose `source.func` is no
longer defined in its `source.file`. It does not check `source.lines`, and
it cannot see a change to a literal in the render code — those still need
a human (see screen_layout.md §5).
"""
import argparse
import json
import math
import os
import re
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
APP_DIR = os.path.join(REPO_ROOT, 'app')
HTML_PATH = os.path.join(REPO_ROOT, 'tools', 'layout_editor.html')

BOX_KEYS = ('x', 'y', 'w', 'h')
CLASSIFIERS = ('expr', 'literal', 'approx')

_BLOCK_RE = re.compile(
    r'(<script type="application/json" id="layout-data">\n)(.*?)(\n</script>)',
    re.DOTALL,
)


def read_layout(path=HTML_PATH):
    """-> (html_text, data). Raises ValueError if the JSON block is missing."""
    with open(path, encoding='utf-8') as f:
        html = f.read()
    match = _BLOCK_RE.search(html)
    if not match:
        raise ValueError(f'{path}: no <script type="application/json" id="layout-data"> block')
    return html, json.loads(match.group(2))


def write_layout(html, data, path=HTML_PATH):
    """Replace the JSON block in `html` with `data` (canonical formatting)
    and write it to `path`."""
    block = format_layout(data)
    new_html = _BLOCK_RE.sub(lambda m: m.group(1) + block + m.group(3), html, count=1)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(new_html)


def _dump(value):
    # "</" can't appear raw inside a <script> element; "<\/" is the same
    # string to JSON.parse().
    return json.dumps(value, ensure_ascii=False).replace('</', '<\\/')


def format_layout(data):
    """Stable, diff-friendly JSON: one line per screen field and per
    element field, compact values."""
    out = ['{']
    top = [k for k in data if k != 'screens']
    for k in top:
        out.append(f'  {_dump(k)}: {_dump(data[k])},')
    out.append('  "screens": [')
    for si, screen in enumerate(data['screens']):
        out.append('    {')
        fields = [k for k in screen if k != 'elements']
        for k in fields:
            out.append(f'      {_dump(k)}: {_dump(screen[k])},')
        out.append('      "elements": [')
        for ei, el in enumerate(screen.get('elements', [])):
            items = [f'          {_dump(k)}: {_dump(v)}' for k, v in el.items()]
            comma = ',' if ei < len(screen['elements']) - 1 else ''
            out.append('        {\n' + ',\n'.join(items) + '\n        }' + comma)
        out.append('      ]')
        out.append('    }' + (',' if si < len(data['screens']) - 1 else ''))
    out.append('  ]')
    out.append('}')
    return '\n'.join(out)


def config_namespace(config_module=None):
    """The names an `expr` may use: config.py's uppercase numeric constants."""
    if config_module is None:
        if APP_DIR not in sys.path:
            sys.path.insert(0, APP_DIR)
        import config as config_module
    return {
        name: value for name, value in vars(config_module).items()
        if name.isupper() and isinstance(value, (int, float)) and not isinstance(value, bool)
    }


def evaluate(expression, namespace):
    """Evaluate one expr against config's constants -> int (half rounds up,
    matching where PIL lands a fractional coordinate closely enough for a
    layout box)."""
    value = eval(expression, {'__builtins__': {}}, dict(namespace))  # noqa: S307 - our own committed file
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise TypeError(f'{expression!r} is not a number')
    return int(math.floor(value + 0.5))


def _get(el, key):
    return el['font']['size'] if key == 'size' else el[key]


def _set(el, key, value):
    if key == 'size':
        el['font']['size'] = value
    else:
        el[key] = value


def _numeric_keys(el):
    return BOX_KEYS + (('size',) if el.get('font') else ())


def _structure_problems(where, el):
    problems = []
    seen = {}
    for classifier in CLASSIFIERS:
        keys = el.get(classifier, {} if classifier == 'expr' else [])
        for key in keys:
            if key not in _numeric_keys(el):
                problems.append(f'{where}: {classifier} names unknown key {key!r}')
            elif key in seen:
                problems.append(f'{where}: {key} is in both {seen[key]} and {classifier}')
            else:
                seen[key] = classifier
    for key in _numeric_keys(el):
        if key not in seen:
            problems.append(f'{where}: {key} is not classified as expr, literal or approx')
    source = el.get('source') or {}
    path = os.path.join(REPO_ROOT, source.get('file', ''))
    func = source.get('func', '').rstrip('()')
    if not os.path.isfile(path):
        problems.append(f'{where}: source file {source.get("file")!r} does not exist')
    elif func:
        with open(path, encoding='utf-8') as f:
            if not re.search(rf'^\s*def {re.escape(func)}\(', f.read(), re.MULTILINE):
                problems.append(f'{where}: {func}() is not defined in {source["file"]}')
    return problems


def _walk(data):
    for screen in data['screens']:
        for el in screen.get('elements', []):
            yield f"{screen['id']}/{el['id']}", el


def check_layout(data, namespace=None):
    """-> list of human-readable problems; empty means no drift."""
    namespace = config_namespace() if namespace is None else namespace
    problems = []
    for where, el in _walk(data):
        problems += _structure_problems(where, el)
        for key, expression in el.get('expr', {}).items():
            if key not in _numeric_keys(el):
                continue
            try:
                expected = evaluate(expression, namespace)
            except Exception as e:  # NameError for a renamed constant, SyntaxError, ...
                problems.append(f'{where}: {key} expr {expression!r} fails: {e}')
                continue
            if _get(el, key) != expected:
                problems.append(f'{where}: {key} is {_get(el, key)} but {expression} = {expected}')
    return problems


def sync_layout(data, namespace=None):
    """Rewrite every expr-derived number in `data` in place.
    -> (changes, problems): what changed, and what couldn't be fixed."""
    namespace = config_namespace() if namespace is None else namespace
    changes = []
    for where, el in _walk(data):
        for key, expression in el.get('expr', {}).items():
            if key not in _numeric_keys(el):
                continue
            try:
                expected = evaluate(expression, namespace)
            except Exception:
                continue  # reported by check_layout below
            if _get(el, key) != expected:
                changes.append(f'{where}: {key} {_get(el, key)} -> {expected}')
                _set(el, key, expected)
    return changes, check_layout(data, namespace)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--check', action='store_true', help='report drift and exit 1, without writing')
    args = parser.parse_args(argv)

    html, data = read_layout()
    if args.check:
        problems = check_layout(data)
        for p in problems:
            print(p)
        if problems:
            print(f'{len(problems)} problem(s). Run: python3 tools/sync_layout.py')
            return 1
        print('layout_editor.html matches app/config.py')
        return 0

    changes, problems = sync_layout(data)
    write_layout(html, data)
    for c in changes:
        print(c)
    print(f'{len(changes)} number(s) updated in {os.path.relpath(HTML_PATH, REPO_ROOT)}')
    for p in problems:
        print(f'needs a manual fix: {p}')
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
