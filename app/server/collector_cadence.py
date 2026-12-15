"""Estimate a nominal cadence from native ticks within one recording segment."""


def interval_ms(samples):
    # Historical files have no interval tag. A short burst is insufficient to
    # reclassify a legacy segment. Never infer timing from Wi-Fi receipt times.
    fast = legacy = 0
    previous = None
    for sample in samples:
        if (previous and type(previous.get('cycle')) is int
                and sample.get('cycle') == previous['cycle'] + 1
                and previous.get('boot_identity') == sample.get('boot_identity')):
            step = sample['ms_raw'] - previous['ms_raw']
            if 2200 <= step <= 3000:
                fast += 1
            elif 4400 <= step <= 6000:
                legacy += 1
        previous = sample
    return 2500 if fast >= 3 and fast > legacy else 5000


def within_interval(delta, nominal):
    return nominal * 7 // 10 <= delta <= nominal * 3 // 2
