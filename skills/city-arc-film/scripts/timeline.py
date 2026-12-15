"""Portable edit manifest, authored contour checks and immutable revision scopes."""
import csv
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import re

VIDEO = {'.mp4', '.mov', '.mkv', '.webm', '.m4v'}
AUDIO = {'.wav', '.flac', '.m4a', '.mp3', '.aac', '.ogg'}


def need(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    def reject(value):
        raise ValueError(f'invalid number {value}')

    def unique(items):
        out = {}
        for key, value in items:
            need(key not in out, f'duplicate field {key}')
            out[key] = value
        return out

    obj = json.loads(path.read_text(encoding='utf-8-sig'),
                     parse_constant=reject, object_pairs_hook=unique)
    need(type(obj) is dict, 'expected one film object')
    return obj


def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def relative(root, value, suffixes, files=False):
    need(isinstance(value, str) and value and not value.startswith('/') and
         not any(c in value for c in ':\\\x00\n\r') and
         all(s not in ('', '.', '..') for s in value.split('/')) and
         Path(value).suffix.lower() in suffixes, f'invalid path: {value}')
    resolved = (root / value).resolve()
    need(resolved.is_relative_to(root.resolve()), f'path leaves project: {value}')
    if files:
        need(resolved.is_file(), f'missing path: {value}')
    return resolved


def nonempty(obj, key, where):
    need(isinstance(obj.get(key), str) and obj[key].strip(), f'{where}: missing {key}')


def asset(obj, root, kinds, files, credits, where):
    need(type(obj) is dict, f'{where}: asset required')
    relative(root, obj.get('path'), kinds, files)
    need(obj.get('rights') in ('original', 'licensed', 'approved'),
         f'{where}: rights not cleared')
    nonempty(obj, 'source', where)
    need(type(obj.get('credit_required')) is bool, f'{where}: credit_required missing')
    if obj['credit_required']:
        nonempty(obj, 'credit', where)
        if obj['credit'] not in credits:
            credits.append(obj['credit'])


def number(value):
    return type(value) in (int, float) and 0 <= value <= 1


def contour(points, where):
    if points is None:
        return
    need(isinstance(points, list) and len(points) == 3 and
         all(isinstance(p, list) and len(p) == 2 and all(map(number, p))
             for p in points), f'{where}: expected three ordered [x,y] points in [0,1]')
    (ax, ay), (bx, by), (cx, cy) = points
    area = abs((bx - ax) * (cy - ay) - (by - ay) * (cx - ax))
    need(area > 1e-6, f'{where}: contour is flat or degenerate')


def assets(film):
    for shot in film['shots']:
        yield shot['asset']
    if film.get('audio') is not None:
        yield film['audio']
    yield from film.get('extras', [])


def compare_locked(film, root, files):
    rev = film['revision']
    need(type(rev) is dict, 'revision must be an object')
    nonempty(rev, 'intent', 'revision')
    path = relative(root, rev.get('baseline'), {'.json'}, True)
    need(path.parent == root.resolve() and sha(path) == rev.get('sha256'),
         'baseline changed or outside project folder')
    old = read(path)
    need(type(old.get('shots')) is list, 'invalid baseline')
    change = rev.get('editable')
    need(isinstance(change, list) and change and
         all(isinstance(k, str) and any(s['id'] == k for s in old['shots']) for k in change),
         'revision: unknown or empty editable list')

    def locked(plan):
        return {k: v for k, v in plan.items() if k not in ('shots', 'revision')}

    need(locked(old) == locked(film), 'locked project settings or soundtrack changed')
    need(len(old['shots']) == len(film['shots']), 'locked shot count changed')
    for original, shot in zip(old['shots'], film['shots']):
        name = original['id']
        need(name == shot['id'] and original['frames'] == shot['frames'],
             f'{name}: locked timing or order changed')
        if name not in change:
            need(original == shot, f'{name}: locked shot changed')
    hashes = rev.get('media_sha256')
    need(type(hashes) is dict and set(hashes) == {a['path'] for a in assets(old)},
         'baseline media lock incomplete')
    if files:
        for name, expected in hashes.items():
            path = relative(root, name, VIDEO | AUDIO | EXTRA, True)
            need(sha(path) == expected, f'baseline media changed: {name}; use a new filename')


EXTRA = {'.png', '.jpg', '.jpeg', '.webp', '.svg', '.ttf', '.otf', '.woff2', '.glb',
         '.blend', '.exr', '.hdr', '.usd', '.usdz'} | AUDIO | VIDEO


def validate(film, root, files=False):
    need(type(film.get('schema')) is int and film['schema'] == 1, 'expected schema 1')
    nonempty(film, 'city', 'film')
    rate = film.get('fps')
    need(isinstance(rate, str) and re.fullmatch(r'[1-9]\d*(/[1-9]\d*)?', rate)
         and 1 <= Fraction(rate) <= 240, 'fps must be rational text, e.g. 24 or 30000/1001')
    size = film.get('size')
    need(isinstance(size, list) and len(size) == 2 and
         all(type(x) is int and 16 <= x <= 16384 and not x % 2 for x in size),
         'size must be [even width, even height]')
    tol = film.get('match_tolerance', .025)
    need(number(tol) and tol <= .25, 'invalid match_tolerance (0–0.25)')
    need(type(film.get('total_frames')) is int and film['total_frames'] > 0, 'total_frames')
    shots = film.get('shots')
    need(isinstance(shots, list) and shots, 'missing shots')
    seen, credits, joins = set(), [], []
    need('audio' in film, 'audio: use null for a deliberate silent cut')
    if film['audio'] is not None:
        asset(film['audio'], root, AUDIO, files, credits, 'audio')
    need(type(film.get('extras', [])) is list, 'extras must list dependent assets')
    for index, record in enumerate(film.get('extras', [])):
        asset(record, root, EXTRA, files, credits, f'extras[{index}]')
    cursor = 0
    for i, shot in enumerate(shots):
        need(type(shot) is dict, f'shot {i+1}: expected an object')
        tag = shot.get('id')
        need(isinstance(tag, str) and re.fullmatch(r'[a-zA-Z0-9_-]+', tag)
             and tag not in seen, f'invalid or duplicate id: {tag}')
        seen.add(tag)
        for key in ('subject', 'local', 'action', 'evidence', 'reason'):
            nonempty(shot, key, tag)
        need(type(shot.get('frames')) is int and shot['frames'] > 0, f'{tag}: invalid frames')
        need(type(shot.get('source_in', 0)) is int and shot.get('source_in', 0) >= 0,
             f'{tag}: invalid source_in')
        asset(shot.get('asset'), root, VIDEO, files, credits, tag)
        for key in ('entry', 'exit'):
            contour(shot.get(key), f'{tag}: {key}')
        join = shot.get('join')
        need(join in (('open',) if i == 0 else ('match', 'cut', 'occlusion', 'sound')),
             f'{tag}: invalid join')
        if i:
            info = {'at': cursor, 'to': tag, 'join': join}
            if join == 'match':
                before, after = shots[i-1].get('exit'), shot.get('entry')
                need(before and after, f'{tag}: match needs previous exit and this entry')
                drift = max(math.dist(p, q) for p, q in zip(before, after))
                need(drift <= tol + 1e-9, f'{tag}: match drift {drift:.4f} exceeds {tol}')
                info['drift'] = round(drift, 6)
            joins.append(info)
        cursor += shot['frames']
    need(cursor == film['total_frames'], f'total_frames: plan={film["total_frames"]}, shots={cursor}')
    if 'revision' in film:
        compare_locked(film, root, files)
    return dict(city=film['city'], frames=cursor, shots=len(shots),
                seconds=round(cursor / float(Fraction(rate)), 6),
                joins=joins, credits=credits, checked_files=files)


def revise(path, output, editable, intent):
    film = read(path)
    root = path.parent
    validate(film, root, files=True)
    need(output.parent.resolve() == root.resolve() and output.suffix.lower() == '.json',
         'save new revision JSON beside its baseline')
    media = {a['path'] for a in assets(film)}
    film['revision'] = dict(baseline=path.name, sha256=sha(path), intent=intent, editable=editable,
                            media_sha256={n: sha(root / n) for n in sorted(media)})
    validate(film, root, files=True)
    with output.open('x', encoding='utf-8') as stream:
        json.dump(film, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    return dict(revision=str(output), editable=editable, locked_frames=film['total_frames'])


def sheet(film, output):
    def cell(value):
        if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')):
            return "'" + value
        return value

    cursor = 0
    fields = ('subject', 'local', 'evidence', 'action', 'join', 'reason', 'entry', 'exit')
    with output.open('x', encoding='utf-8-sig', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['id', 'in', 'out_exclusive', 'source_in', 'path', *fields])
        for shot in film['shots']:
            end = cursor + shot['frames']
            writer.writerow([cell(shot['id']), cursor, end, shot.get('source_in', 0),
                             cell(shot['asset']['path']), *(cell(shot.get(k)) for k in fields)])
            cursor = end
    return dict(sheet=str(output), frames=cursor)
