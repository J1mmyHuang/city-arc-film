"""Local-only assembly and review. No shell commands or paths supplied by a film are executed."""
from contextlib import contextmanager
from fractions import Fraction
import json
from pathlib import Path
import shutil
import subprocess as sp
import tempfile

from timeline import need, VIDEO

LOCAL = ['-protocol_whitelist', 'file', '-format_whitelist',
         'mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,wav,flac,mp3,aac,ogg']
FF = ['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-threads', '2',
      '-filter_threads', '2']


def probe(path, count=False):
    args = ['ffprobe', '-v', 'error', *LOCAL, '-show_streams', '-of', 'json']
    if count:
        args.append('-count_frames')
    result = sp.run([*args, str(path.resolve())], stdout=sp.PIPE, check=True)
    streams = json.loads(result.stdout)['streams']
    return {kind: next((s for s in streams if s['codec_type'] == kind), None)
            for kind in ('video', 'audio')}


def local_video(path):
    need(path.is_file() and path.suffix.lower() in VIDEO, 'expected a local video file')
    return str(path.resolve())


@contextmanager
def temporary_output(target, suffix):
    need(target.suffix.lower() == suffix, f'output must be {suffix}')
    need(not target.exists(), f'output already exists: {target}')
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        produced = Path(tmp) / ('verified' + suffix)
        yield produced
        with produced.open('rb') as source, target.open('xb') as sink:
            shutil.copyfileobj(source, sink)


def inspect(path, target):
    """Return exact frame indices for a 3x3 review sheet, not an automatic edit list."""
    source = local_video(path)
    streams = probe(path, count=True)
    video = streams['video']
    need(video is not None and video.get('nb_read_frames'), 'no decodable video')
    count = int(video['nb_read_frames'])
    need(count > 0, 'empty video')
    sample = sorted({round((count-1) * i / 8) for i in range(9)})
    select = '+'.join(f'eq(n\\,{i})' for i in sample)
    vf = (f'select={select},scale=384:216:force_original_aspect_ratio=decrease,'
          f'pad=384:216:(ow-iw)/2:(oh-ih)/2,setsar=1,tile=3x3:nb_frames={len(sample)}')
    with temporary_output(target, '.png') as tmp:
        sp.run([*FF, *LOCAL, '-i', source, '-map', '0:v:0', '-vf', vf,
                '-frames:v', '1', '-update', '1', str(tmp)], check=True)
    return dict(frames=count, size=[video['width'], video['height']],
                avg_fps=video['avg_frame_rate'], audio=bool(streams['audio']),
                sheet=str(target), row_major_zero_based=sample)


def project_video(stream, film, where):
    need(stream is not None, f'{where}: missing video stream')
    need([stream['width'], stream['height']] == film['size'], f'{where}: wrong size')
    need(stream.get('sample_aspect_ratio', '1:1') in ('1:1', 'N/A'),
         f'{where}: render square pixels first')
    need(all(int(s.get('rotation', 0)) % 360 == 0 for s in stream.get('side_data_list', [])),
         f'{where}: bake video rotation before assembly')
    need(stream.get('avg_frame_rate') == film['fps'] or
         Fraction(stream['avg_frame_rate']) == Fraction(film['fps']), f'{where}: wrong fps')


def decode_args(source):
    return [*FF, *LOCAL, '-i', str(source.resolve()), '-map', '0:v:0',
            '-an', '-sn', '-dn', '-fps_mode', 'passthrough']


@contextmanager
def read_pipe(args):
    with sp.Popen(args, stdout=sp.PIPE) as proc:
        try:
            yield proc.stdout
        except BaseException:
            proc.kill()
            raise
        finally:
            proc.stdout.close()
        need(proc.wait() == 0, 'video decode failed')


def check_audio_interval(audio, video, samples, count, fps):
    """Compare presentation time and decoded coverage, excluding one bounded AAC tail."""
    expected = count / float(fps)
    tolerance = max(.05, 1 / float(fps))
    offset = float(audio.get('start_time', 0)) - float(video.get('start_time', 0))
    need(abs(offset) <= min(.05, 1 / float(fps)), 'export: audio start mismatch')

    decoded = samples / 24000
    playback = decoded
    if 'duration_ts' in audio and 'time_base' in audio:
        playback = float(int(audio['duration_ts']) * Fraction(audio['time_base']))
    elif 'duration' in audio:
        playback = float(audio['duration'])
    need(abs(playback - expected) <= tolerance and
         abs(offset + playback - expected) <= tolerance,
         'export: audio playback duration mismatch')

    # MP4 can present only part of the final 1024-sample AAC frame. Never
    # excuse missing decoded samples or a genuinely short/long presentation.
    if audio.get('codec_name') == 'aac' and int(audio.get('sample_rate', 0)) > 0:
        padding = decoded - playback
        if 0 < padding <= 1024 / int(audio['sample_rate']) + 2 / 24000:
            decoded = playback
    need(abs(decoded - expected) <= tolerance, 'export: audio decoded duration mismatch')


