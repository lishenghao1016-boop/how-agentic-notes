"""Explicit, narrow conversion of decimal neighbor indices; never edits source responses."""
from copy import deepcopy
import re

from jsonschema import Draft202012Validator


def canonicalize(value, schema, prompt):
    validator = Draft202012Validator(schema)
    errors = list(validator.iter_errors(value))
    allowed = {int(n) for n in re.findall(r'memory index:(\d+)\t', prompt)}
    count = re.search(r'The number of neighbors is (\d+)\.', prompt)
    if count is None or len(allowed) != int(count[1]):
        raise ValueError('Cannot verify the neighbor set')
    for error in errors:
        path = list(error.path)
        if error.validator != 'type' or len(path) != 2 or path[0] != 'suggested_connections':
            raise ValueError('A schema error is outside the permitted connection conversion')
    converted = deepcopy(value)
    changes = []
    for i, index in enumerate(converted['suggested_connections']):
        if type(index) is str and re.fullmatch(r'0|[1-9][0-9]*', index):
            changes.append({'path': f'suggested_connections/{i}', 'before': index, 'after': int(index)})
            index = converted['suggested_connections'][i] = int(index)
        if type(index) is not int or index not in allowed:
            raise ValueError('Connection must identify a supplied neighbor')
    if len(set(converted['suggested_connections'])) != len(converted['suggested_connections']):
        raise ValueError('Duplicate neighbor connection')
    validator.validate(converted)
    return converted, changes
