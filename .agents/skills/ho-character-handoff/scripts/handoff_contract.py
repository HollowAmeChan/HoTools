"""Versioned edit plans and file receipts. Can be tested without Blender."""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def pairs(items):
    row = dict(items)
    require(len(row) == len(items), 'Duplicate JSON field')
    return row


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'), object_pairs_hook=pairs)


def write(path, obj):
    data = json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False)
    with Path(path).open('x', encoding='utf-8') as f:
        f.write(data + '\n')


def strict(row, required, optional=''):
    need, allow = set(required.split()), set(optional.split())
    require(type(row) is dict and need <= row.keys() <= need | allow, f'Expected {required}, optional {optional}')


def names(items, empty=False):
    require(type(items) is list and (empty or items) and
            all(type(x) is str and x and x == x.strip() for x in items) and
            len(items) == len(set(items)), f'Expected unique exact names: {items}')


def number(value, maximum=1):
    require(type(value) in (int, float) and math.isfinite(value) and 0 <= value <= maximum,
            f'Expected finite number in [0,{maximum}]')


def check_plan(p):
    strict(p, 'version armature meshes sourceSha256',
           'marks collections auxInfluences gains donorSha256 copies face exportOnlyOmit correctiveScope')
    require(type(p['version']) is int and p['version'] == 1, 'Expected plan v1')
    names([p['armature']])
    names(p['meshes'])
    require(('donorSha256' in p) == bool(p.get('copies')), 'Specify donor only with copies')
    for key in ('sourceSha256', 'donorSha256'):
        if key in p:
            require(re.fullmatch('[0-9a-f]{64}', str(p[key])), f'Expected exact {key}')
    seen = set()

    def once(token):
        require(token not in seen, f'Duplicate edit: {token}')
        seen.add(token)

    for field in ('marks', 'collections', 'auxInfluences', 'gains', 'copies', 'exportOnlyOmit', 'correctiveScope'):
        require(type(p.get(field, [])) is list, f'Expected array: {field}')
        for row in p.get(field, []):
            if field == 'correctiveScope':
                strict(row, 'mesh ruleId count')
                names([row['ruleId']])
                require(row['mesh'] in p['meshes'] and type(row['count']) is int and row['count']>0,
                        'Expected a selected mesh and a positive driver count')
                once((field, row['mesh'], row['ruleId']))
            elif field == 'exportOnlyOmit':
                strict(row, 'controlRig type name count')
                names([row['controlRig'], p['armature']])
                names([row['name']])
                require(row['type'] in ('COPY_ROTATION','COPY_TRANSFORMS','COPY_LOCATION')
                        and row['controlRig'] not in p['meshes']
                        and type(row['count']) is int and row['count']>0, 'Invalid external control scope')
                once((field, row['controlRig'], row['type'], row['name']))
            elif field == 'marks':
                strict(row, 'bone from to')
                names([row['bone']])
                require(all(type(row[k]) is str and row[k].strip() == row[k] for k in ['from','to'])
                        and row['from'] != row['to'], 'Expected distinct mapping strings')
                once((field, row['bone']))
            elif field == 'collections':
                strict(row, 'name add', 'createUnder')
                names([row['name']])
                if 'createUnder' in row and row['createUnder'] != '':
                    names([row['createUnder']])
                names(row['add'])
                once((field, row['name']))
            elif field == 'auxInfluences':
                strict(row, 'bone groupId constraint from to')
                for k in ('bone', 'groupId', 'constraint'):
                    names([row[k]])
                number(row['from'])
                number(row['to'])
                once((field, row['bone'], row['constraint']))
            else:
                strict(row, 'mesh keys' if field == 'copies' else 'mesh keys scale')
                require(row['mesh'] in p['meshes'], 'Edit outside selected meshes')
                names(row['keys'])
                if field == 'gains':
                    number(row['scale'], 2)
                for key in row['keys']:
                    once(('shape', row['mesh'], key))
    if 'face' in p:
        face = p['face']
        strict(face, 'meshes keys')
        names(face['meshes'])
        names(face['keys'])
        require(set(face['meshes']) <= set(p['meshes']), 'Face mesh not selected')


def check_mapping(marks):
    by_slot = {}
    for row in marks:
        slot = row['humanName']
        require(slot, f"Unknown humanoid mapping on {row['bone']}")
        require(slot not in by_slot, f'Duplicate mapping for {slot}: {by_slot.get(slot)}, {row["bone"]}')
        by_slot[slot] = row['bone']
    required = {'Hips', 'Spine', 'Head'} | {side + bone for side in ('Left','Right')
                  for bone in ('UpperArm', 'LowerArm', 'Hand', 'UpperLeg', 'LowerLeg', 'Foot')}
    require(required <= by_slot.keys(), 'Missing human bones: ' + ', '.join(sorted(required - by_slot.keys())))
    return by_slot


