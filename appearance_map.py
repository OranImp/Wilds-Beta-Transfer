"""外观（重ね着）解锁位索引换算。GNU GPL-3.0（见 LICENSE）。

位索引公式：
    index = gender * (SERIES.MAX * 5) + series * 5 + part

正式版 SERIES.MAX = 241（B 型从 1205 开始），Beta = 497（B 型从 2485 开始）。
跨版本直接复制位图会让 B 型落进对方未实现的区间，因此合并前必须重映射。

本模块是纯函数、无 I/O，便于在 transfer.py 主流程与单元测试中复用。
"""
PARTS = 5


def split(index, series_max):
    """把位索引拆成 (gender, series, part)。"""
    gender, rem = divmod(index, series_max * PARTS)
    series, part = divmod(rem, PARTS)
    return gender, series, part


def join(gender, series, part, series_max):
    """把 (gender, series, part) 拼回位索引。"""
    return gender * series_max * PARTS + series * PARTS + part


def remap(index, src_max, dst_max):
    """把来源布局的位索引换算到目标布局。"""
    gender, series, part = split(index, src_max)
    return join(gender, series, part, dst_max)


def remap_bits(bits, src_max, dst_max, limit):
    """批量换算并丢弃越界结果（limit 通常是 _MaxElement）。"""
    return {j for j in (remap(i, src_max, dst_max) for i in bits) if 0 <= j < limit}


def bits_of(data, max_element):
    """从位图字节解出置位索引集合。"""
    return {i for i in range(max_element) if data[i // 8] >> (i % 8) & 1}


def set_bit(bitmap, index):
    """在 bytearray 位图上置位（越界抛 IndexError）。"""
    bitmap[index // 8] |= 1 << (index % 8)
