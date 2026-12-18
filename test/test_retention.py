import unittest

from gdo.doorbell import module_doorbell


class RetentionTest(unittest.TestCase):
    def test_retention(self):
        field = module_doorbell().config_column('doorbell_retention_days')
        self.assertEqual(7, field.get_value())
        for days in range(8):
            self.assertTrue(field.validate(str(days)))
            self.assertEqual(days, field.val(field.to_val(days)).get_value())
        for val in ('8', '-1', '1.5', '', None):
            self.assertFalse(module_doorbell().config_column('doorbell_retention_days').validate(val))
