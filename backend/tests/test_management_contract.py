import json
from pathlib import Path
from app.main import create_app


def test_maintained_management_fragment_matches_runtime_and_resolves_schema_refs():
    fragment = json.loads((Path(__file__).resolve().parents[2] / 'docs/Sprint 1/SA-5_Sprint3.json').read_text(encoding='utf-8'))
    runtime = create_app().openapi()
    for path, operations in fragment['paths'].items():
        assert operations == runtime['paths']['/api/v1' + path]
    def check(value):
        if isinstance(value, dict):
            ref = value.get('$ref', '')
            if ref.startswith('#/components/schemas/'):
                assert ref.rsplit('/', 1)[1] in fragment['components']['schemas']
            for item in value.values(): check(item)
        elif isinstance(value, list):
            for item in value: check(item)
    check(fragment)
