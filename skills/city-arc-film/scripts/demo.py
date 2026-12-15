#!/usr/bin/env python3
"""Build an original synthetic fixture. Pillow is only required here; no downloads."""
from array import array
import json
from math import cos, sin, pi, exp
from pathlib import Path
import random
import subprocess as sp
import sys
import wave

from PIL import Image, ImageDraw
from media import preview
from timeline import read, sheet, validate

WIDTH, HEIGHT = 960, 540
S = 2
SIZE = WIDTH*S, HEIGHT*S
RNG = random.Random(95)
RIPPLES = [(RNG.random(), RNG.random(), RNG.random(), RNG.random()) for _ in range(580)]


def color(a, b, t):
    t = max(0, min(1, t))
    return tuple(round(x*(1-t) + y*t) for x, y in zip(a, b))


class Canvas:
    def __init__(self, background, size=SIZE):
        self.im = Image.new('RGB', size, background)
        self.pen = ImageDraw.Draw(self.im)

    def stroke(self, pts, ink, width=1):
        self.pen.line([(round(x*S), round(y*S)) for x, y in pts], ink, round(width*S))

    def fill(self, pts, ink):
        self.pen.polygon([(round(x*S), round(y*S)) for x, y in pts], ink)

    def disk(self, x, y, r, ink):
        self.pen.ellipse(tuple(round(z*S) for z in (x-r, y-r, x+r, y+r)), ink)

    def gradient(self, top, low, a, b):
        for j in range(round(S*top), round(S*low)):
            self.pen.line((0, j, SIZE[0], j), color(a, b, (j/S-top)/(low-top)))


def sea(c, t, enclosed):
    horizon = 355 if not enclosed else 348
    c.gradient(0, horizon, (21, 63, 85) if enclosed else (147, 78, 73),
               (246, 205, 145) if enclosed else (255, 163, 96))
    if not enclosed:
        cy = (.76 - .11*t)*HEIGHT
        r = .42*HEIGHT
        c.disk(480, cy, r, '#ffe4a3')
        for j in range(12):
            y = 120 + j*17
            x = (-80 + j*219) % 1190 - t*46
            c.stroke([(x-130, y), (x, y), (x+42, y-2)], '#f4b27d', .75)
    else:
        c.disk(495, 309, 32, '#f9e1a0')
    for layer, ink in enumerate(['#bc7963', '#885965', '#3a4b61']):
        base = horizon - (2-layer)*17
        pts = [(x, base - (21+layer*4)*(1+sin(x/81+layer*1.7))
                - 6*sin(x/29-layer) - 3*sin(x/11) + 31*exp(-((x-498)/142)**2))
               for x in range(-10, 977, 6)]
        c.fill(pts + [(970, horizon+55), (-10, horizon+55)], ink)
    x = 562 if enclosed else 642
    y = horizon-3
    c.fill([(x-13,y), (x-7,y-78), (x+7,y-78), (x+13,y)], '#efe4be')
    c.fill([(x+3,y-78), (x+7,y-78), (x+13,y), (x+6,y)], '#a26751')
    for z in (19, 43):
        c.stroke([(x-9,y-z), (x+9,y-z)], '#b84034', 8)
    for z in (79, 97):
        c.stroke([(x-12,y-z), (x+12,y-z)], '#123146', 4)
    c.stroke([(x,y-96), (x,y-80)], '#ffef97', 13)
    c.fill([(x-12,y-97), (x,y-108), (x+12,y-97)], '#123146')
    c.fill([(x-96,y+4), (x-34,y-7), (x+15,y-10), (x+81,y+4)], '#123146')
    c.gradient(horizon, HEIGHT, (62, 123, 131), (7, 42, 62))
    for a, b, z, phase in RIPPLES:
        x = ((a*1050 - 60*t*(1+b) + 60) % 1050) - 60
        y = horizon + b*(HEIGHT-horizon) + 2*sin(t*10 + 50*phase)
        extent = (3 + 38*z)*(b+.5)*(.85+.15*cos(t*7+phase*10))
        bright = abs(x-495) < 50 + z*(128 if not enclosed else 45)
        ink = color((206, 115, 72), (255, 231, 161), z) if bright else color(
            (14, 61, 80), (120, 168, 164), z)
        c.stroke([(x-extent,y), (x,y+.5), (x+extent,y-.5)], ink, 1+b*1.5)


def gauge(c, t):
    x, y, r = 480, .65*HEIGHT, .42*HEIGHT
    c.gradient(0, HEIGHT, (23, 73, 87), (8, 36, 48))
    for i in range(42):
        z = i*29 - 130
        c.stroke([(z, 0), (z+95, HEIGHT)], '#1a4550', 1)
    for delta, ink in [(91,'#082334'), (82,'#bd7651'), (78,'#f5c782'), (73,'#6b4240'),
                       (63,'#122d3f'), (42,'#ba7653'), (37,'#092d3c'), (18,'#ce8c54'),
                       (7,'#f8c582'), (0,'#f9e8c0'), (-30,'#e9cea1'), (-32,'#f9e8c0'),
                       (-71,'#bd7a57'), (-75,'#f9e8c0')]:
        c.disk(x, y, r+delta, ink)

    def pos(deg, length):
        z = deg*pi/180
        return x+sin(z)*length, y-cos(z)*length

    for i in range(-180, 180, 2):
        major = not i % 10
        c.stroke([pos(i,r-3), pos(i,r-(26 if major else 13))],
                 '#153e4d' if i < 50 else '#bb4b32', 3 if major else 1)
        if i % 30 == 0:
            cx, cy = pos(i, r+54)
            c.disk(cx, cy, 8, '#b97d54')
            c.disk(cx-1, cy-1, 6, '#f4bd74')
            c.stroke([(cx-4,cy+2),(cx+4,cy-2)], '#623f39', 1.5)
            c.disk(*pos(i, r-48), 5, '#153e4d')
    for k in range(5):
        c.stroke([(x+j, y+62+k*6+2*sin(j*.16)) for j in range(-45,46)], '#57939a', 1.5)
    for i in range(7):
        a = -100 + t*185 + i*3
        c.stroke([pos(a,r+20),pos(a,r+33)], '#eab475', 9)
    angle = -70+123*t + 5*sin(t*3*pi)*(1-t)
    c.fill([pos(angle,r-9),pos(angle-90,11),pos(angle,-72),pos(angle+90,11)], '#b1392c')
    c.stroke([pos(angle,25),pos(angle,170)], '#ef8f4d', 2)
    for rr, ink in [(26,'#122d3f'),(18,'#b87b4d'),(14,'#f7be70'),(6,'#703c36')]:
        c.disk(x,y,rr,ink)