def audit(film, path):
    local_video(path)
    streams = probe(path)
    video, audio = streams['video'], streams['audio']
    project_video(video, film, 'export')
    need(bool(audio) == (film['audio'] is not None), 'export: unexpected or missing audio')
    fps = Fraction(film['fps'])
    frame_bytes = 64 * 36
    motion = []
    count = 0
    args = [*decode_args(path), '-vf', 'scale=64:36:flags=area,format=gray',
            '-pix_fmt', 'gray', '-f', 'rawvideo', 'pipe:1']
    with read_pipe(args) as pipe:
        for shot in film['shots']:
            changed = run = longest = 0
            last = None
            for _ in range(shot['frames']):
                data = pipe.read(frame_bytes)
                need(len(data) == frame_bytes, f'export: only {count} decoded frames')
                count += 1
                if last is not None:
                    mad = sum(abs(a-b) for a, b in zip(last, data)) / frame_bytes
                    if mad >= .5:
                        run = 0
                        changed += 1
                    else:
                        run += 1
                        longest = max(longest, run)
                last = data
            motion.append(dict(id=shot['id'], changed_pairs=changed,
                               longest_quiet_pairs=longest))
        need(not pipe.read(1), f'export: extra frames after {count}')
    warnings = [f"{m['id']}: review possible hold" for m in motion
                if m['longest_quiet_pairs'] >= float(fps) / 2]
    if audio:
        # Decode even when a nominal duration is available; it cannot prove coverage.
        audio_args = [*FF, *LOCAL, '-i', str(path.resolve()), '-map', '0:a:0',
                      '-ar', '24000', '-ac', '1', '-f', 's16le', 'pipe:1']
        samples = 0
        audible = False
        with read_pipe(audio_args) as pipe:
            for chunk in iter(lambda: pipe.read(65536), b''):
                samples += len(chunk) // 2
                audible |= any(chunk)
        check_audio_interval(audio, video, samples, count, fps)
        if not audible:
            warnings.append('all audio samples are zero')
    return dict(decoded_frames=count, fps=str(fps), audio=bool(audio), motion=motion,
                warnings=warnings, human_review_required=True)


# A raw YUV pipe has no color metadata. Preserve one common SDR interpretation;
# normalize sample range before concatenation, never infer a matrix from dimensions.
TAGS = {'color_space': 'colorspace', 'color_primaries': 'color_primaries',
        'color_transfer': 'color_trc'}
SDR = {'bt709', 'smpte170m', 'bt470bg'}


def color_tags(stream):
    tags = {}
    for field in TAGS:
        value = stream.get(field)
        if value in (None, 'unknown', 'unspecified'):
            continue
        need(value in SDR or (field == 'color_transfer' and value == 'iec61966-2-1'),
             f'unsupported color metadata: {field}={value}; normalize to SDR first')
        tags[field] = value
    return tags


def sources(film, root):
    streams = {}
    profile = None
    for shot in film['shots']:
        path = root / shot['asset']['path']
        if path not in streams:
            stream = probe(path)['video']
            project_video(stream, film, shot['id'])
            tags = color_tags(stream)
            need(profile is None or profile == tags,
                 f'{shot["id"]}: inconsistent color tags; normalize all shots first')
            profile = tags
            streams[path] = stream
    return streams, profile


def color_filter(stream):
    # Restrict numeric scaling to full-range inputs; don't re-matrix limited YUV.
    fmt = stream.get('pix_fmt', '')
    full = stream.get('color_range') == 'pc' or fmt.startswith('yuvj')
    if full:
        matrix = stream.get('color_space')
        convert = 'scale=in_range=pc:out_range=tv'
        if matrix in SDR:
            # FFmpeg scale uses bt601 for the shared 470BG/170M matrix.
            matrix = 'bt709' if matrix == 'bt709' else 'bt601'
            convert += f':in_color_matrix={matrix}:out_color_matrix={matrix}'
        return convert + ',format=yuv420p'
    return 'format=yuv420p'


def encoder_color(tags):
    # Set the frame properties *before* encoding; output flags alone can cause
    # an implicit, incorrect second matrix conversion in recent FFmpeg builds.
    fields = [f'{TAGS[k]}={v}' for k, v in tags.items()]
    return ['-vf', ':'.join(['setparams=range=limited', *fields]), '-color_range', 'tv']


def feed_shot(shot, root, film, stdin, streams):
    src = root / shot['asset']['path']
    start = shot.get('source_in', 0)
    length = shot['frames']
    vf = f'trim=start_frame={start}:end_frame={start+length},' + color_filter(streams[src])
    args = [*decode_args(src), '-vf', vf, '-f', 'rawvideo', 'pipe:1']
    w, h = film['size']
    expected = w * h * 3 // 2 * length
    actual = 0
    with read_pipe(args) as pipe:
        for chunk in iter(lambda: pipe.read(262144), b''):
            actual += len(chunk)
            stdin.write(chunk)
    need(actual == expected, f'{shot["id"]}: source cannot supply requested frames')


