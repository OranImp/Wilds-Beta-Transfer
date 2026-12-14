"""Run with python -m unittest -v on Windows. No real saves or network required."""
import json
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO
import save_codec
import transfer as app


class SourceTests(unittest.TestCase):
    def test_repeated_id(self):
        for empty in (0, 0xffffffff):
            for nums in ((4,6),(6,4),(6,6)):
                rows = [(empty,1,0),(1,0,1),(1,nums[0],2),(1,nums[1],3)]
                self.assertEqual(app.source_counts(rows,empty,'箱'),({1:6},1))

    def test_invalid_repeat_stops(self):
        with self.assertRaisesRegex(ValueError,'数量异常'):
            app.source_counts([(1,6,0),(1,10000,1)],0,'箱')


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        # Synthetic mission with a nonzero field offset and unrelated bits set.
        self.data = bytearray(268)
        struct.pack_into('<10I', self.data, 24, 0x71379cfa, 17, 2, 0x1ca59446,
                         0x861ab707, 0xffffffff, 8, 4, 47, 0)
        struct.pack_into('<4I', self.data, 252, 0xb8190ec9, 7, 4, 1504)
        self.data[64:252] = bytes([0x91])*188

    def read_flags(self):
        with patch.object(app, 'h', side_effect=lambda name: name), patch.object(
                app, 'sub', return_value={'_MissionClearFlag': (24,268,17)}):
            return app.upgrade_flags(bytes(self.data), {})

    def test_only_missing_missions_change(self):
        for a,b in ((0,0),(32,0),(0,2),(32,2)):
            self.data[66],self.data[73] = 0x91|a,0x91|b
            expected = self.data[24:]
            expected[42],expected[49] = 0xb1,0x93
            start,flags,missing = self.read_flags()
            self.assertEqual((start,flags),(24,expected))
            self.assertEqual(missing, ([] if a else ['002170']) + ([] if b else ['010115']))

    def test_incompatible_layout_stops(self):
        for offset in (44,48,52,264):
            self.data[offset] ^= 1
            with self.assertRaises(ValueError):
                self.read_flags()
            self.data[offset] ^= 1


class WearTests(unittest.TestCase):
    def setUp(self):
        self.source = (1, 2, 3, 4, 5, 6, 7, 0, 3, -1, -1, -1, -1, -1, -1)
        self.rows = [(0, 13, 3, 90, 0, {}), (1, 13, 3, 90, 0, {})]
        self.rows += [(part+2, 1, 42, part, 0, {}) for part in range(5)]
        self.rows.append((7, 21, 192, 1, 0, {}))
        self.mapping = {index: 20 + index for index in range(8)}

    def test_reordered_matching_and_beta_tail(self):
        plan = app.plan_worn(self.source, self.rows, self.mapping)
        self.assertEqual(plan, (21, 22, 23, 24, 25, 26, 27, 20))
        self.assertEqual(len(plan), 8)

    def test_empty_optional_parts(self):
        source = (1,) + (-1,) * 14
        self.assertEqual(app.plan_worn(source, self.rows, self.mapping), (21,) + (-1,) * 7)

    def test_skip_or_collision_aborts(self):
        for value in (None, 21, 4999, -1):
            mapping = self.mapping.copy()
            if value is None:
                del mapping[7]
            else:
                mapping[7] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                app.plan_worn(self.source, self.rows, mapping)

    def test_wrong_weapon_category_or_part(self):
        for index, category, kind in [(0, 21, 192), (1, 21, 192), (7, 45, 1)]:
            rows = self.rows.copy()
            rows[index] = (index, category, kind, 0, 0, {})
            with self.subTest(index=index), self.assertRaises(ValueError):
                app.plan_worn(self.source, rows, self.mapping)
        with self.assertRaises(ValueError):
            app.plan_worn((1, 3, 2) + self.source[3:], self.rows, self.mapping)

    def test_index_shape(self):
        data = struct.pack('<6I15i', 0, 0xffffffff, 7, 4, 15, 0, *self.source)
        with patch.object(app, 'h', side_effect=lambda name: name), \
             patch.object(app, 'sub', return_value={'Index': (0, len(data), 0xffffffff)}):
            self.assertEqual(app.worn_indices(data, {}), (24, self.source))
            with self.assertRaises(ValueError):
                app.worn_indices(data[:16]+struct.pack('<I', 14)+data[20:], {})


class BackupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.user = root / '123'
        self.home = root / 'backups'
        self.retail = self.user / '2246340/remote/win64_save'
        self.beta = self.user / '3065170/remote/win64_save'
        self.r = self.retail / 'data001Slot.bin'
        self.a = self.beta / 'SS4_data002Slot.bin'
        self.b = self.beta / 'SS4_data003Slot.bin'
        self.save = self.home / '123' / 'test'
        for f in (self.r, self.a, self.b):
            f.parent.mkdir(exist_ok=True, parents=True)
            f.write_bytes(b'DSSS' + f.name.encode())
        self.old = app.snapshot(self.retail, self.beta)
        self.enterContext(patch.object(app, 'closed'))
        self.enterContext(redirect_stdout(StringIO()))

    def menu(self, action, *inputs):
        with patch('builtins.input', side_effect=inputs):
            app.run(self.user, action, self.home)

    def test_beta_single_and_undo(self):
        self.menu('3')
        self.a.write_bytes(b'DSSSnew')
        self.b.write_bytes(b'DSSSother')
        self.menu('2', '1', '3', 'RESTORE')
        self.assertEqual(self.a.read_bytes(), self.old['Beta', self.a.name])
        self.assertEqual(self.b.read_bytes(), b'DSSSother')
        self.menu('2', '1', '3', 'RESTORE')
        self.assertEqual(self.a.read_bytes(), b'DSSSnew')

    def test_restore_version_preserves_extra(self):
        self.menu('3')
        self.a.unlink()
        self.b.write_bytes(b'DSSSnew')
        extra = self.beta / 'SS4_data004Slot.bin'
        extra.write_bytes(b'DSSSextra')
        self.menu('2', '1', '2', 'RESTORE')
        self.assertEqual(extra.read_bytes(), b'DSSSextra')
        for key, value in self.old.items():
            self.assertEqual(app.snapshot(self.retail, self.beta)[key], value)

    def test_retail_only_and_cancel(self):
        self.a.unlink()
        self.b.unlink()
        self.menu('3')
        self.r.write_bytes(b'DSSSnew')
        self.menu('2', '1', '1', '')
        self.assertEqual(self.r.read_bytes(), b'DSSSnew')
        self.menu('2', '1', '1', 'RESTORE')
        self.assertEqual(self.r.read_bytes(), self.old['Retail', self.r.name])

    def test_hash_failure(self):
        self.menu('3')
        next(self.home.rglob(self.a.name)).write_bytes(b'DSSSbad')
        with self.assertRaises(ValueError):
            self.menu('2', '1', '2')
        self.assertEqual(app.snapshot(self.retail, self.beta), self.old)

    def test_legacy(self):
        self.save.mkdir(parents=True)
        (self.save/'Beta').mkdir()
        raw = self.a.read_bytes()
        (self.save/'Beta'/self.a.name).write_bytes(raw)
        (self.save/'info.json').write_text(json.dumps(
            dict(target=self.a.name, hashes={'Beta/'+self.a.name:app.digest(raw)})))
        self.a.write_bytes(b'DSSSnew')
        self.menu('2', '1', '1', 'RESTORE')
        self.assertEqual(self.a.read_bytes(), raw)

    def test_reject_wrong_account_and_bad_name(self):
        app.backup_files(self.save,self.old,'手动')
        manifest = self.save/'info.json'
        meta = app.metadata(self.save)
        for bad in [dict(meta,account='456'),dict(meta,hashes={'Beta/../outside.bin':'0'*64})]:
            manifest.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                app.metadata(self.save)

    def test_race(self):
        self.a.write_bytes(b'DSSSother')
        with self.assertRaises(RuntimeError):
            app.replace_files(self.retail,self.beta,self.old,{('Beta',self.a.name):b'DSSSnew'},self.save,'合并前')
        self.assertEqual(self.a.read_bytes(),b'DSSSother')

    def test_second_write_failure(self):
        replace = os.replace
        def fail(src, dest):
            if dest == self.b:
                raise PermissionError('locked')
            replace(src,dest)
        with patch.object(os,'replace',side_effect=fail), self.assertRaises(PermissionError):
            app.replace_files(self.retail,self.beta,self.old,
                {('Beta',p.name): b'DSSSnew' for p in (self.a,self.b)},self.save,'回档前')
        self.assertEqual(app.snapshot(self.retail,self.beta),self.old)
        self.assertFalse(list(self.beta.glob('*.tmp')))

    def test_running_game(self):
        app.closed.side_effect = RuntimeError('running')
        with self.assertRaises(RuntimeError):
            self.menu('3')
        self.assertFalse(self.home.exists())

    def test_cloud_link_and_chinese_folder(self):
        p = self.home / '下载 测试' / 'win64_save_data001Slot (1).bin'
        p.parent.mkdir(parents=True)
        data = b'DSSS'+bytes(24)+(8).to_bytes(8,'little')+bytes(4)
        p.write_bytes(data)
        with patch.object(os,'startfile') as launch, patch('builtins.input',side_effect=['C',f'"{p.parent}"']):
            self.assertEqual(app.ask_source(),(p,data))
            launch.assert_called_once_with(app.CLOUD)
        self.assertEqual(app.source_file(f'"{p}"'),p)

    def test_ambiguous_folder_and_bad_file(self):
        self.assertEqual(app.source_file(str(self.user/'2246340')),self.r)
        (self.retail/'data001Slot (1).bin').write_bytes(b'DSSS')
        with self.assertRaises(ValueError): app.source_file(str(self.retail))
        with self.assertRaises(ValueError): app.source_file(str(self.a))
        with self.assertRaises(ValueError): app.external_bytes(self.r)

    def test_no_retail_cancel(self):
        self.r.unlink()
        self.menu('1','')
        self.menu('4','')
        self.assertFalse(self.r.exists())
        self.assertFalse(self.home.exists())

    def test_bad_account_no_write(self):
        self.r.unlink()
        with patch.object(app,'ask_source',return_value=(self.r,b'bad')):
            with self.assertRaisesRegex(ValueError,'账号'):
                app.run(self.user,'4',self.home)
        self.assertEqual(self.a.read_bytes(),self.old['Beta',self.a.name])
        self.assertFalse(self.r.exists())
        self.assertFalse(self.home.exists())

    def test_character_extra_enter(self):
        with patch('builtins.input',side_effect=['', '  ', '', '2']):
            self.assertEqual(app.choose('roles',[('A',1),('B',2)],character=True),2)

    def test_character_quit_and_default_menu(self):
        for role,keys in [(True,['','q']),(False,[''])]:
            with patch('builtins.input',side_effect=keys),self.assertRaises(SystemExit):
                app.choose('menu',[('A',1)],character=role)


