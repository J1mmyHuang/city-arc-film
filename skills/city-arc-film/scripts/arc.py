#!/usr/bin/env python3
"""Frame-based edit checks and low-resolution media operations."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from timeline import read, revise, sheet, validate


def run(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='cmd', required=True)
    for name in ('check', 'sheet', 'revise', 'preview', 'audit', 'inspect', 'compare', 'seams'):
        p = actions.add_parser(name)
        p.add_argument('source', type=Path, help='Local video' if name == 'inspect' else 'Film JSON')
        if name == 'check':
            p.add_argument('--files', action='store_true', help='Check files and revision hashes')
        else:
            p.add_argument('target', type=Path, help={
                'sheet': 'New CSV', 'revise': 'New JSON next to source',
                'preview': 'New preview MP4', 'audit': 'Existing video to decode',
                'inspect': 'New PNG contact sheet', 'compare': 'Original preview video', 'seams': 'Video to review',
            }[name])
        if name == 'seams':
            p.add_argument('output', type=Path, help='New PNG: one row per boundary')
            p.add_argument('--to', help='Select only the cut into this shot ID')
        if name == 'compare':
            p.add_argument('revised', type=Path, help='Revised preview video')
            p.add_argument('--threshold', type=float, default=2.5, help='Global mean absolute RGB error threshold (0-255)')
        if name == 'revise':
            p.add_argument('--shots', nargs='+', required=True)
            p.add_argument('--intent', required=True)
    opts = parser.parse_args(args)
    if opts.cmd == 'inspect':
        from media import inspect
        return inspect(opts.source, opts.target)
    if opts.cmd == 'revise':
        return revise(opts.source, opts.target, opts.shots, opts.intent)
    film = read(opts.source)
    check = validate(film, opts.source.parent,
                     files=opts.cmd == 'preview' or getattr(opts, 'files', False))
    if opts.cmd == 'check':
        return check
    if opts.cmd == 'sheet':
        return sheet(film, opts.target)
    if opts.cmd == 'seams':
        from media import seams
        return seams(film, opts.target, opts.output, opts.to)
    if opts.cmd == 'compare':
        from media import compare
        return compare(film, opts.target, opts.revised, opts.threshold)
    from media import preview, audit
    if opts.cmd == 'preview':
        return preview(film, opts.source.parent, opts.target)
    return audit(film, opts.target)


if __name__ == '__main__':
    try:
        print(json.dumps(run(), ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError, subprocess.SubprocessError) as exc:
        print(json.dumps({'error': str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
