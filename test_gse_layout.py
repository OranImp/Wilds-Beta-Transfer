"""GSE 模拟层布局与双身份适配测试。

Run with python -m unittest on Windows. 不读写真实存档、不依赖本机 Steam。
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import transfer as app


def make_beta(root, slots=(2, 3, 4)):
    """在 root/3065170/remote/win64_save 下造 Beta 存档占位文件。"""
    d = Path(root) / '3065170' / 'remote' / 'win64_save'
    d.mkdir(parents=True, exist_ok=True)
    (d / 'SS4_data00-1.bin').write_bytes(b'DSSS' + b'\0' * 16)
    for j in slots:
        (d / f'SS4_data00{j}Slot.bin').write_bytes(b'DSSS' + b'\0' * 16)
    return d


def make_retail(root, name='data001Slot.bin'):
    d = Path(root) / '2246340' / 'remote' / 'win64_save'
    d.mkdir(parents=True, exist_ok=True)
    (d / 'data00-1.bin').write_bytes(b'DSSS' + b'\0' * 16)
    (d / name).write_bytes(b'DSSS' + b'\0' * 16)
    return d


class GseLayoutTests(unittest.TestCase):
    def test_gse_layout_detects_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'GSE Saves'
            make_beta(root)
            self.assertTrue(app.gse_layout(root))

    def test_gse_layout_rejects_steam_userdata(self):
        with tempfile.TemporaryDirectory() as tmp:
            user = Path(tmp) / 'userdata' / '12345'
            make_beta(user)
            self.assertFalse(app.gse_layout(user))

    def test_gse_layout_rejects_none(self):
        self.assertFalse(app.gse_layout(None))

    def test_gse_layout_requires_appid_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'GSE Saves'
            root.mkdir()
            self.assertFalse(app.gse_layout(root))

    def test_beta_save_dir_gse(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'GSE Saves'
            make_beta(root)
            got = app.beta_save_dir(root)
            self.assertEqual(got.name, 'win64_save')
            self.assertEqual(got.parent.parent.name, '3065170')

    def test_beta_save_dir_steam(self):
        with tempfile.TemporaryDirectory() as tmp:
            user = Path(tmp) / 'userdata' / '12345'
            make_beta(user)
            got = app.beta_save_dir(user)
            self.assertEqual(got, user / '3065170' / 'remote' / 'win64_save')

    def test_retail_save_dir_prefers_local_appid(self):
        """GSE 根下若有 2246340，应直接使用。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'GSE Saves'
            make_beta(root)
            make_retail(root)
            got = app.retail_save_dir(root)
            self.assertEqual(got.parent.parent.name, '2246340')

    def test_retail_save_dir_falls_back_to_steam(self):
        """GSE 根下没有 2246340 时，回落到 Steam userdata。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'GSE Saves'
            make_beta(root)
            steam = Path(tmp) / 'Steam'
            retail = make_retail(steam / 'userdata' / '123456789')
            with patch.object(app, 'steam_install_dirs', return_value=[steam]):
                got = app.retail_save_dir(root)
            self.assertEqual(got, retail)


class FindGseUsersTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / 'GSE Saves'
        self.backups = self.tmp / 'Backups'

    def tearDown(self):
        self._tmp.cleanup()

    def test_returns_gse_user_when_beta_present(self):
        make_beta(self.root)
        with patch.object(app, 'gse_save_root', return_value=self.root):
            users = app.find_gse_users('1', self.backups)
        self.assertEqual(len(users), 1)
        self.assertEqual(users[0][0], 'gse')
        self.assertEqual(users[0][1], self.root)

    def test_empty_without_beta_slots(self):
        make_beta(self.root, slots=())
        with patch.object(app, 'gse_save_root', return_value=self.root):
            self.assertEqual(app.find_gse_users('1', self.backups), [])

    def test_empty_without_gse_root(self):
        with patch.object(app, 'gse_save_root', return_value=None):
            self.assertEqual(app.find_gse_users('1', self.backups), [])

    def test_restore_action_needs_backup(self):
        make_beta(self.root)
        with patch.object(app, 'gse_save_root', return_value=self.root):
            self.assertEqual(app.find_gse_users('2', self.backups), [])
            (self.backups / 'gse' / '20260101_000000_000000').mkdir(parents=True)
            (self.backups / 'gse' / '20260101_000000_000000' / 'info.json').write_text('{}')
            self.assertEqual(len(app.find_gse_users('2', self.backups)), 1)


class IdentityTests(unittest.TestCase):
    def test_identity_candidates_includes_gse_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'GSE Saves'
            make_beta(root)
            settings = root / 'settings'
            settings.mkdir()
            (settings / 'configs.user.ini').write_text(
                '[user::general]\naccount_name=gse orca\n'
                'account_steamid=765611979612345678\n', encoding='utf8')
            with patch.object(app, 'steam_install_dirs', return_value=[]):
                got = app.identity_candidates(root)
            self.assertIn(765611979612345678, got)

    def test_identity_candidates_includes_steam_accounts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'GSE Saves'
            make_beta(root)
            steam = Path(tmp) / 'Steam'
            (steam / 'userdata' / '123456789').mkdir(parents=True)
            with patch.object(app, 'steam_install_dirs', return_value=[steam]):
                got = app.identity_candidates(root)
            self.assertIn(123456789 + 76561197960265728, got)

    def test_identity_candidates_deduplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'GSE Saves'
            make_beta(root)
            steam = Path(tmp) / 'Steam'
            (steam / 'userdata' / '123456789').mkdir(parents=True)
            with patch.object(app, 'steam_install_dirs', return_value=[steam, steam]):
                got = app.identity_candidates(root)
            self.assertEqual(len(got), len(set(got)))

    def test_resolve_steamid_picks_working_key(self):
        """试解反推应跳过错误候选，返回能通过校验的那个。"""
        calls = []

        def fake_unpack(raw, sid):
            calls.append(sid)
            if sid == 222:
                return b'ok'
            raise RuntimeError('ChecksumError')

        with patch.object(app.sc, 'unpack_save', side_effect=fake_unpack):
            got = app.resolve_steamid([b'DSSS' + b'\0' * 32], [111, 222, 333])
        self.assertEqual(got, 222)
        self.assertEqual(calls, [111, 222])

    def test_resolve_steamid_returns_none_when_all_fail(self):
        with patch.object(app.sc, 'unpack_save', side_effect=RuntimeError('bad')):
            self.assertIsNone(app.resolve_steamid([b'DSSS' + b'\0' * 32], [1, 2]))

    def test_resolve_steamid_skips_duplicate_candidates(self):
        calls = []

        def fake_unpack(raw, sid):
            calls.append(sid)
            raise RuntimeError('bad')

        with patch.object(app.sc, 'unpack_save', side_effect=fake_unpack):
            app.resolve_steamid([b'DSSS' + b'\0' * 32], [7, 7, 7])
        self.assertEqual(calls, [7])

    def test_resolve_steamid_ignores_non_dsss_samples(self):
        """没有 DSSS 头时直接报错，不做无谓尝试。"""
        with self.assertRaisesRegex(ValueError, '判定账号'):
            app.resolve_steamid([b'XXXX', b'\0\0\0\0'], [1])


class SnapshotTests(unittest.TestCase):
    def test_snapshot_tolerates_missing_dir(self):
        """Retail 目录不存在时不应崩溃，只返回 Beta 文件。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            beta = make_beta(root)
            missing = root / '2246340' / 'remote' / 'win64_save'
            files = app.snapshot(missing, beta)
            self.assertTrue(all(k[0] == 'Beta' for k in files))
            self.assertEqual(len(files), 4)

    def test_snapshot_collects_both_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            beta = make_beta(root)
            retail = make_retail(root)
            files = app.snapshot(retail, beta)
            self.assertIn(('Retail', 'data001Slot.bin'), files)
            self.assertIn(('Beta', 'SS4_data002Slot.bin'), files)

    def test_snapshot_ignores_unknown_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            beta = make_beta(root)
            (beta / 'notes.txt').write_text('x')
            (beta / 'SS4_data999Slot.bin.bak').write_text('x')
            files = app.snapshot(None, beta)
            self.assertNotIn(('Beta', 'notes.txt'), files)
            self.assertNotIn(('Beta', 'SS4_data999Slot.bin.bak'), files)


class ValidNameTests(unittest.TestCase):
    def test_retail_names(self):
        for n in ('data00-1.bin', 'data001Slot.bin', 'data003Slot.bin'):
            self.assertTrue(app.valid_name('Retail', n), n)

    def test_beta_names(self):
        for n in ('SS4_data00-1.bin', 'SS4_data002Slot.bin', 'SS4_data004Slot.bin'):
            self.assertTrue(app.valid_name('Beta', n), n)

    def test_cross_version_rejected(self):
        self.assertFalse(app.valid_name('Retail', 'SS4_data002Slot.bin'))
        self.assertFalse(app.valid_name('Beta', 'data001Slot.bin'))


if __name__ == '__main__':
    unittest.main()