def preview(film, root, target):
    """Cuts only: authored transitions are already rendered inside each shot's frame budget."""
    w, h = film['size']
    need(min(w, h) <= 540 and max(w, h) <= 1280,
         'preview only: short edge <= 540, long edge <= 1280')
    streams, tags = sources(film, root)
    with temporary_output(target, '.mp4') as tmp:
        args = [*FF, '-f', 'rawvideo', '-pix_fmt', 'yuv420p',
                '-s', f'{w}x{h}', '-r', film['fps'], '-i', 'pipe:0']
        if film['audio']:
            track = str((root / film['audio']['path']).resolve())
            args.extend([*LOCAL, '-i', track, '-map', '0:v:0', '-map', '1:a:0',
                         '-c:a', 'aac', '-b:a', '160k'])
        args.extend(encoder_color(tags))
        args.extend(['-map_metadata', '-1', '-c:v', 'libx264', '-threads', '2',
                     '-crf', '16', '-preset', 'fast', '-movflags', '+faststart', str(tmp)])
        with sp.Popen(args, stdin=sp.PIPE) as output:
            try:
                for shot in film['shots']:
                    feed_shot(shot, root, film, output.stdin, streams)
                output.stdin.close()
                need(output.wait() == 0, 'preview encoder failed')
            except BaseException:
                if output.poll() is None:
                    output.kill()
                raise
        report = audit(film, tmp)
        encoded = probe(tmp)['video']
        need(color_tags(encoded) == tags and encoded.get('color_range', 'tv') == 'tv',
             'preview: color metadata changed in encoding')
    return dict(output=str(target), **report)


def compare(film, old, new, threshold):
    """Locate visible revision spillover, without treating codec noise as an edit."""
    need('revision' in film, 'compare requires a revision plan')
    need(0 < threshold <= 255, 'threshold must be in (0,255]')
    editable = set(film['revision']['editable'])
    changes = {}
    for path in (old, new):
        local_video(path)
        project_video(probe(path)['video'], film, str(path))

    def pipe(path):
        return read_pipe([*decode_args(path), '-vf', 'scale=96:54:flags=area,format=rgb24',
                          '-f', 'rawvideo', 'pipe:1'])

    frame = 0
    size = 96 * 54 * 3
    with pipe(old) as left, pipe(new) as right:
        for shot in film['shots']:
            key = shot['id']
            for _ in range(shot['frames']):
                a, b = left.read(size), right.read(size)
                need(len(a) == len(b) == size, f'missing frames at {frame}')
                if a != b:
                    diff = sum(abs(x-y) for x, y in zip(a, b)) / size
                    if diff > threshold:
                        need(key in editable, f'locked shot {key} differs at frame {frame}: '
                             f'MAE {diff:.2f} > {threshold}; inspect before approving')
                        changes.setdefault(key, [frame, None])[1] = frame + 1
                frame += 1
        need(not left.read(1) and not right.read(1), f'extra frames after {frame}')
    return dict(changes=changes, frames=frame, threshold=threshold,
                review_unseen=sorted(editable - changes.keys()), visual_only=True)


def seams(film, path, target, into):
    """Show two real frames on either side of each handoff; preserve duplicate cells."""
    local_video(path)
    project_video(probe(path)['video'], film, 'export')
    rows, names = [], []
    cursor = 0
    end = film['total_frames'] - 1
    for shot in film['shots']:
        if cursor and into in (None, shot['id']):
            names.append(shot['id'])
            rows.append([max(0, min(end, cursor + d)) for d in (-2, -1, 0, 1)])
        cursor += shot['frames']
    need(0 < len(rows) <= 24, 'expected 1–24 cuts; use --to SHOT_ID to isolate a cut')
    wanted = {i for row in rows for i in row}
    vf = 'scale=320:180:force_original_aspect_ratio=decrease,pad=320:180:(ow-iw)/2:(oh-ih)/2,format=rgb24'
    kept = {}
    size = 320 * 180 * 3
    with temporary_output(target, '.png') as tmp:
        with read_pipe([*decode_args(path), '-vf', vf, '-f', 'rawvideo', 'pipe:1']) as pipe:
            for i in range(end+1):
                data = pipe.read(size)
                need(len(data) == size, f'export: missing frames at {i}')
                if i in wanted:
                    kept[i] = data
            need(not pipe.read(1), 'export: extra frames')
        sp.run([*FF, '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '320x180', '-i', 'pipe:0',
                '-vf', f'tile=4x{len(rows)}', '-frames:v', '1', '-update', '1', str(tmp)],
               input=b''.join(kept[i] for row in rows for i in row), check=True)
    return dict(sheet=str(target), into=names, rows=rows)