class CodecTests(unittest.TestCase):
    def test_murmur3_32_known_values(self):
        self.assertEqual(save_codec.murmur3_32(b'', 0), 0)
        self.assertEqual(save_codec.murmur3_32(b'', 0xFFFFFFFF), 0x81F16F39)
        self.assertEqual(save_codec.murmur3_32(b'a', 0xFFFFFFFF), 0x2A684527)
        self.assertEqual(save_codec.murmur3_32(b'hello', 0xFFFFFFFF), 0x237B85CB)
        self.assertEqual(save_codec.murmur3_32(b'_Data', 0xFFFFFFFF), 0x695A3627)
        self.assertEqual(save_codec.murmur3_32(b'_EquipBox', 0xFFFFFFFF), 0x9F7AAD2A)

    def test_cityhash64_all_branches(self):
        expected = {
            0: 0x9AE16A3B2F90404F,
            1: 0xDD2A3A8882F9C76A,
            4: 0xCC1E778137AE6D69,
            8: 0x7D507025ED4EECFD,
            16: 0xD836480326A974D6,
            17: 0x5CDED6CB65C9DAC6,
            32: 0xA03300E1B2BE6DA7,
            33: 0xB312B9836521BAF5,
            64: 0x74DDC89FBE16253F,
            65: 0x5709ECEF010A51E4,
            128: 0xA9E79AD8F1C9F5A7,
            1024: 0x38AED3306AF49BE7,
        }
        for n, want in expected.items():
            buf = bytes((i * 37 + 11) & 0xFF for i in range(n))
            with self.subTest(length=n):
                self.assertEqual(save_codec.cityhash64(buf), want)

    def test_aes128_ofb_nist_and_consistency(self):
        # NIST SP 800-38A F.4.1
        key = bytes.fromhex('2b7e151628aed2a6abf7158809cf4f3c')
        iv = bytes.fromhex('000102030405060708090a0b0c0d0e0f')
        pt = bytes.fromhex(
            '6bc1bee22e409f96e93d7e117393172a'
            'ae2d8a571e03ac9c9eb76fac45af8e51'
            '30c81c46a35ce411e5fbc1191a0a52ef'
            'f69f2445df4f9b17ad2b417be66c3710'
        )
        ct = bytes.fromhex(
            '3b3fd92eb72dad20333449f8e83cfb4a'
            '7789508d16918f03f53c52dac54ed825'
            '9740051e9c5fecf64344f7a82260edcc'
            '304c6528f659c77866a510d9c1d6ae5e'
        )
        self.assertEqual(save_codec.aes128_ofb(key, iv, pt), ct)
        self.assertEqual(save_codec._aes128_ofb_pure(key, iv, pt), ct)
        self.assertEqual(save_codec.aes128_ofb(key, iv, b''), b'')

        sample = bytes((i * 73 + 19) & 0xFF for i in range(4099))
        fast = save_codec.aes128_ofb(key, iv, sample)
        pure = save_codec._aes128_ofb_pure(key, iv, sample)
        self.assertEqual(fast, pure)
        self.assertEqual(save_codec.aes128_ofb(key, iv, fast), sample)

    def test_pack_unpack_roundtrip_and_errors(self):
        sid = 76561197960265728 + 123456
        plain = os.urandom(50000) if hasattr(os, 'urandom') else bytes(range(256)) * 200
        packed = save_codec.pack_save(plain, sid)
        self.assertEqual(packed[:4], b'DSSS')
        self.assertEqual(save_codec.unpack_save(packed, sid), plain)

        with self.assertRaises(save_codec.ChecksumError):
            save_codec.unpack_save(packed, sid + 1)

        tampered = bytearray(packed)
        tampered[20] ^= 0xFF
        with self.assertRaisesRegex(ValueError, 'checksum'):
            save_codec.unpack_save(bytes(tampered), sid)

        with self.assertRaisesRegex(ValueError, 'DSSS'):
            save_codec.unpack_save(b'BAD!' + packed[4:], sid)


class GlaiveAndGemTests(unittest.TestCase):
    def test_remap_kinsect_prefers_migrated_then_default(self):
        ra = [
            (0, 13, 10, 0, 0, {}),
            (1, 37, 0, 0, 0, {}),
            (2, 37, 10, 0, 0, {}),
        ]
        destinations = {1: 45}
        self.assertEqual(app.remap_kinsect(1, ra, destinations, 0), 45)
        self.assertEqual(app.remap_kinsect(2, ra, destinations, 0), 0)
        self.assertEqual(app.remap_kinsect(999, ra, destinations, 0), 0)
        self.assertEqual(app.remap_kinsect(-1, ra, destinations, 0), 0)
        self.assertIsNone(app.remap_kinsect(2, ra, destinations, None))

    def test_clean_gem_index_skips_socketed_template(self):
        socketed = struct.pack('<15h', 5, *([-1] * 12), 0, 0)
        clean_gs = struct.pack('<15h', *([-1] * 13), 0, 0)
        clean_other = b'\x00' * 30
        rb = [
            (0, 13, 0, 0, 0, {'gems': socketed}),
            (1, 13, 0, 1, 0, {'gems': clean_gs}),
            (2, 13, 3, 0, 0, {'gems': socketed}),
        ]
        read_val = lambda m, k: m['gems']
        self.assertEqual(app.clean_gem_index(13, 0, rb, read_val), clean_gs)
        # No clean template for cat=13, wtype=3 -> fallback to zero bytes
        self.assertEqual(app.clean_gem_index(13, 3, rb, read_val), clean_other)
        # No template for armor cat=0 -> fallback to -1*13 + 0*2
        self.assertEqual(app.clean_gem_index(0, 10, rb, read_val), clean_gs)
        # No template for kinsect cat=37 -> fallback to zero bytes
        self.assertEqual(app.clean_gem_index(37, 0, rb, read_val), clean_other)


