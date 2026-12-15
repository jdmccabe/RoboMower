"""The existing closure and lease handoff gates with the survey binding."""
import unittest
from unittest.mock import patch
import survey_logger_form_keepalive as k


class SurveyKeeperTests(unittest.TestCase):
    def test_only_confirmed_closed_lease_hands_off_once(self):
        calls=[]
        keeper=k.Handoff(lambda pin:calls.append('one'))
        keeper.ready.set()
        keeper.closed=True
        keeper.finished.set()
        keeper.execute('0000')
        self.assertEqual(calls,['one'])
        with patch.object(k.h.update.form,'save_state'):
            keeper.execute('0000')
        self.assertEqual(calls,['one'])

    def test_uncertain_closure_never_launches(self):
        calls=[]
        keeper=k.Handoff(lambda pin:calls.append('unexpected'))
        keeper.ready.set()
        keeper.finished.set()
        with patch.object(k.h.update.form,'save_state'):
            keeper.execute('0000')
        self.assertEqual(calls,[])
