"""Black-box tests: real CLI, disposable media, no client projects or network."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1] / "skills" / "city-arc-film"
CLI = SKILL / "scripts" / "arc.py"
DEMO = SKILL / "scripts" / "demo.py"
SOURCE = SKILL / "assets" / "tidelock.json"


class PlanTests(unittest.TestCase):
    def setUp(self):
        space = tempfile.TemporaryDirectory()
        self.addCleanup(space.cleanup)
        self.root = Path(space.name)
        self.file = self.root / 'film.json'
        self.plan = json.loads(SOURCE.read_text(encoding='utf-8'))
        self.save()

    def save(self):
        self.file.write_text(json.dumps(self.plan, ensure_ascii=False), encoding='utf-8')

    def run_cli(self, *args, ok=True):
        proc = subprocess.run([sys.executable, str(CLI), *map(str, args)], cwd=self.root,
                              capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(proc.returncode, 0 if ok else 1, proc.stderr + proc.stdout)
        return json.loads(proc.stdout if ok else proc.stderr)

    def fail_check(self, fragment):
        self.save()
        result = self.run_cli('check', self.file, ok=False)
        self.assertIn(fragment, result['error'])

    def test_sum_and_cuts(self):
        data = self.run_cli('check', self.file)
        self.assertEqual(data['frames'], 144)
        self.assertEqual(data['shots'], 3)
        sheet = self.root / 'sheet.csv'
        self.run_cli('sheet', self.file, sheet)
        self.assertIn('40,88', sheet.read_text(encoding='utf-8-sig'))
        self.run_cli('sheet', self.file, sheet, ok=False)

    def test_reject_missing_or_extra_frame(self):
        self.plan['shots'][1]['frames'] -= 1
        self.fail_check('total_frames')

    def test_custom_timing(self):
        self.plan['fps'] = '30000/1001'
        self.plan['total_frames'] = 161
        self.plan['shots'][0]['frames'] += 17
        self.save()
        self.assertAlmostEqual(self.run_cli('check', self.file)['seconds'], 5.372, places=3)

    def test_invalid_numeric_boundaries(self):
        self.plan['shots'][0]['frames'] = True
        self.fail_check('frames')
        self.plan['shots'][0]['frames'] = 40
        self.plan['shots'][1]['entry'][0][0] = float('nan')
        self.fail_check('NaN')

    def test_cannot_fake_an_arc_with_three_coincident_points(self):
        self.plan['shots'][1]['entry'] = [[.5, .5]] * 3
        self.fail_check('entry')

    def test_match_error_and_intentional_cut(self):
        shot = self.plan['shots'][1]
        shot['entry'][1][1] += .15
        self.fail_check('match')
        shot['join'] = 'cut'
        shot['reason'] = '海闸落下的砰声断开时间。'
        self.save()
        self.assertEqual(self.run_cli('check', self.file)['joins'][0]['join'], 'cut')

    def test_rights_and_credit(self):
        source = self.plan['shots'][0]['asset']
        source['rights'] = 'reference-only'
        self.fail_check('rights')
        source.update(rights='licensed', credit_required=True)
        self.fail_check('credit')
        source['credit'] = 'Artist, title, terms and changes'
        self.save()
        self.assertIn(source['credit'], self.run_cli('check', self.file)['credits'])

    def test_no_escape_or_remote_playlists(self):
        for bad in ['../other.mp4', '/tmp/unrelated.mov', 'https://example.org/a.mp4',
                    'dir\\network.mp4', 'sidecar.m3u8', 'C:/export.mp4']:
            self.plan['shots'][0]['asset']['path'] = bad
            self.fail_check('path')

    def test_reject_symlink_escape(self):
        outside = self.root.parent / 'outside.mp4'
        try:
            (self.root / 'link.mp4').symlink_to(outside)
        except OSError:
            self.skipTest('symlink unavailable')
        self.plan['shots'][0]['asset']['path'] = 'link.mp4'
        self.fail_check('path')

    def test_revise_snapshots_are_portable_and_locks_apply(self):
        self.run_cli('check', self.file, '--files', ok=False)
        for item in self.plan['shots'] + [self.plan]:
            path = self.root / item['asset' if 'id' in item else 'audio']['path']
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'original')
        before = self.file.read_bytes()
        shot_id = self.plan['shots'][1]['id']
        self.run_cli('revise', self.file, 'take2.json', '--shots', shot_id, '--intent', '侧逆光')
        self.assertEqual(before, self.file.read_bytes())
        self.file = self.root / 'take2.json'
        self.plan = json.loads(self.file.read_text(encoding='utf-8'))
        self.plan['shots'][1]['action'] = '改用侧光'
        self.save()
        self.run_cli('check', self.file, '--files')
        self.plan['shots'][0]['action'] += '不在范围内'
        self.fail_check('locked')
        self.plan['shots'][0]['action'] = json.loads(before)['shots'][0]['action']
        self.plan['shots'][1]['frames'] += 1
        self.plan['total_frames'] += 1
        self.fail_check('locked')
        self.plan['shots'][1]['frames'] -= 1
        self.plan['total_frames'] -= 1
        self.save()
        (self.root / self.plan['shots'][0]['asset']['path']).write_bytes(b'changed')
        self.assertIn('changed', self.run_cli('check', self.file, '--files', ok=False)['error'])

    def test_preview_never_starts_hd_export(self):
        self.plan['size'] = [1920, 1080]
        self.save()
        for item in self.plan['shots'] + [self.plan]:
            path = self.root / item['asset' if 'id' in item else 'audio']['path']
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'placeholder')
        error = self.run_cli('preview', self.file, 'hd.mp4', ok=False)['error']
        self.assertIn('preview only', error)
        self.assertFalse((self.root / 'hd.mp4').exists())

    def test_administer_optional_files_and_audio(self):
        self.plan['audio'] = None
        self.plan['extras'] = [{'path': 'cover.png', 'source': 'author',
                                'rights': 'original', 'credit_required': False}]
        self.save()
        self.run_cli('check', self.file)
        self.plan['extras'][0]['rights'] = 'pending'
        self.fail_check('rights')

    def test_duplicate_id_and_missing_evidence(self):
        self.plan['shots'][2]['id'] = self.plan['shots'][0]['id']
        self.fail_check('id')
        self.plan['shots'][2]['id'] = 'other'
        self.plan['shots'][2]['evidence'] = ''
        self.fail_check('evidence')


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe') and
                     importlib.util.find_spec('PIL'), 'media tools unavailable')
class MediaTests(unittest.TestCase):
    run_cli = PlanTests.run_cli

    def test_demo_assembly_inspection_and_negative_probe(self):
        with tempfile.TemporaryDirectory() as d:
            self.root = Path(d)
            proc = subprocess.run([sys.executable, str(DEMO), 'reel'], cwd=d,
                                  text=True, capture_output=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            plan, video = 'reel/film.json', 'reel/preview.mp4'
            result = self.run_cli('audit', plan, video)
            self.assertEqual(result['decoded_frames'], 144)
            self.assertTrue(result['audio'])
            self.assertEqual(len(result['motion']), 3)
            self.assertTrue(all(x['changed_pairs'] > 5 for x in result['motion']))
            self.assertTrue((self.root / 'reel/sheet.csv').is_file())
            self.assertEqual(self.run_cli('inspect', video, 'samples.png')['frames'], 144)
            self.assertTrue((self.root / 'samples.png').read_bytes().startswith(b'\x89PNG'))
            seams = self.run_cli('seams', plan, video, 'seams.png')
            self.assertEqual(seams['rows'], [[38,39,40,41],[86,87,88,89]])
            self.assertTrue((self.root / 'seams.png').is_file())
            self.assertEqual(self.run_cli('seams', plan, video, 'dial.png', '--to', 'dial')['rows'],
                             [[38,39,40,41]])
            self.run_cli('preview', plan, video, ok=False)
            self.run_cli('revise', plan, 'reel/take2.json', '--shots', 'dial', '--intent', '试色')
            unchanged = self.run_cli('compare', 'reel/take2.json', video, video)
            self.assertEqual(unchanged['review_unseen'], ['dial'])
            for start, end in ((40, 87), (39, 87)):
                variant = f'reel/r{start}.mp4'
                subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', video,
                                '-vf', f"negate=enable='between(n,{start},{end})'",
                                '-c:v', 'libx264', '-threads', '2', '-qp', '0', '-c:a', 'copy',
                                variant], check=True, cwd=self.root)
                diff = self.run_cli('compare', 'reel/take2.json', video, variant, ok=start == 40)
                if start == 40:
                    self.assertEqual(diff['changes'], {'dial': [40,88]})
                else:
                    self.assertIn('locked', diff['error'])
            bad = self.root / 'reel/bad.json'
            data = json.loads((self.root / plan).read_text(encoding='utf-8'))
            data['total_frames'] += 1
            data['shots'][2]['frames'] += 1
            bad.write_text(json.dumps(data), encoding='utf-8')
            self.assertIn('frames', self.run_cli('audit', bad, video, ok=False)['error'])
            self.run_cli('preview', bad, self.root / 'bad.mp4', ok=False)
            self.assertFalse((self.root / 'bad.mp4').exists())


if __name__ == '__main__':
    unittest.main()
