"""Synthetic equipment boxes exercising merge, DSSS round-trip and preset isolation."""
import struct
import unittest
from contextlib import redirect_stdout
from io import StringIO

import transfer as app


def words(*values):
    return struct.pack('<' + 'I' * len(values), *values)


def obj(*fields):
    return words(len(fields), 0) + b''.join(fields)


def nested(name, *fields):
    return words(app.h(name), 17) + obj(*fields)


def array(name, kind, size, count, data):
    return words(app.h(name), 0xffffffff, kind, size, count, 0) + data


def equipment(cat, kind=0, bug=-1):
    values = dict(Category_Gender=cat, FreeVal0=kind, FreeVal1=0, FreeVal2=0,
                  FreeVal3=bug, FreeVal4=0, FreeVal5=0, EntryNum=int(cat != 141),
                  BonusByCreating=0, BonusByGrinding=0, GrindingNum=0)
    return obj(*(words(app.h(k), 7, 4, v & 0xffffffff) for k, v in values.items()),
               array('EquipmentAccessoryIdArray', 5, 2, 3, b'\xff'*6 + bytes(2)),
               array('BowgunCustomizeId', 7, 4, 2, bytes(8)),
               array('EquipmentGemIndex', 5, 2, 15, bytes(32)))


def save(rows, main=-1, off=-1, beta=False):
    count = 10000 if beta else 2400
    # Keep a few writable slots. Other empty slots only need the fields read by eq/entry.
    empty = obj(*(words(app.h(k), 7, 4, v) for k, v in
                  [('Category_Gender', 141), ('FreeVal0', 0), ('FreeVal1', 0),
                   ('FreeVal2', 0), ('EntryNum', 0)]))
    box = b''.join(rows) + equipment(141)*5 + empty*(count-len(rows)-5)
    worn = [main] + [-1]*6 + [off] + [123] + [-1]*6
    equip = nested('_Equip', array('_EquipBox', 17, 0, count, box),
                   array('_AccessoryBox', 17, 0, 0, b''),
                   nested('_EquipIndex', array('Index', 7, 4, 15, struct.pack('<15i', *worn))),
                   array('_Preset', 7, 4, 2, words(0, 1)))
    flags = words(app.h('_MissionClearFlag'), 17, 2, 0x1ca59446,
                  0x861ab707, 0xffffffff, 8, 4, 47, 0) + bytes(188) + words(0xb8190ec9, 7, 4, 1504)
    return bytes(4) + obj(equip, nested('_Item', array('_BoxItem', 17, 0, 0, b'')),
                          nested('_Mission', flags)) + b'tail'


def glaive(bug):
    return equipment(13, 10, bug)


class WearKinsectTests(unittest.TestCase):
    def migrate(self, source, beta, wear=True):
        end, role = app.obj(beta, 4)
        sid = 76561197960265728 + 123
        with redirect_stdout(StringIO()) as log:
            raw, *_ = app.merge(source, app.obj(source, 4)[1], beta, role, sid, end, wear)
        out = app.sc.unpack_save(raw, sid) if raw else beta
        worn = app.worn_indices(out, role)[1]
        self.assertEqual(worn[8:], app.worn_indices(beta, role)[1][8:])
        start, stop, _ = app.sub(beta, role, '_Equip')[app.h('_Preset')]
        self.assertEqual(out[start:stop], beta[start:stop])
        return out, (worn[0], worn[7]), log.getvalue()

    def test_two_hands_reversed_existing_bindings_and_repeat(self):
        src = save([glaive(2), glaive(3), equipment(37), equipment(37, 1)], 0, 1)
        beta = save([glaive(3), glaive(2), equipment(37), equipment(37, 1)], beta=True)
        out, hands, log = self.migrate(src, beta)
        self.assertEqual(hands, (1, 0))
        self.assertNotIn('自行更换', log)
        self.assertEqual(out, self.migrate(src, out)[0])

    def test_conflict_preserves_existing_binding(self):
        src = save([glaive(2), glaive(2), equipment(37)], 0, 1)
        beta = save([glaive(3), glaive(2), equipment(37), equipment(37, 1)], beta=True)
        out, hands, log = self.migrate(src, beta)
        self.assertEqual(hands, (1, 0))
        self.assertIn('副武器操虫棍', log)
        self.assertIn('保留 Beta 原有绑定', log)
        self.assertNotIn('主武器操虫棍', log)
        self.assertEqual(self.box(out), self.box(beta))

    def box(self, data):
        start, end, _ = app.sub(data, app.obj(data, 4)[1], '_Equip')[app.h('_EquipBox')]
        return data[start:end]

    def test_new_glaives_share_remapped_kinsect(self):
        src = save([glaive(2), glaive(2), equipment(37)], 0, 1)
        out, hands, log = self.migrate(src, save([equipment(37, 1)], beta=True))
        self.assertEqual(hands, (2, 3))
        self.assertNotIn('自行更换', log)
        rows = app.eq(out, app.obj(out, 4)[1])
        for i in hands:
            self.assertEqual(app.u(out, rows[i][-1][app.h('FreeVal3')][0]+12), 1)

    def test_invalid_reference_uses_default_or_keeps_outfit(self):
        src = save([glaive(99999)], 0)
        _, hands, log = self.migrate(src, save([equipment(37)], beta=True))
        self.assertEqual(hands, (1, -1))
        self.assertIn('已选用替代猎虫', log)
        _, hands, log = self.migrate(src, save([equipment(13)], 0, beta=True))
        self.assertEqual(hands, (0, -1))
        self.assertIn('仅合并库存', log)

    def test_inventory_mode_does_not_equip(self):
        src = save([glaive(1), equipment(37)], 0)
        _, hands, log = self.migrate(src, save([], beta=True), wear=False)
        self.assertEqual(hands, (-1, -1))
        self.assertNotIn('自行更换', log)

    def test_main_fallback_cannot_steal_exact_offhand(self):
        src = save([glaive(-1), glaive(2), equipment(37)], 0, 1)
        beta = save([glaive(2), glaive(3), equipment(37), equipment(37, 1)], beta=True)
        out, hands, log = self.migrate(src, beta)
        self.assertEqual(hands, (1, 0))
        self.assertIn('主武器操虫棍', log)
        self.assertNotIn('副武器操虫棍', log)
        self.assertEqual(self.box(out), self.box(beta))

    def test_unavailable_kinsect_and_ordinary_main(self):
        src = save([equipment(13), glaive(2), equipment(37, 99999)], 0, 1)
        _, hands, log = self.migrate(src, save([equipment(37)], beta=True))
        self.assertEqual(hands, (1, 2))
        self.assertIn('副武器操虫棍', log)
        self.assertIn('自行更换', log)

    def test_unrepairable_beta_still_aborts(self):
        with self.assertRaisesRegex(ValueError, '无法修复'):
            self.migrate(save([glaive(-1)], 0), save([glaive(-1)], beta=True))

    def test_repaired_binding_reports_substitution(self):
        src = save([glaive(-1)], 0)
        _, hands, log = self.migrate(src, save([glaive(-1), equipment(37)], beta=True))
        self.assertEqual(hands, (0, -1))
        self.assertIn('已选用替代猎虫', log)
        self.assertNotIn('保留 Beta 原有绑定', log)
