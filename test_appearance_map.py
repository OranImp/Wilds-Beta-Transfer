"""Run with python -m unittest -v. 纯函数测试，不需要真实存档。"""
import unittest

import appearance_map as m

RETAIL_MAX = 241
BETA_MAX = 497


class SplitTests(unittest.TestCase):
    def test_first_piece(self):
        self.assertEqual(m.split(0, RETAIL_MAX), (0, 0, 0))

    def test_second_piece(self):
        self.assertEqual(m.split(1, RETAIL_MAX), (0, 0, 1))

    def test_series_boundary(self):
        self.assertEqual(m.split(m.PARTS, RETAIL_MAX), (0, 1, 0))

    def test_gender_boundary(self):
        self.assertEqual(m.split(RETAIL_MAX * m.PARTS, RETAIL_MAX), (1, 0, 0))

    def test_last_a_type(self):
        self.assertEqual(m.split(RETAIL_MAX * m.PARTS - 1, RETAIL_MAX),
                         (0, RETAIL_MAX - 1, m.PARTS - 1))


class JoinTests(unittest.TestCase):
    def test_round_trip(self):
        for index in (0, 1, 4, 5, 1204, 1205, 2328, 2409):
            gender, series, part = m.split(index, RETAIL_MAX)
            self.assertEqual(m.join(gender, series, part, RETAIL_MAX), index)

    def test_known_values(self):
        self.assertEqual(m.join(0, 0, 0, RETAIL_MAX), 0)
        self.assertEqual(m.join(0, 0, 1, RETAIL_MAX), 1)
        self.assertEqual(m.join(1, 0, 0, RETAIL_MAX), 1205)


class RemapTests(unittest.TestCase):
    def test_a_type_unchanged(self):
        for index in (0, 155, 1204):
            self.assertEqual(m.remap(index, RETAIL_MAX, BETA_MAX), index)

    def test_b_type_shifted(self):
        self.assertEqual(m.remap(1205, RETAIL_MAX, BETA_MAX), 2485)
        self.assertEqual(m.remap(2328, RETAIL_MAX, BETA_MAX), 3608)

    def test_b_type_offset_is_series_shift(self):
        delta = (BETA_MAX - RETAIL_MAX) * m.PARTS
        for index in (1205, 1360, 2328):
            self.assertEqual(m.remap(index, RETAIL_MAX, BETA_MAX), index + delta)

    def test_remap_bits_drops_out_of_range(self):
        bits = {1204, 1205, 2328}
        self.assertEqual(m.remap_bits(bits, RETAIL_MAX, BETA_MAX, 3609), {1204, 2485, 3608})
        self.assertEqual(m.remap_bits(bits, RETAIL_MAX, BETA_MAX, 3608), {1204, 2485})

    def test_remap_bits_limit(self):
        bits = {1205}
        self.assertEqual(m.remap_bits(bits, RETAIL_MAX, BETA_MAX, 2485), set())

    def test_remap_bits_is_injective(self):
        bits = set(range(1205, 1400))
        mapped = m.remap_bits(bits, RETAIL_MAX, BETA_MAX, 5000)
        self.assertEqual(len(mapped), len(bits))

    def test_constants(self):
        self.assertEqual(m.RETAIL_SERIES_MAX, 241)
        self.assertEqual(m.BETA_SERIES_MAX, 497)

    def test_remap_bits_whitelist_filter(self):
        bits = {0, 1, 1205, 1210}
        mapped = m.remap_bits(bits, m.RETAIL_SERIES_MAX, m.BETA_SERIES_MAX, 5000,
                              valid=lambda g, s, p: s == 0 and p == 0)
        self.assertEqual(mapped, {0, 2485})

    def test_remap_bits_rejects_invalid_gender_series_and_negative(self):
        invalid_bits = {-1, 2 * m.RETAIL_SERIES_MAX * m.PARTS}
        self.assertEqual(m.remap_bits(invalid_bits, m.RETAIL_SERIES_MAX, m.BETA_SERIES_MAX, 10000), set())
        # Shrinking BETA -> RETAIL must drop series >= RETAIL_SERIES_MAX instead of spilling into gender=1
        overflow_series = {m.join(0, m.RETAIL_SERIES_MAX, 0, m.BETA_SERIES_MAX)}
        self.assertEqual(m.remap_bits(overflow_series, m.BETA_SERIES_MAX, m.RETAIL_SERIES_MAX, 5000), set())

    def test_bits_of_clamps_to_data_bytes(self):
        data = bytes([0b1010_0001])
        self.assertEqual(m.bits_of(data, 64), {0, 5, 7})


class BitmapTests(unittest.TestCase):
    def test_bits_of(self):
        data = bytearray(2)
        data[0] = 0b0000_0101
        data[1] = 0b0000_0010
        self.assertEqual(m.bits_of(data, 16), {0, 2, 9})

    def test_set_bit(self):
        data = bytearray(2)
        m.set_bit(data, 3)
        m.set_bit(data, 9)
        self.assertEqual(m.bits_of(data, 16), {3, 9})


if __name__ == '__main__':
    unittest.main()
