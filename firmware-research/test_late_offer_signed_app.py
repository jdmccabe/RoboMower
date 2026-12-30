"""Offline PC journal/receiver qualification with the two real signature companions."""
import late_offer_release as release
import test_late_offer_app as app


class SignedRoundTrip(app.AppRoundTrip):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bundles = {m:release.signed(m) for m in ('diagnostic','restore')}
        cls.files = cls.bundles['diagnostic']['files']
        release.require(cls.files == cls.bundles['restore']['files'], 'Signature sets differ')
        cls.file_hash = app.fingerprint({k:app.digest(v) for k,v in cls.files.items()})

    def bundle(self, mode):
        return dict(self.bundles[mode],files=self.bundles[mode]['files'].copy())
