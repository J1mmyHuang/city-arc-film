"""Independent solid-color and tone regressions for portable preview encoding."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1] / 'skills' / 'city-arc-film'
SCRIPT = SKILL / 'scripts' / 'arc.py'
COLOR = ('color_space', 'color_primaries', 'color_transfer', 'color_range')


def ff(*args):
    return subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
                           '-threads', '2', '-filter_threads', '1', *map(str, args)],
                          stdout=subprocess.PIPE, check=True).stdout


def stream(path, kind):
    raw = subprocess.check_output(['ffprobe', '-v', 'error', '-of', 'json',
                                   '-show_streams', str(path)])
    return next(s for s in json.loads(raw)['streams'] if s['codec_type'] == kind)


def first_pixel(path):
    return list(ff('-i', path, '-frames:v', '1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-')[:3])


def make_video(path, full=False, tagged=True):
    # 709 red represented directly as YCbCr; do not depend on a default RGB matrix.
    y, cb, cr = (54, 99, 255) if full else (63, 102, 240)
    tags = ['-color_range', 'pc' if full else 'tv'] if tagged else []
    src = f'color=c=black:s=320x180:r=24:d=5,format=yuv420p,geq=lum={y}:cb={cb}:cr={cr}'
    if tagged:
        src += (',setparams=range=' + ('full' if full else 'limited')
                + ':color_primaries=bt709:color_trc=bt709:colorspace=bt709')
    ff('-f', 'lavfi', '-i', src, '-c:v', 'libx264', '-threads', '2', '-crf', '0',
       '-pix_fmt', 'yuv420p', *tags, path)


def fixture(root):
    data = json.loads((SKILL / 'assets' / 'tidelock.json').read_text(encoding='utf-8'))
    data.update(size=[320, 180], total_frames=120, shots=data['shots'][:1])
    data['shots'][0]['frames'] = 120
    data['shots'][0]['asset']['path'] = 'limit.mp4'
    data['audio']['path'] = 'tone.wav'
    for name in ('limit', 'full', 'untagged'):
        make_video(root / f'{name}.mp4', full=name == 'full', tagged=name != 'untagged')
    ff('-f', 'lavfi', '-i', 'sine=frequency=441:duration=5:sample_rate=16000', root / 'tone.wav')
    for name, duration, offset, rate in [('padded', 5, 0, 16000), ('short', 4.94, 0, 16000),
                                         ('long', 5.15, 0, 16000), ('delay', 5, .25, 48000)]:
        ff('-i', root / 'limit.mp4', '-itsoffset', offset, '-f', 'lavfi',
           '-i', f'sine=frequency=441:duration={duration}:sample_rate={rate}',
           '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy', '-c:a', 'aac',
           '-b:a', '160k', root / f'{name}.mp4')
    return data


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg unavailable')
class MediaRegressions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.space = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.space.cleanup)
        cls.root = Path(cls.space.name)
        cls.base = fixture(cls.root)

    def setUp(self):
        self.plan = json.loads(json.dumps(self.base))

    def cli(self, cmd, target, *, ok=True):
        manifest = self.root / 'film.json'
        manifest.write_text(json.dumps(self.plan), encoding='utf-8')
        result = subprocess.run([sys.executable, str(SCRIPT), cmd, manifest, self.root / target],
                                text=True, capture_output=True, encoding='utf-8')
        self.assertEqual(result.returncode, 0 if ok else 1, result.stderr + result.stdout)
        return json.loads(result.stdout if ok else result.stderr)

    def test_bt709_range_and_rgb_roundtrip(self):
        self.plan['audio'] = None
        for name in ('limit', 'full'):
            with self.subTest(name=name):
                source = self.root / f'{name}.mp4'
                self.plan['shots'][0]['asset']['path'] = source.name
                target = self.root / f'out-{name}.mp4'
                self.cli('preview', target.name)
                video = stream(target, 'video')
                actual = [video.get(key) for key in COLOR]
                before, after = first_pixel(source), first_pixel(target)
                self.assertGreaterEqual(before[0], 248, before)
                self.assertEqual(stream(source, 'video')['color_range'], 'pc' if name == 'full' else 'tv')
                self.assertEqual(actual, ['bt709', 'bt709', 'bt709', 'tv'], (before, after))
                self.assertLessEqual(max(abs(x-y) for x, y in zip(before, after)), 4, (before, after))

    def test_unknown_colors_not_relabelled_and_mixed_matrix_blocked(self):
        self.plan['audio'] = None
        shot = self.plan['shots'][0]
        shot['asset']['path'] = 'untagged.mp4'
        self.cli('preview', 'unknown-out.mp4')
        self.assertNotEqual(stream(self.root / 'unknown-out.mp4', 'video').get('color_space'), 'bt709')
        second = json.loads(json.dumps(shot))
        second.update(id='second', join='cut')
        second['asset']['path'] = 'limit.mp4'
        self.plan['shots'].append(second)
        self.plan['total_frames'] = 240
        self.assertIn('color', self.cli('preview', 'mixed.mp4', ok=False)['error'])
        self.assertFalse((self.root / 'mixed.mp4').exists())

    def test_equal_length_16khz_wav_is_publishable(self):
        report = self.cli('preview', 'tone-out.mp4')
        self.assertEqual(report['decoded_frames'], 120)
        self.assertTrue(report['audio'])

    def test_padded_aac_playback_duration(self):
        self.assertAlmostEqual(float(stream(self.root / 'padded.mp4', 'audio')['duration']), 5, places=3)
        self.assertTrue(self.cli('audit', 'padded.mp4')['audio'])

    def test_bad_duration_or_late_audio_rejected(self):
        for name in ('short', 'long', 'delay'):
            with self.subTest(name=name):
                self.assertIn('audio', self.cli('audit', f'{name}.mp4', ok=False)['error'])


if __name__ == '__main__':
    unittest.main()
