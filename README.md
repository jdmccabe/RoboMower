# RoboMower

A local PC companion app and owner-authorized Husqvarna Automower 440 iQ research.
The responsive React interface also supports phone-sized screens. The local
FastAPI service keeps account credentials and mower data on your computer.

## Start here

- [Run the companion app](app/README.md)
- [Features and implementation status](docs/440IQ_APP_FEATURES.md)
- [Improvement roadmap](docs/440IQ_FEATURE_ROADMAP.md)
- [Owner firmware update protocol and its limits](docs/440IQ_WIFI_FIRMWARE_PROTOCOL.md)
- [Onboard logging investigation](docs/440IQ_ONBOARD_LOGGING.md)
- [Publication scope](PUBLICATION.md)

Cloud features use your own Husqvarna developer application and account.
The initial workspace is explicitly synthetic. Never commit your credentials,
maps, logs, firmware dumps or signing keys.

## Experimental firmware research

The research tools target one exact firmware version and require private inputs
that are not distributed. Native logging and sustained Wi-Fi delivery remain
under investigation; this is not a general installer for stock mowers.
Initial owner bootstrap used physical SWD access. Research identifiers in this
public snapshot are placeholders, and existing image/source qualification gates
must not be weakened to make another device pass. Ordinary owner authentication
and owner signatures remain required; legacy vendor-key retrieval is disabled.

## Publication

This repository starts with a sanitized source snapshot, not the private local
Git history. Raw evidence and exact device recovery artifacts remain local.
No redistribution license has been selected yet. Third-party dependencies
retain their own licenses; proprietary vendor binaries are not included.
