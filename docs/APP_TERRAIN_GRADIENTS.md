# Terrain tile display

The incline view uses a grayscale gradient on each one-metre tile. White is
the high side; the low side darkens linearly with slope angle. Zero degrees is
all white. At the current 45-degree validated-data/display limit, the low side
is black. This is a display limit, not a claim about the IMU hardware range.
The gradient is defined in the map's east/north coordinates, so it follows the
slope under the map's flipped screen transform. Diagonal tiles keep their high
extreme white and low extreme at the intended darkness.

Where slope magnitude is known but direction is not, a uniform gray tile with
a dashed outline avoids inventing a high/low side. Conflicting readings have
no gradient. Confidence mode retains its separate repeatability colors.
When both overlays are enabled, terrain draws above cutting colors; hide it
to see the last-cut ages. Unknown cutting ground remains gray.

## Direction references

The existing measured-bearing calibration remains available. An additional
optional native-heading reference is supported only when the owner confirms
these saved placements: first incline facing downhill, then quarter-turn left
with downhill on the right. The reader validates stable paired headings and
checks the observed cutter positions against the saved forward cutter offset
to establish the native heading's east/north convention. It then fits the
existing two-heading tilt reference, including its ten-degree disagreement
limit. Wrong geometry, frame, heading quality, quarter-turn, or stale calibration
revision rejects the change. This is PC calibration data; no firmware or mower
security setting is changed.

For this owner's already recorded December 15 placements, the fit passed with
9.9 degrees disagreement and produced 441 directional steady-travel tiles at
the December 16 check. This remains an **estimated** direction, not an
independently compass-validated bearing. The original magnitude calibration
and raw captures were preserved in a private backup before the PC-only update.

Historical directions require a matched origin/reference, reliable heading,
valid roll/pitch, at least three degrees incline and agreement within two
degrees between calibrated vector magnitude and the reported slope. The
screened view uses steady-travel samples and rejects directions whose spread
exceeds 15 degrees. Magnitude-only interpolated cells do not receive invented
directions. The result remains planning evidence; it does not authorize mower
routing or certify dynamic sensor accuracy.

Pure math tests verify cardinal/diagonal directions and contrast endpoints.
The isolated browser fixture verifies gray unknown coverage, date updates,
phone-width lookup and an east-downhill white-to-black tile. Real saved-data
checks verify the reference fit and available directional tiles.