def gate(c, t):
    x, y, r = 480, (.65+.01*t)*HEIGHT, (.42+.14*t)*HEIGHT
    c.gradient(0, HEIGHT, (39,65,74), (10,27,43))
    for i in range(11):
        z = i*61-32*t
        c.stroke([(0,z), (WIDTH,z)], '#0c2431', 3)
        for j in range(7):
            a = j*171 - (i%2)*81
            c.stroke([(a,z),(a,z+60)], '#0c2431', 3)
    scene = Canvas('#232c38')
    sea(scene, t, True)
    mask = Image.new('L', SIZE)
    pen = ImageDraw.Draw(mask)
    pen.ellipse(tuple(round(z*S) for z in (x-r,y-r,x+r,y+r)), fill=255)
    pen.rectangle(tuple(round(z*S) for z in (x-r,y,x+r,HEIGHT)), fill=255)
    c.im.paste(scene.im, (0,0), mask)

    def p(a, dist):
        return x + cos(a)*dist, y + sin(a)*dist

    for j in range(21):
        start = pi + j*pi/21 + .004
        end = start + pi/21 - .008
        outer = r + (113 if j == 10 else 86) * (1+.18*t)
        ink = ['#4a5b5d', '#485256', '#374f59', '#415964'][j % 4]
        c.fill([p(start,r), p(start,outer), p(end,outer), p(end,r)], ink)
        c.fill([p(start,r), p(start,r+18), p(end,r+18), p(end,r)], '#ad7652')
        c.stroke([p(start,r),p(end,r)], '#ffca7b', 2.5)
    for sign in (-1, 1):
        a = x+sign*r
        c.stroke([(a+sign*8,y),(a+sign*8,HEIGHT)], '#aa6a40', 17)
        c.stroke([(a,y),(a,HEIGHT)], '#ffca7b', 2.5)


def clip(shot, path):
    cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-n', '-f', 'rawvideo', '-s', '960x540',
           '-pix_fmt', 'rgb24', '-r', '24', '-i', 'pipe:0', '-an', '-c:v', 'libx264',
           '-threads', '2', '-crf', '12', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', str(path)]
    with sp.Popen(cmd, stdin=sp.PIPE) as enc:
        for i in range(shot['frames']):
            f = i/(shot['frames']-1)
            t = f*f*(3-2*f)
            c = Canvas('#112d42')
            if shot['id'] == 'rise':
                sea(c, t, False)
            elif shot['id'] == 'dial':
                gauge(c, t)
            else:
                gate(c, t)
            enc.stdin.write(c.im.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS).tobytes())
        enc.stdin.close()
        if enc.wait():
            raise RuntimeError('demo source render failed')


def score(path):
    rate = 48000
    notes = [(0,146.832), (.48,220), (40/24,293.665), (2.65,440), (88/24,329.628),
             (4.10,246.942), (4.45,220), (4.73,146.832)]
    pcm = array('h')
    noise = random.Random(812)
    hiss = 0
    for i in range(rate * 6):
        t = i/rate
        v = 0
        for start, hz in notes:
            d = t-start
            if d >= 0:
                p = 2*pi*hz*d
                v += (sin(p)+.35*sin(2.002*p)+.15*sin(3*p))*exp(-1.6*d)*(1-exp(-45*d))
        hiss = hiss*.95 + noise.uniform(-.08,.08)
        env = min(1, t*14, (6-t)*2)
        pcm.append(int(8500 * env * (v + hiss*(.5+.3*cos(3.2*t)))))
    if sys.byteorder != 'little':
        pcm.byteswap()
    with wave.open(str(path), 'wb') as out:
        out.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        out.writeframes(pcm.tobytes())


def main(folder):
    film = read(Path(__file__).resolve().parents[1] / 'assets' / 'tidelock.json')
    folder.mkdir(parents=True, exist_ok=False)
    (folder / 'media').mkdir()
    (folder / 'film.json').write_text(json.dumps(film, ensure_ascii=False, indent=2),
                                     encoding='utf-8')
    for shot in film['shots']:
        clip(shot, folder / shot['asset']['path'])
    score(folder / film['audio']['path'])
    validate(film, folder, files=True)
    sheet(film, folder / 'sheet.csv')
    print(json.dumps(preview(film, folder, folder / 'preview.mp4'), indent=2))


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('Usage: python demo.py NEW_OUTPUT_FOLDER')
    main(Path(sys.argv[1]))
