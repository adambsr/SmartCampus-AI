"""SQL predicate shared by public reads and new candidate procedures.

Aliases are server constants; never pass a request value to this helper.
"""
def visible(alias: str, *, active=False):
    prefix = f'{alias}.' if alias else ''
    state = f'catalogue_visible({prefix}publication_status, {prefix}valid_from, {prefix}valid_until)'
    return f'{prefix}is_active AND {state}' if active else state
