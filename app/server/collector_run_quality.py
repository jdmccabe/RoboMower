"""Read-only quality summary of one bounded saved recording segment.

Source intervals are not wall-clock mowing time. No terrain calibration,
cutting credit, fault clearing, network access or acceptance decision.
"""


from .collector_cadence import interval_ms, within_interval


def summarize(rows, *, truncated=False):
    samples = [row for row, _, _ in rows]
    nominal = interval_ms(samples)
    def value(row, group, field='value'):
        return row['readings'].get(group, {}).get(field)
    def positioned(row):
        return all(value(row, flag) == 1 for flag in ('ready', 'reliable', 'trusted')) and all(
            value(row, 'position', field) is not None for field in ('x_mm', 'y_mm'))
    def orientation(row):
        return value(row, 'sensor_ok') == 1 and all(value(row, 'orientation', field) is not None
            for field in ('roll_tenths', 'pitch_tenths'))
    adjacent_ms = quality_ms = longest = current = 0
    transitions = []
    prior = None
    channels = {name: 0 for name in ('position', 'orientation', 'speed', 'blade_rpm', 'state', 'activity', 'error')}
    for row, receipt, digest in rows:
        checks = dict(position=positioned(row), orientation=orientation(row),
            speed=value(row, 'motion', 'speed_mm_s') is not None,
            blade_rpm=value(row, 'blade', 'measured_rpm') is not None,
            state=value(row, 'state') is not None, activity=value(row, 'activity') is not None,
            error=value(row, 'error') is not None)
        for name, present in checks.items():
            channels[name] += int(present)
        gap = True
        if prior is not None:
            delta = row['ms_raw'] - prior['ms_raw']
            gap = row['cycle'] != prior['cycle'] + 1 or not within_interval(delta, nominal)
            if not gap:
                adjacent_ms += delta
            usable = not gap and row['complete'] and prior['complete'] and positioned(row) and positioned(prior) and orientation(row) and orientation(prior)
            current = current + delta if usable else 0
            if usable:
                quality_ms += delta
            longest = max(longest, current)
        fault = value(row, 'error')
        previous = value(prior, 'error') if prior is not None else None
        if fault is not None and (prior is None or fault != previous or gap):
            transitions.append(dict(cycle=str(row['cycle']), native_tick_ms=str(row['ms_raw']),
                error=fault, previous_error=previous if not gap else None,
                continuity_known=not gap, first_received_at=receipt, file_sha256=digest))
        prior = row
    ticks = [row['ms_raw'] for row in samples]
    ordered = bool(ticks) and all(a < b for a,b in zip(ticks,ticks[1:]))
    return dict(samples=len(samples), inferred_interval_ms=nominal, source_span_ms=ticks[-1]-ticks[0] if ordered else None,
        consecutive_sample_ms=adjacent_ms, quality_sample_ms=quality_ms, longest_quality_run_ms=longest,
        qualified_samples=channels, error_observations=transitions[-32:],
        error_observations_truncated=len(transitions)>32, window_truncated=truncated,
        absolute_time_qualified=False, terrain_qualified=False, cutting_credit=False,
        field_acceptance='not_determined')
