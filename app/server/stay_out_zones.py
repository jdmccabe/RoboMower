"""Typed, synchronized stay-out-zone state from the official cloud API."""
from uuid import UUID


def zone_id(value):
    try:
        if not isinstance(value, str) or len(value) != 36:
            raise ValueError()
        canonical = str(UUID(value))
        if canonical != value.lower():
            raise ValueError()
        return canonical
    except (ValueError, AttributeError):
        raise ValueError('Select a valid existing stay-out zone.') from None


def checked_zone(data, identifier):
    identifier = zone_id(identifier)
    if not isinstance(data, dict):
        raise ValueError('Reload the stay-out zones before changing them.')
    if data.get('available') is False:
        raise ValueError('The cloud did not return zone controls for this mower.')
    if data.get('dirty') is not False:
        raise ValueError('Synchronize the stay-out zones in Automower Connect before changing them.')
    rows = data.get('zones')
    if not isinstance(rows, list) or len(rows) > 10000:
        raise ValueError('Reload the stay-out zones before changing them.')
    matches = [row for row in rows if isinstance(row, dict) and
               isinstance(row.get('id'), str) and row['id'].lower() == identifier]
    if len(matches) != 1:
        raise ValueError('The selected stay-out zone is missing or ambiguous. Reload the map.')
    row = matches[0]
    if type(row.get('enabled')) is not bool or not isinstance(row.get('name'), str) or len(row['name']) > 512:
        raise ValueError('The zone name or enable state is unavailable. No change was sent.')
    return row
