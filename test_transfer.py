"""Run with python -m unittest -v on Windows. No real saves or network required."""
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO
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

    def test_unknown_weapon_or_wrong_part(self):
        for index, category, kind in [(0, 13, 10), (1, 21, 192), (7, 45, 1)]:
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
        with patch('builtins.input', side_effect=inputs), patch.object(app, 'load_core', side_effect=AssertionError):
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

    def test_proxy(self):
        for user_input,expected in [('', ''),('localhost:7777','http://localhost:7777')]:
            with patch('builtins.input',return_value=user_input):
                self.assertEqual(app.ask_proxy(),expected)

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
        with patch.object(app,'ask_source',return_value=(self.r,b'bad')), patch.object(app,'load_core') as mod:
            mod.return_value.unpack_save.side_effect=ValueError()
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
