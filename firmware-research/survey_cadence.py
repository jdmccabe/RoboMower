"""Offline terrain survey timing candidate. No installer or device I/O."""
from dataclasses import dataclass
import struct


@dataclass(frozen=True)
class SurveyCadence:
    interval_ms: int = 2500
    cycles_per_file: int = 12
    file_slots: int = 64

    def __post_init__(self):
        if (self.interval_ms, self.cycles_per_file, self.file_slots) != (2500, 12, 64):
            raise ValueError('Only the fixed survey cadence is defined')

    @property
    def timing(self):
        return self.interval_ms, 0, self.file_slots

    def candidate(self, original):
        """Construct a candidate from the existing logger configuration only."""
        fmt = '<B3x3I3B64sx'
        expected = struct.pack(fmt, 1, 5000, 0, 64, 1, 1, 1, b'Configs/RoboMowerTelemetry1')
        if original != expected:
            raise ValueError('Unknown logging settings. Preserve the existing configuration.')
        return struct.pack(fmt, 1, *self.timing, 1, 1, 1, b'Configs/RoboMowerTelemetry1')

    def budget(self, minutes, *, bytes_per_sample, bytes_free, files_free, samples_free):
        """Count complete files plus the withheld file and one partial batch."""
        if any(type(v) is not int or v < 0 for v in
               (minutes, bytes_per_sample, bytes_free, files_free, samples_free)):
            raise ValueError('Non-negative integer inputs required')
        if not minutes or not bytes_per_sample:
            raise ValueError('Positive duration and per-sample cost required')
        batch_ms = self.interval_ms * self.cycles_per_file
        files = (minutes * 60000 + batch_ms - 1) // batch_ms + 2
        samples = files * self.cycles_per_file
        size = samples * bytes_per_sample
        return dict(files=files, samples=samples, bytes=size,
                    fits=files <= files_free and samples <= samples_free and size <= bytes_free,
                    nominal_unattended_ms=(self.file_slots - 2) * batch_ms)


SURVEY = SurveyCadence()
