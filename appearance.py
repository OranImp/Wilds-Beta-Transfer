#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""外观（重ね着）解锁位表工具 — GNU GPL-3.0

两种用法：
  1) 从正式版角色合并已解锁位：
       python appearance.py --from "Steam/userdata/<id>/2246340/remote/win64_save/data001Slot.bin"
  2) 按区间直接置位（Beta 位表容量通常大于正式版）：
       python appearance.py --range 0-4999

默认 dry-run 只打印统计；加 --apply 才会写回 Beta 存档。
写入前自动备份到 %LOCALAPPDATA%\\WildsBetaTransfer\\Backups\\<SteamID>\\<时间>_appearance。
"""
import argparse
import datetime
import os
import re
import struct
import sys
from pathlib import Path

base = Path(__file__).resolve().parent
if str(base) not in sys.path:
    sys.path.insert(0, str(base))
import save_codec as sc

BETA_APPID = '3065170'
RETAIL_APPID = '2246340'
BETA_SLOTS = ('SS4_data002Slot.bin', 'SS4_data003Slot.bin', 'SS4_data004Slot.bin')


def u(b, i):
    return struct.unpack_from('<I', b, i)[0]


def h(n):
    return sc.murmur3_32(n.encode())


def obj(b, i, depth=0):
    n = u(b, i)
    i += 8
    fields = {}
    for _ in range(n):
        k = u(b, i)
        t = u(b, i + 4)
        start = i
        i += 8
        i = skip(b, i, t)
        if depth == 0:
            fields[k] = (start, i, t)
    return i, fields


def skip(b, i, t):
    if t == 17:
        return obj(b, i, 1)[0]
    if t == 4294967295:
        et, es, n, _ = struct.unpack_from('<4I', b, i)
        i += 16
        if et in (17, 15):
            if u(b, i) == 0xffeeffee:
                i += 4 + 4 * n
            for _ in range(n):
                i = skip(b, i, et)
        else:
            if es in (8, 16):
                i = (i + es - 1) & -es
            i += es * n
    else:
        size = u(b, i)
        i += 4
        if t == 15:
            size *= 2
        elif size in (8, 16):
            i = (i + size - 1) & -size
        i += size
    return (i + 3) & -4


def steam_path():
    import winreg
    return Path(winreg.QueryValueEx(winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                                   r'Software\Valve\Steam'), 'SteamPath')[0])


def users(root):
    return sorted(p.name for p in (root / 'userdata').iterdir() if p.is_dir())


def load_role(path):
    """返回 (plain, role_fields, steamid64)。自动识别正式版/ Beta 角色文件。"""
    raw = Path(path).read_bytes()
    # SteamID 从 win64_save 路径里的 userdata/<id> 推断；否则尝试常见值失败即报错
    sid = int(re.search(r'userdata[\\/](\d+)', str(path)).group(1)) + 76561197960265728
    p = sc.unpack_save(raw, sid)
    if u(p, 4) == 211:
        _, d = obj(p, 4)
        return p, d, sid
    if u(p, 28) == 3:
        i = 36
        for _ in range(3):
            end, d = obj(p, i)
            if u(p, d[h('Active')][0] + 12):
                return p, d, sid
            i = end
    raise SystemExit('无法识别的角色文件')


def flags_field(p, d):
    eq = d[h('_Equip')][0]
    _, sf = obj(p, eq + 8)
    fs = sf[h('_OuterArmorFlags')][0]
    _, sub = obj(p, fs + 8)
    vf = sub[h('_Value')][0]
    et, es, cnt, _ = struct.unpack_from('<4I', p, vf + 8)
    return vf + 24, es * cnt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--beta', help='Beta 角色存档路径（默认自动查找）')
    ap.add_argument('--from', dest='src', help='来源角色存档（正式版或另一份 Beta）')
    ap.add_argument('--range', help='置位区间，如 0-4999')
    ap.add_argument('--apply', action='store_true', help='写回（默认 dry-run）')
    a = ap.parse_args()

    if not a.beta:
        root = steam_path()
        found = None
        for user in users(root):
            for name in BETA_SLOTS:
                f = root / 'userdata' / user / BETA_APPID / 'remote' / 'win64_save' / name
                if f.exists():
                    found = f
                    break
            if found:
                break
        if not found:
            raise SystemExit('未找到 Beta 存档，请用 --beta 指定')
        a.beta = str(found)
    a.beta = Path(a.beta)

    pb, db, sid = load_role(a.beta)
    off_b, len_b = flags_field(pb, db)
    cap = len_b * 8
    before = sum(bin(x).count('1') for x in pb[off_b:off_b + len_b])
    print(f'Beta 位表容量 {cap} 位，当前已解锁 {before} 位')

    q = bytearray(pb)
    added = 0
    if a.src:
        pa, da, _ = load_role(a.src)
        off_a, len_a = flags_field(pa, da)
        if len_a % 4 or len_b % 4:
            raise SystemExit('位表不是 4 字节对齐')
        n = min(len_a, len_b)
        for i in range(n):
            new = pa[off_a + i] | q[off_b + i]
            added += bin(new ^ q[off_b + i]).count('1')
            q[off_b + i] = new
        overflow = sum(bin(x).count('1') for x in pa[off_a + n:off_a + len_a])
        print(f'来源位表 {len_a * 8} 位，合并 {n} 字节，新增 {added} 位'
              + (f'，来源超出 Beta 容量 {overflow} 位（已忽略）' if overflow else ''))
    if a.range:
        lo, hi = (int(x) for x in a.range.split('-'))
        if hi >= cap:
            raise SystemExit(f'区间越界：{hi} >= {cap}')
        for bit in range(lo, hi + 1):
            idx, mask = off_b + bit // 8, 1 << (bit % 8)
            if not q[idx] & mask:
                q[idx] |= mask
                added += 1
        print(f'区间 {lo}-{hi} 置位完成')

    print(f'新增 {added} 位，总计 {before} -> {sum(bin(x).count("1") for x in q[off_b:off_b + len_b])}')

    raw = sc.pack_save(bytes(q), sid)
    sc.unpack_save(raw, sid)
    print(f'重打包 {len(raw)} 字节，解包校验通过')

    if not a.apply:
        print('dry-run 结束，未写入。加 --apply 写回。')
        return
    stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    bk = Path(os.environ['LOCALAPPDATA']) / 'WildsBetaTransfer' / 'Backups' / str(
        sid - 76561197960265728) / f'{stamp}_appearance'
    bk.mkdir(parents=True, exist_ok=True)
    (bk / a.beta.name).write_bytes(a.beta.read_bytes())
    tmp = a.beta.with_suffix('.tmp')
    tmp.write_bytes(raw)
    os.replace(tmp, a.beta)
    sc.unpack_save(a.beta.read_bytes(), sid)
    print(f'已写入 {a.beta}')
    print(f'写前备份 {bk}')


if __name__ == '__main__':
    main()
