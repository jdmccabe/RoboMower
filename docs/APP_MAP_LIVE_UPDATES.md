# Automatic map display

The PC service polls cloud status every 45 seconds. The open map checks saved
position reports every 10 seconds and displays their source and report age.
Approximate cloud GPS has no individual fix timestamp or accuracy estimate.
The app cannot promise a new satellite fix with every cloud request.

Map consumers now use the same saved-frame revalidation as the position view.
An area edit or a new export does not require another nearby installation read
when the mower identity and dock anchors still match. Changed anchors still
block map placement. The existing source capture is preserved.

Cutting coverage now includes [estimated dated Wi-Fi cutting strips](APP_LAST_CUT_MAP.md).
It uses a verified source-clock reference, the reported cutter offset and
qualified blade/position samples. Gaps remain gray and unknown. Older recordings
without a clock reference remain in the archive but are not colored as dated
cuts. Their receipt times are not substituted for last-cut dates. The optional measured-reference
footprint layer remains separate.

Incidents is independent of Terrain. The app refreshes its saved layers every
30 seconds while shown and requests cloud messages automatically when that
archive is more than five minutes old. A failed cloud read keeps saved reports
visible. Wi-Fi fault samples are grouped into consecutive recording episodes;
reliable positions are drawn, while episodes without such positions remain
listed in the onboard fault log. Neither the message count nor the episode
count is a count of unique physical collisions.

Live verification recovered 111 archived messages, including 20 located cloud
fault reports, and 34 onboard fault episodes, six with reliable positions.
The cutting layer displayed over 5,900 blade-on samples. Mowing and Wi-Fi
delivery continued after a PC-service restart. No firmware or mower setting
changed. See [verification](verification/map-display-live-20261215.json).

The focused backend checks and final frontend build passed. The isolated
`scripts/map-refresh-browser-smoke.js` check verifies timed position changes,
new Wi-Fi cutting points and incidents with Terrain unchecked using synthetic
API replies and no mower commands. Its clock is installed before app startup
so that the polling timers are actually controlled by the test.