def receipt(model_dir, rig, selected, face):
    """Validate files on disk as well as the index. This exporter may omit the Humanoid entry."""
    base = Path(model_dir)
    files = sorted((base / 'HoFBX').glob('*.json'))
    require(files and (base/'Character.fbx').stat().st_size, 'Incomplete export')
    table = {p.name:read(p) for p in files}

    def get(suffix, optional=False):
        candidates = [p for p in files if p.name.endswith('_' + suffix + '.json')]
        if not candidates and optional:
            return None, {}
        require(len(candidates) == 1, f'Expected exactly one {suffix} file')
        return candidates[0], table[candidates[0].name]

    index_path, index = get('unity')
    require(index['version'] == '3.0' and index['fbxFile'] == 'Character.fbx', 'Wrong Unity manifest')
    listed = {r['file'] for r in index['files']}
    require(len(listed) == len(index['files']) and listed <= table.keys(), 'Broken or duplicate manifest reference')
    human_path, human = get('humanoid')
    rig_path, ir = get('constraint')
    collections_path, coll = get('collection')
    bs_path, bs = get('bs_corrective', True)
    require(human['version'] == '2.0' and len(human['armatures']) == 1, 'Expected one Humanoid v2 rig')
    arm = human['armatures'][0]
    require(arm['armatureName'] == rig['name'], 'Unexpected mapped armature')
    mapping = check_mapping(rig['marks'])
    require(len(arm['bones']) == len(mapping) and
            {row['humanName']:row['boneName'] for row in arm['bones']} == mapping, 'Changed Humanoid map')
    require(ir['schemaVersion'] == 4 and not ir['exportOptions']['appliedConstraints'], 'Expected unbaked IR v4')
    require(coll['version'] == '1.0', 'Expected collections v1')
    def groups(rows):
        return sorted((x['name'], x['parent'], sorted(x['bones'])) for x in rows)
    require(groups(coll['collections']) == groups(rig['collections']), 'Bone collection tree or members differ')
    targets, channels = set(), set()
    if bs_path:
        require(str(bs['version']) in ('5','5.0'), 'Expected corrective v5')
        for rule in bs['rules']:
            if not rule.get('enabled', True):
                continue
            for task in rule['tasks']:
                if task.get('enabled', True):
                    targets.update((t['mesh'], t['shapeKey']) for t in task['targets'])
    exported = {(mesh, key) for mesh, data in selected.items() for key in data['keys']}
    if face:
        channels = {(m,k) for m in face['meshes'] for k in face['keys']}
    require(targets <= exported, f'Missing corrective destinations: {sorted(targets-exported)}')
    require(channels <= exported, f'Missing face keys: {sorted(channels-exported)}')
    require(not channels & targets, f'Two writers for: {sorted(channels & targets)}')
    outside = [row for row in rig.get('correctiveDrivers', []) if row['mesh'] in selected
               and row['enabled'] and (row['mesh'], row['key']) not in targets]
    require(not channels & {(x['mesh'],x['key']) for x in outside}, 'Face scope overlaps an unlisted driver')
    issues = Counter((d['status'], d['label']) for d in ir['diagnostics'])
    def rel(path):
        return path.relative_to(base).as_posix() if path else ''
    return dict(format='ho-character-handoff', version=1, fbx='Character.fbx',
                files=[dict(file=rel(p), sha256=sha(p)) for p in [base/'Character.fbx']+files],
                humanoid=rel(human_path), collections=rel(collections_path), constraints=rel(rig_path),
                corrective=rel(bs_path), omittedByIndex=sorted(table.keys()-listed-{index_path.name}),
                boneCount=len(rig['bones']), mappings=len(mapping),
                referenceBones=len((arm.get('tPose') or {}).get('bones', [])),
                collectionCount=len(coll['collections']), sources=len(ir['sources']),
                declarations=len(ir['declarations']), registry=ir['registry'],
                diagnostics=[dict(status=k[0], label=k[1], count=v) for k,v in sorted(issues.items())],
                meshes=list(selected), correctiveTargets=[dict(mesh=m,key=k) for m,k in sorted(targets)],
                unlistedCorrectives=outside, constraintReview=bool(issues),
                face=face or dict(meshes=[], keys=[]), requiresReview=bool(issues or outside))