class V06FeaturesTests(unittest.TestCase):
    def test_shatterseal_in_ids(self):
        self.assertIn((13, 0, 89), app.gear)
        self.assertIn((13, 0, 90), app.gear)
        self.assertNotIn((13, 0, 96), app.gear)

    def test_mandrake_decode(self):
        buf = bytearray(32)
        struct.pack_into('<2q', buf, 0, 12345 * 987654321, 987654321)
        self.assertEqual(app.mandrake_decode(buf, 0), 12345)
        struct.pack_into('<2q', buf, 0, 100, 0)
        self.assertIsNone(app.mandrake_decode(buf, 0))
        struct.pack_into('<2q', buf, 0, 101, 10)
        self.assertIsNone(app.mandrake_decode(buf, 0))
        struct.pack_into('<2q', buf, 0, -50, 10)
        self.assertIsNone(app.mandrake_decode(buf, 0))

    def test_outer_armor_bit_stride_remap(self):
        # Male bit: series=28, part=2 -> 28*5 + 2 = 142 (assuming (0,28,2) in app.gear)
        sample_series, sample_part = next((v, w) for c, v, w in app.gear if c in (0, 1) and v < 241)
        male_bit = sample_series * 5 + sample_part
        self.assertEqual(app.remap_outer_armor_bit(male_bit, app.gear), male_bit)
        female_ret = 1205 + sample_series * 5 + sample_part
        self.assertEqual(app.remap_outer_armor_bit(female_ret, app.gear), 2485 + sample_series * 5 + sample_part)
        self.assertIsNone(app.remap_outer_armor_bit(490 * 5, app.gear))

    def _build_rsz_buf(self, name):
        out = bytearray(b'\x00' * 4)
        out.extend(struct.pack('<2I', 3, 0x11111111))
        # Field 0: t=15 string
        raw_s = name.encode('utf-16le')
        out.extend(struct.pack('<3I', app.h('Name'), 15, len(name)) + raw_s)
        out.extend(b'\x00' * ((-len(out)) & 3))
        # Field 1: t=9 size=8 (requires 8-byte alignment after size word)
        out.extend(struct.pack('<3I', app.h('_Ver'), 9, 8))
        out.extend(b'\x00' * ((-len(out)) & 7))
        out.extend(struct.pack('<Q', 0x0102030405060708))
        # Field 2: t=16 size=16 (requires 16-byte alignment after size word)
        out.extend(struct.pack('<3I', app.h('Point'), 16, 16))
        out.extend(b'\x00' * ((-len(out)) & 15))
        out.extend(struct.pack('<2q', 777 * 999, 999))
        eb = len(out)
        out.extend(b'TAIL_164_BYTES!')
        return bytes(out), eb

    def test_realign_rsz_noop_identity(self):
        buf, eb = self._build_rsz_buf('个人组合1')
        out, new_eb = app.realign_rsz(buf, 4, eb, {})
        self.assertEqual(new_eb, eb)
        self.assertEqual(out, buf)

    def test_realign_rsz_string_length_change_preserves_8_16_alignment(self):
        for start_name in ('个人组合1', 'A', '较长的测试组合名字ABCDEF'):
            buf, eb = self._build_rsz_buf(start_name)
            _, fields = app.obj(buf, 4)
            name_start = fields[app.h('Name')][0]
            for new_name in ('', 'X', '奇偶长度ABC', '初毕业太刀带魔法弓箭1234567'):
                out, new_eb = app.realign_rsz(buf, 4, eb, {name_start: new_name})
                self.assertEqual(out[new_eb:], b'TAIL_164_BYTES!')
                parsed_eb, f2 = app.obj(out, 4)
                self.assertEqual(parsed_eb, new_eb)
                self.assertEqual(app.read_rsz_str(out, f2[app.h('Name')]), new_name)
                ver_off, ver_len = app.field_payload(out, f2[app.h('_Ver')][0], 9)
                self.assertEqual(ver_off % 8, 0)
                self.assertEqual(struct.unpack_from('<Q', out, ver_off)[0], 0x0102030405060708)
                pt_off, pt_len = app.field_payload(out, f2[app.h('Point')][0], 16)
                self.assertEqual(pt_off % 16, 0)
                self.assertEqual(app.mandrake_decode(out, pt_off), 777)

    def test_sanitize_outer_weapons_14(self):
        vals = [-1] * 14
        vals[0] = 0       # valid GS
        vals[3] = 42      # valid Tachi in gear
        vals[5] = 777     # invalid/DLC weapon ID
        vals[13] = 70     # 70 missing in lightbowgun (cat=13, v=13)
        buf = bytearray(b'\x00' * 8 + struct.pack('<4I14h', 5, 2, 14, 0, *vals))
        out, cleared = app.sanitize_outer_weapons_14(bytes(buf), (0, len(buf), 4294967295), app.gear)
        self.assertEqual(cleared, 2)
        self.assertEqual(out[0], 0)
        self.assertEqual(out[3], 42)
        self.assertEqual(out[5], -1)
        self.assertEqual(out[13], -1)

    def test_sanitize_appearance_equip_index(self):
        idxs = (0, 73, 3, 42, 25, 74, 0, 0, 0, 0, 0, 0, 0, 0, 0)  # class 0 wid 73 is invalid, class 3 wid 42 is valid
        san = app.sanitize_appearance_equip_index(idxs, app.gear)
        self.assertEqual(san, (0, -1, 3, 42, 25, 74, 0, 0, 0, 0, 0, 0, 0, 0, 0))
        bad_wt = (99, 1, -1, 5, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
        self.assertEqual(app.sanitize_appearance_equip_index(bad_wt, app.gear)[:4], (99, -1, -1, -1))

    def _build_outer_armor_5parts(self, pairs):
        out = bytearray()
        arr_start = len(out)
        out.extend(struct.pack('<2I4I', 0xe4e90083, 4294967295, 17, 0, 5, 0))
        for ser, gen in pairs:
            out.extend(struct.pack('<2I', 2, 0x11111111))
            out.extend(struct.pack('<2I', 0xa56fd06b, 7))
            out.extend(struct.pack('<Ii', 4, ser))
            out.extend(struct.pack('<2I', 0x99affde8, 7))
            out.extend(struct.pack('<Ii', 4, gen))
        return bytes(out), {0xe4e90083: (arr_start, len(out), 4294967295)}

    def test_sanitize_outer_armor_5parts_mixed_and_oneset(self):
        valid_ser = next(s for cat, s, p in app.gear if cat in (0, 1) and s not in app.ONE_SET_ARMOR_SERIES and all((0, s, pp) in app.gear or (1, s, pp) in app.gear for pp in range(5)))
        # Mixed valid + absent series (239) + invalid gender (2)
        b_mix, d_mix = self._build_outer_armor_5parts([(valid_ser, 0), (239, 0), (valid_ser, 2), (0, -1), (valid_ser, 1)])
        san, clr = app.sanitize_outer_armor_5parts(b_mix, d_mix, app.gear)
        self.assertEqual(san, [(valid_ser, 0), (0, -1), (0, -1), (0, -1), (valid_ser, 1)])
        self.assertEqual(clr, {1, 2})

        # Complete OneSet (207) -> preserved
        b_full, d_full = self._build_outer_armor_5parts([(207, 0)] * 5)
        san_f, clr_f = app.sanitize_outer_armor_5parts(b_full, d_full, app.gear)
        self.assertEqual(san_f, [(207, 0)] * 5)
        self.assertEqual(clr_f, set())

        # Partial / mismatched OneSet -> atomically cleared
        for broken in (
            [(207, 0), (207, 0), (207, 0), (valid_ser, 0), (valid_ser, 0)],
            [(207, 0), (207, 1), (207, 0), (207, 0), (207, 0)],
            [(207, 0), (0, -1), (207, 0), (207, 0), (207, 0)],
        ):
            b_brk, d_brk = self._build_outer_armor_5parts(broken)
            san_b, clr_b = app.sanitize_outer_armor_5parts(b_brk, d_brk, app.gear)
            self.assertEqual(san_b, [(0, -1)] * 5)
            self.assertEqual(clr_b, {0, 1, 2, 3, 4})

    def test_truncated_oneset_rejected(self):
        buf, fields = self._build_outer_armor_5parts([(207, 0)] * 4)
        buf = buf[:16] + struct.pack('<I', 4) + buf[20:]
        with self.assertRaisesRegex(ValueError, '部位数异常'):
            app.sanitize_outer_armor_5parts(buf, fields, app.gear)

    def test_clear_pigment_apply_bits(self):
        # Build _ArmorPigment with _IsApplyA and _IsApplyB bitsets
        buf = bytearray()
        pig_d = {}
        for fn, init_byte in (('_IsApplyA', 0b11111), ('_IsApplyB', 0b10101)):
            s = len(buf)
            buf.extend(struct.pack('<2I2I', app.h(fn), 17, 2, 0x22222222))
            buf.extend(struct.pack('<2I4I', 0x861ab707, 4294967295, 8, 4, 1, 0))
            buf.extend(struct.pack('<I', init_byte))
            buf.extend(struct.pack('<3I', 0xb8190ec9, 7, 4) + struct.pack('<I', 5))
            pig_d[app.h(fn)] = (s, len(buf), 17)
        q = bytearray(buf)
        def put(i, v): q[i:i+len(v)] = v
        app.clear_pigment_apply_bits(q, pig_d, {1, 2, 4}, put)
        off_a, _, _ = app.read_bitset(q, pig_d, '_IsApplyA')
        off_b, _, _ = app.read_bitset(q, pig_d, '_IsApplyB')
        self.assertEqual(q[off_a] & 0b11111, 0b01001)
        self.assertEqual(q[off_b] & 0b11111, 0b00001)

    def test_clear_charm_equipped(self):
        def build(main_id, sub_id):
            ce = struct.pack('<2I', 2, 0x33333333)
            ce += struct.pack('<2IIi', app.h('MainCharm'), 7, 4, main_id)
            ce += struct.pack('<2IIi', app.h('SubCharm'), 7, 4, sub_id)
            buf = bytearray(struct.pack('<2I', app.h('_CharmEquipped'), 17) + ce)
            return buf, {app.h('_CharmEquipped'): (0, len(buf), 17)}

        q_clean, d_clean = build(-1, -1)
        writes = []
        self.assertFalse(app.clear_charm_equipped(q_clean, d_clean, lambda i, v: writes.append((i, v))))
        self.assertEqual(writes, [])

        q_dirty, d_dirty = build(4, 29)
        self.assertTrue(app.clear_charm_equipped(q_dirty, d_dirty, lambda i, v: q_dirty.__setitem__(slice(i, i + len(v)), v)))
        self.assertFalse(app.clear_charm_equipped(q_dirty, d_dirty, lambda i, v: writes.append((i, v))))
        self.assertEqual(writes, [])
        ce = app.obj(bytes(q_dirty), 8)[1]
        self.assertEqual(struct.unpack_from('<i', q_dirty, ce[app.h('MainCharm')][0] + 12)[0], -1)
        self.assertEqual(struct.unpack_from('<i', q_dirty, ce[app.h('SubCharm')][0] + 12)[0], -1)


class HealingAndStartupTests(unittest.TestCase):
    @staticmethod
    def _w(*vals):
        return struct.pack('<' + 'I' * len(vals), *vals)

    @classmethod
    def _obj(cls, *fields):
        return cls._w(len(fields), 0) + b''.join(fields)

    @classmethod
    def _nested(cls, name_or_hash, *fields):
        kh = name_or_hash if isinstance(name_or_hash, int) else app.h(name_or_hash)
        return cls._w(kh, 17) + cls._obj(*fields)

    @classmethod
    def _arr(cls, name_or_hash, kind, size, count, data):
        kh = name_or_hash if isinstance(name_or_hash, int) else app.h(name_or_hash)
        return cls._w(kh, 0xffffffff, kind, size, count, 0) + data

    @classmethod
    def _bitset(cls, name_or_hash, set_bits, max_elem):
        words_cnt = (max_elem + 31) // 32
        raw = bytearray(words_cnt * 4)
        for bit in set_bits:
            app.am.set_bit(raw, bit)
        return cls._nested(
            name_or_hash,
            cls._arr(0x861ab707, 8, 4, words_cnt, bytes(raw)),
            cls._w(0xb8190ec9, 7, 4, max_elem),
        )

    @classmethod
    def _rstr(cls, name, text):
        raw = text.encode('utf-16le')
        pad = (-len(raw)) & 3
        return cls._w(app.h(name), 15, len(text)) + raw + bytes(pad)

    @classmethod
    def _outer_armor_struct(cls, name_or_hash, parts):
        elems = b''.join(
            cls._obj(
                struct.pack('<2IIi', 0xa56fd06b, 7, 4, ser),
                struct.pack('<2IIi', 0x99affde8, 7, 4, gen),
            )
            for ser, gen in parts
        )
        return cls._nested(name_or_hash, cls._arr(0xe4e90083, 17, 0, len(parts), elems))

    @classmethod
    def _pigment(cls, apply_a=(), apply_b=()):
        return cls._nested(
            '_ArmorPigment',
            cls._arr('ColorA', 7, 4, 5, bytes(20)),
            cls._arr('ColorB', 7, 4, 5, bytes(20)),
            cls._bitset('_IsApplyA', apply_a, 5),
            cls._bitset('_IsApplyB', apply_b, 5),
        )

    @classmethod
    def _app_preset(cls, name, is_empty, eidx, parts, vis_val, apply_a=(), charm=(-1, -1)):
        mp = cls._nested(
            '_MysetParam',
            cls._rstr('MysetName', name),
            struct.pack('<2IIH2x', app.h('IsEmpty'), 2, 2, is_empty),
            cls._nested('_EquipIndex', cls._arr('Index', 7, 4, 15, struct.pack('<15i', *eidx))),
        )
        ce = cls._nested(
            '_CharmEquipped',
            struct.pack('<2IIi', app.h('MainCharm'), 7, 4, charm[0]),
            struct.pack('<2IIi', app.h('SubCharm'), 7, 4, charm[1]),
        )
        return cls._obj(
            mp,
            ce,
            cls._outer_armor_struct(0xfb56d596, parts),
            cls._pigment(apply_a, ()),
            cls._w(app.h('_EquipVisible'), 7, 4, vis_val),
        )

    @classmethod
    def _equip_slot(cls, cat, kind=0, wid=0):
        vals = [
            ('Category_Gender', cat), ('FreeVal0', kind), ('FreeVal1', wid),
            ('FreeVal2', 0), ('FreeVal3', -1), ('FreeVal4', 0), ('FreeVal5', 0),
            ('EntryNum', int(cat != 141)), ('BonusByCreating', 0),
            ('BonusByGrinding', 0), ('GrindingNum', 0),
        ]
        return cls._obj(
            *(cls._w(app.h(k), 7, 4, v & 0xffffffff) for k, v in vals),
            cls._arr('EquipmentAccessoryIdArray', 5, 2, 3, b'\xff' * 6 + bytes(2)),
            cls._arr('BowgunCustomizeId', 7, 4, 2, bytes(8)),
            cls._arr('EquipmentGemIndex', 5, 2, 15, bytes(32)),
        )

    @classmethod
    def _build_save(
        cls,
        *,
        beta=False,
        oa_bits=(),
        ow_bits=None,
        charm=(-1, -1),
        presets=(),
        cur_armor=((0, -1),) * 5,
        cur_vis=0x1111,
        main_weapon=False,
    ):
        ow_bits = ow_bits or {}
        count = 10000 if beta else 2400
        empty = cls._obj(*(cls._w(app.h(k), 7, 4, v) for k, v in
                           [('Category_Gender', 141), ('FreeVal0', 0), ('FreeVal1', 0),
                            ('FreeVal2', 0), ('EntryNum', 0)]))
        head = cls._equip_slot(13, 0, 0) if main_weapon else cls._equip_slot(141)
        eq_box = cls._arr('_EquipBox', 17, 0, count, head + empty * (count - 1))
        oa_flags = cls._bitset('_OuterArmorFlags', oa_bits, 497 * 5 * 2 if beta else 241 * 5 * 2)
        ow_fields = [cls._bitset(fn, ow_bits.get(wt, ()), 256) for wt, fn in enumerate(app.OUTER_WEAPON_FIELDS)]
        ow_param = cls._nested('_OuterWeaponFlagParam', *ow_fields)
        ce = cls._nested(
            '_CharmEquipped',
            struct.pack('<2IIi', app.h('MainCharm'), 7, 4, charm[0]),
            struct.pack('<2IIi', app.h('SubCharm'), 7, 4, charm[1]),
        )
        app_ms = cls._arr('_AppearanceMySet', 17, 0, len(presets), b''.join(presets))
        cur_w = cls._arr('OuterMainWeaponCurrent', 5, 2, 14, struct.pack('<14h', *([-1] * 14)))
        res_w = cls._arr('OuterReserveWeaponCurrent', 5, 2, 14, struct.pack('<14h', *([-1] * 14)))
        worn = ([0] if main_weapon else [-1]) + [-1] * 14
        eq_fields = [
            eq_box,
            cls._arr('_AccessoryBox', 17, 0, 0, b''),
            cls._nested('_EquipIndex', cls._arr('Index', 7, 4, 15, struct.pack('<15i', *worn))),
            oa_flags,
            ow_param,
            ce,
            app_ms,
            cls._outer_armor_struct('_OuterArmorCurrent', cur_armor),
            cur_w,
            res_w,
            cls._pigment(),
            cls._w(app.h('_EquipVisible'), 7, 4, cur_vis),
        ]
        equip = cls._nested('_Equip', *eq_fields)
        flags = cls._w(app.h('_MissionClearFlag'), 17, 2, 0x1ca59446,
                       0x861ab707, 0xffffffff, 8, 4, 47, 0) + bytes(188) + cls._w(0xb8190ec9, 7, 4, 1504)
        return bytes(4) + cls._obj(equip, cls._nested('_Item', cls._arr('_BoxItem', 17, 0, 0, b'')),
                                   cls._nested('_Mission', flags)) + b'tail'

    def test_in_place_cleanup_misaligned_armor_weapon_and_charm(self):
        # Beta has:
        # - Valid LR/HR male armor bit (series 1, part 0) -> bit 5
        # - Valid Beta MR armor bit (series 383, part 0) -> bit 383*5 = 1915
        # - Legacy misaligned Retail B-type bits that landed in series 241..481 (e.g. series 241->1205, 400->2000)
        # - Invalid GS outer weapon bit 73 + valid GS bit 0
        # - Legacy dirty _CharmEquipped (-1, 29) and preset charm (4, -1)
        sid = 76561197960265728 + 123
        src = self._build_save(beta=False, main_weapon=True)
        beta_preset = self._app_preset(
            'BetaSlot0', 0, [-1] * 15, [(0, -1)] * 5, 0xaaaa, charm=(4, -1)
        )
        beta = self._build_save(
            beta=True,
            oa_bits=(5, 1915, 1205, 2000),
            ow_bits={0: (0, 73)},
            charm=(-1, 29),
            presets=[beta_preset],
        )
        for wear, sync_all in ((False, False), (True, False), (True, True)):
            with self.subTest(wear=wear, sync_all=sync_all):
                end, role = app.obj(beta, 4)
                raw, stats, recs, skips, missing = app.merge(
                    src, app.obj(src, 4)[1], beta, role, sid, end, wear=wear, sync_all=sync_all
                )
                self.assertIsNotNone(raw)
                self.assertEqual(skips['outer_armor_cleaned'], 2)
                self.assertEqual(skips['outer_weapon_cleaned'], 1)
                self.assertEqual(skips['charm_cleaned'], 2)

                out = app.sc.unpack_save(raw, sid)
                end2, role2 = app.obj(out, 4)
                eq2 = app.sub(out, role2, '_Equip')
                off_a, ln_a, mx_a = app.read_bitset(out, eq2, '_OuterArmorFlags')
                self.assertEqual(app.am.bits_of(out[off_a:off_a + ln_a], mx_a), {5, 1915})
                owf2 = app.sub(out, eq2, '_OuterWeaponFlagParam')
                off_w, ln_w, mx_w = app.read_bitset(out, owf2, '_LongSword')
                self.assertEqual(app.am.bits_of(out[off_w:off_w + ln_w], mx_w), {0})

                ce2 = app.sub(out, eq2, '_CharmEquipped')
                self.assertEqual(struct.unpack_from('<i', out, ce2[app.h('MainCharm')][0] + 12)[0], -1)
                self.assertEqual(struct.unpack_from('<i', out, ce2[app.h('SubCharm')][0] + 12)[0], -1)
                for _, _, _, el in app.iter_obj_array(out, eq2, app.h('_AppearanceMySet')):
                    mce = app.sub(out, el, '_CharmEquipped')
                    self.assertEqual(struct.unpack_from('<i', out, mce[app.h('MainCharm')][0] + 12)[0], -1)
                    self.assertEqual(struct.unpack_from('<i', out, mce[app.h('SubCharm')][0] + 12)[0], -1)

                # 2nd pass must be strictly idempotent.
                raw2, *_ = app.merge(src, app.obj(src, 4)[1], out, role2, sid, end2, wear=wear, sync_all=sync_all)
                self.assertIsNone(raw2)

    def test_appearance_myset_preserves_beta_visible_when_all_armor_cleared(self):
        # Retail preset has broken OneSet (series 207) + valid GS outer weapon (0, 0) + Retail _EquipVisible=0xdead
        # Because all armor was cleared while a valid weapon survived, the preset is copied
        # with _EquipVisible preserved from Beta (0xbeef), and 2nd pass is idempotent.
        sid = 76561197960265728 + 123
        valid_ser = next(s for cat, s, p in app.gear if cat in (0, 1) and s not in app.ONE_SET_ARMOR_SERIES)
        broken_oneset = [(207, 0), (207, 0), (207, 0), (valid_ser, 0), (valid_ser, 0)]
        r_eidx = [0, 0, -1, -1] + [0] * 11  # valid main outer GS id=0
        retail_preset = self._app_preset(
            'BrokenOneSetWithWeapon', 0, r_eidx, broken_oneset, 0xdead, apply_a=(0, 1), charm=(5, 6)
        )
        beta_free = self._app_preset(
            '', 1, [-1] * 15, [(0, -1)] * 5, 0xbeef, charm=(4, -1)
        )
        src = self._build_save(beta=False, presets=[retail_preset])
        beta = self._build_save(beta=True, presets=[beta_free])

        end, role = app.obj(beta, 4)
        raw, stats, recs, skips, missing = app.merge(src, app.obj(src, 4)[1], beta, role, sid, end)
        self.assertIsNotNone(raw)
        self.assertEqual(skips['appearance_myset'], 1)

        out = app.sc.unpack_save(raw, sid)
        end2, role2 = app.obj(out, 4)
        eq2 = app.sub(out, role2, '_Equip')
        presets = list(app.iter_obj_array(out, eq2, app.h('_AppearanceMySet')))
        _, _, _, el = presets[0]
        self.assertEqual(struct.unpack_from('<I', out, el[app.h('_EquipVisible')][0] + 12)[0], 0xbeef)
        mce = app.sub(out, el, '_CharmEquipped')
        self.assertEqual(struct.unpack_from('<i', out, mce[app.h('MainCharm')][0] + 12)[0], -1)
        self.assertEqual(struct.unpack_from('<i', out, mce[app.h('SubCharm')][0] + 12)[0], -1)

        raw2, *_ = app.merge(src, app.obj(src, 4)[1], out, role2, sid, end2)
        self.assertIsNone(raw2)

    def test_start_cmd_missing_runtime_warning(self):
        start_cmd = Path(__file__).resolve().parent / 'Start.cmd'
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / 'Start.cmd'
            shutil.copyfile(start_cmd, dst)
            proc = subprocess.run(
                ['cmd.exe', '/c', str(dst)],
                cwd=tmp,
                input=b'\r\n',
                capture_output=True,
                timeout=10,
            )
        self.assertEqual(proc.returncode, 1)
        out_text = proc.stdout.decode('utf-8', errors='replace')
        self.assertIn('找不到内置运行环境', out_text)
        self.assertIn('Source code', out_text)


class PathGuardAndManualLocateTests(unittest.TestCase):
    @staticmethod
    def _make_junction(link_path, target_path):
        subprocess.run(
            ['cmd.exe', '/c', 'mklink', '/J', str(link_path), str(target_path)],
            check=True,
            capture_output=True,
        )

    def test_checked_path_reports_junction_and_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            real = base / 'RealDir'
            (real / 'child').mkdir(parents=True)
            junc = base / 'JuncDir'
            self._make_junction(junc, real)
            try:
                with self.assertRaises(ValueError) as ctx:
                    app.checked_path(junc / 'child' / 'file.bin')
                msg = str(ctx.exception)
                self.assertIn(str(junc), msg)
                self.assertIn(str(real), msg)
                self.assertNotIn('\\\\?\\', msg)
            finally:
                if junc.exists() or junc.is_symlink():
                    os.rmdir(junc)

    def test_resolve_dir_root_follows_junction_and_preserves_inner_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            real = base / 'RealSteam'
            real.mkdir()
            junc = base / 'JuncSteam'
            self._make_junction(junc, real)
            inner_target = base / 'InnerTarget'
            inner_target.mkdir()
            inner_junc = real / 'InnerJunc'
            try:
                buf = StringIO()
                with redirect_stdout(buf):
                    self.assertEqual(app.resolve_dir_root(real, 'Steam 目录'), real.resolve())
                self.assertEqual(buf.getvalue(), '')

                buf2 = StringIO()
                with redirect_stdout(buf2):
                    resolved = app.resolve_dir_root(junc, 'Steam 目录')
                self.assertEqual(resolved, real.resolve())
                self.assertIn('已自动使用实际目录', buf2.getvalue())
                self.assertEqual(app.checked_path(resolved), resolved)

                self._make_junction(inner_junc, inner_target)
                with self.assertRaises(ValueError) as ctx_inner:
                    app.checked_path(inner_junc / '3065170')
                self.assertIn(str(inner_junc), str(ctx_inner.exception))

                os.rmdir(real / 'InnerJunc')
                inner_junc = None
                shutil.rmtree(real)
                with self.assertRaisesRegex(ValueError, '无法解析'):
                    app.resolve_dir_root(junc, 'Steam 目录')
            finally:
                if inner_junc is not None and inner_junc.exists():
                    os.rmdir(inner_junc)
                if junc.is_junction() or junc.is_symlink():
                    os.rmdir(junc)

    def test_locate_steam_dir_and_find_users(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            steam_real = base / 'MovedSteam'
            ud = steam_real / 'userdata'
            acc = ud / '897182920'
            beta_dir = acc / '3065170' / 'remote' / 'win64_save'
            ret_dir = acc / '2246340' / 'remote' / 'win64_save'
            beta_dir.mkdir(parents=True)
            ret_dir.mkdir(parents=True)
            beta_file = beta_dir / 'SS4_data002Slot.bin'
            beta_file.write_bytes(b'DSSSdummy')

            # Second account with only Retail (no Beta save)
            acc2 = ud / '123456789'
            (acc2 / '2246340' / 'remote' / 'win64_save').mkdir(parents=True)

            steam_junc = base / 'SteamJunc'
            self._make_junction(steam_junc, steam_real)
            backups = base / 'Backups'
            backups.mkdir()
            try:
                for raw_in, expect_user in (
                    (str(steam_real), None),
                    (str(steam_junc), None),
                    (str(ud), None),
                    (str(acc), ud / '897182920'),
                    (str(acc / '3065170'), ud / '897182920'),
                    (str(beta_dir), ud / '897182920'),
                    (f'"{beta_file}"', ud / '897182920'),
                ):
                    with redirect_stdout(StringIO()):
                        got_ud, got_only = app.locate_steam_dir(raw_in)
                    self.assertEqual(got_ud, ud.resolve())
                    self.assertEqual(got_only, expect_user)

                for act in ('1', '4'):
                    found = app.find_users(ud, act, backups)
                    self.assertEqual(found, [('897182920', acc)])
                found_all = app.find_users(ud, '3', backups)
                self.assertEqual([u[0] for u in found_all], ['123456789', '897182920'])
                found_only = app.find_users(ud, '3', backups, only_user=acc)
                self.assertEqual(found_only, [('897182920', acc)])

                for bad_in in ('', str(base / 'NonExistent'), str(base)):
                    with self.assertRaises(ValueError):
                        app.locate_steam_dir(bad_in)
            finally:
                if steam_junc.is_junction() or steam_junc.is_symlink():
                    os.rmdir(steam_junc)
