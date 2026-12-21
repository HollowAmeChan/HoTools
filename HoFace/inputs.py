"""A local preview consumes only data. Shipped examples are synthetic."""
import json
import math
from pathlib import Path
import re
import shutil
import struct

from . import poses


def _demo(root):
    # Short, deliberately constructed expressions, not anyone's recorded motion.
    states = [
        ("唇颊", "小噘嘴", {29:.22, 34:.14, 35:.20}),
        ("唇颊", "强噘嘴", {29:.95, 34:.45, 35:.60, 47:.2, 48:.2}),
        ("唇颊", "噘嘴带撇", {29:.72, 39:.4, 40:.4}),
        ("唇颊", "鼓腮", {19:.9, 29:.25}),
        ("唇颊", "闭口微笑", {37:.64, 38:.64, 20:.15, 21:.15}),
        ("唇颊", "抿唇", {47:.55, 48:.55, 34:.5, 35:.5, 29:.35}),
        ("唇颊", "上下卷唇", {32:.5, 33:.5}),
        ("唇颊", "撇嘴", {39:.75, 40:.75}),
        ("张口", "开口", {24:.85}),
        ("张口", "闭唇咀嚼", {24:.85, 36:.85}),
        ("张口", "开怀大笑", {24:.7, 37:.8, 38:.8, 20:.4, 21:.4}),
        ("张口", "拢口", {24:.34, 28:.76, 29:.27}),
        ("张口", "半伸舌", {24:.89, 51:.55}),
        ("张口", "张口吐舌", {24:.89, 51:1.}),
        ("眼眉", "闭眼", {13:1., 14:1.}),
        ("眼眉", "左眨眼", {13:1., 37:.42}),
        ("眼眉", "右眨眼", {14:1., 38:.42}),
        ("眼眉", "向左看", {11:.85, 10:.85}),
        ("眼眉", "向右看", {9:.85, 12:.85}),
        ("眼眉", "惊讶", {0:.7, 3:.5, 4:.5, 17:.8, 18:.8, 24:.55}),
        ("眼眉", "眉压低", {1:.65, 2:.65}),
        ("眼眉", "笑着闭眼", {13:1., 14:1., 20:.4, 21:.4, 37:.72, 38:.72}),
    ]
    tags = []
    with (root / 'samples.bin').open('wb') as fp:
        for i, (group, label, weights) in enumerate(states):
            f = i * 60 + 30
            tags.append(dict(id='ex%d' % i, group=group, title=label, take='DEMO',
                             frame=f, row=f, ref='patch' if group == '眼眉' else 'oral'))
            for j in range(60):
                v = [0.] * 52
                strength = min(1., (1. - math.cos(math.tau * j / 60)) * .65)
                for k, value in weights.items():
                    v[k] = strength * value
                fp.write(struct.pack('<ii52f', i * 60 + j, 1, *v))
    return [dict(id='DEMO', count=len(states)*60)], tags


def _file(folder, filename, limit):
    p = folder / filename
    if (not p.is_file() or p.resolve().parent != folder or p.is_symlink()
            or not 0 < p.stat().st_size <= limit):
        raise ValueError("本机参考文件缺失或格式异常 " + filename)
    return p


def _load(folder, root, host, meta):
    info = json.loads(_file(folder, 'bank.json', 2 << 20).read_text('utf-8-sig'))
    if tuple(info['keys']) != poses.KEYS:
        raise ValueError("本机参考的 52 个通道与 HoFace 顺序不符")
    total = sum(t['count'] for t in info['takes'])
    src = _file(folder, 'samples.bin', 360000 * 216)
    if src.stat().st_size != total * 216 or not 1 <= len(info['tags']) <= 512:
        raise ValueError("本机输入帧总数或代表状态不符")
    shutil.copyfile(src, root / 'samples.bin')
    meta.update(takes=info['takes'], tags=info['tags'])
    labels = {}
    label_path = folder / 'labels.json'
    if label_path.is_file():
        labels = json.loads(_file(folder, 'labels.json', 16384).read_text('utf-8-sig'))
        if not isinstance(labels, dict) or not all(isinstance(x, str) and len(x) <= 48 for x in labels.values()):
            raise ValueError("联调参考名称无效")
    for stem, default in (('M', '口部参照'), ('H', '本机参照')):
        filename = stem + '.bin'
        if (folder / filename).is_file():
            shutil.copyfile(_file(folder, filename, 128 << 20), root / filename)
            meta['component'][stem] = labels.get(stem, info.get('component', {}).get(stem, default))
    # A known rig can reuse its local texture atlas, never a cached pose.
    return atlas_for(folder, host, info, meta)


def atlas_for(folder, host, info=None, meta=None):
    if folder is None:
        return None
    if info is None:
        info = json.loads(_file(folder, 'bank.json', 2 << 20).read_text('utf-8-sig'))
    ident = host.get('ho_pose_set')
    if ident:
        for role, token in info.get('rig', {}).items():
            if token == ident and re.fullmatch(r'[A-Za-z0-9_-]{1,24}', role):
                if meta is not None:
                    meta['component']['P'] = info.get('component', {}).get(role, host.name)
                return _file(folder, role + '.bin', 128 << 20)
    return None


def prepare(root, scene, book, previous, folder=None):
    root = Path(root)
    h = book.rig
    meta = dict(keys=poses.KEYS, names=poses.LABELS, mute=[15, 16, 22, 23],
                component={'P': h.name}, version={'P': '姿态库'}, rig={'P': book.uid},
                tongueJaw=book.tongue_jaw, subtractClose=book.subtract_close,
                hasBaked=previous is not None)
    from . import bake
    meta['initialOutputs'] = sorted(set(bake.available(book)).intersection(poses.ALL))
    atlas = None
    if folder is not None:
        atlas = _load(folder, root, h, meta)
    else:
        meta['takes'], meta['tags'] = _demo(root)
    (root / 'bank.json').write_text(json.dumps(meta, ensure_ascii=False, allow_nan=False),
                                    encoding='utf8')
    return atlas
