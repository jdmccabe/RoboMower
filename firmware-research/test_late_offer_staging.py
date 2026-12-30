"""Exercise the archived SDK and simulated storage on both exact signed images."""
from types import SimpleNamespace

import late_offer_release as release

legacy = release.prior.isolated('test_native_delivery_staging')
legacy.bundle = SimpleNamespace(assets=release.assets, bundle=release.signed)


class SignedStage(legacy.SDKTests):
    pass
