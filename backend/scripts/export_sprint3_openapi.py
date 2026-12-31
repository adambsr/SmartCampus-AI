"""Refresh implemented Sprint 3 contracts, preserving the historical SA-5 document."""
import json
import re
from pathlib import Path

from app.main import create_app


def main():
    root = Path(__file__).resolve().parents[2]
    directory = root / 'docs' / 'Sprint 1'
    spec = create_app().openapi()
    selected = {}
    for path, operations in spec['paths'].items():
        if (path.endswith('/me/orientation') or path.startswith(('/api/v1/admin/catalogue', '/api/v1/admin/payment', '/api/v1/staff/candidates'))
                or path == '/api/v1/admin/documents' or path.endswith('/tariffs')):
            selected[path.removeprefix('/api/v1')] = operations
    schemas = {}
    def visit(value):
        if isinstance(value, dict):
            ref = value.get('$ref', '')
            if ref.startswith('#/components/schemas/'):
                name = ref.rsplit('/', 1)[1]
                if name not in schemas:
                    schemas[name] = spec['components']['schemas'][name]
                    visit(schemas[name])
            for item in value.values():
                visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)
    visit(selected)
    fragment = {'openapi': '3.1.0', 'info': {'title': 'SmartCampus Sprint 3 implemented contracts', 'version': '1.0.0'},
                'paths': selected, 'components': {'schemas': schemas, 'securitySchemes': spec['components'].get('securitySchemes', {})}}
    # JSON is a YAML subset; avoids adding a runtime YAML dependency.
    (directory / 'SA-5_Sprint3.json').write_text(json.dumps(fragment, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    path = directory / 'SA-5_OpenAPI.yaml'
    text = path.read_text(encoding='utf-8')
    additions = []
    for route in selected:
        pointer = route.replace('~', '~0').replace('/', '~1')
        block = f"  {route}:\n    $ref: './SA-5_Sprint3.json#/paths/{pointer}'\n"
        pattern = rf'^  {re.escape(route)}:\n.*?(?=^  /|^components:)'
        if re.search(pattern, text, re.M | re.S):
            text = re.sub(pattern, lambda _: block, text, count=1, flags=re.M | re.S)
        else:
            additions.append(block)
    text = text.replace('\ncomponents:', '\n' + ''.join(additions) + 'components:', 1)
    path.write_text(text, encoding='utf-8')


if __name__ == '__main__':
    main()
