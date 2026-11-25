# Reference provenance

Downloaded from https://docs.developer.husqvarnagroup.cloud/automower-connect-api/swagger.yml
on 2026-09-11 UTC (2026-09-10 America/Chicago).

SHA256: `E391B5E9513A61EF421B99DA86E62F7DD6AE6B36C24902438D27AE12B4509060`

The portal's live OpenAPI tab linked this file. Authentication flow and quotas
were read directly from the signed-in portal's README pages. The specification
is vendor reference material; its presence does not establish 440iQ support for
every operation. Local integration tests: 9 passed. PowerShell preview launcher,
work-area-height preview and custom-rule preview passed.

Live validation on 2026-09-11 UTC: RoboMower 440iQ application created with
Authentication API and Automower Connect API connected. Client-credentials login,
GET /mowers and token revocation completed successfully (CLI exit 0). The API
returned Husqvarna Automower 440 iQ with workAreas, headlights, position,
canConfirmError and stayOutZones capabilities. No control commands were sent;
actual setting changes and command execution remain untested. Credentials and
tokens were not saved to project files.
