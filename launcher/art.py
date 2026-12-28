"""An original night-side horizon and orbit mark. No game imagery or external fonts."""
from functools import lru_cache
import math
import random
import struct
import zlib


def png(w, h, pixels):
    def chunk(label, data):
        return struct.pack('>I', len(data)) + label + data + struct.pack('>I', zlib.crc32(label + data))

    rows = b''.join(b'\0' + pixels[y*w*4:(y+1)*w*4] for y in range(h))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>2I5B', w, h, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(rows, 6)) + chunk(b'IEND', b''))


@lru_cache(maxsize=6)
def icon(size):
    """A tilted orbital ring and a bright conjunction on a rounded midnight tile."""
    def pixel(x, y):
        if math.hypot(max(abs(x)-.6, 0), max(abs(y)-.6, 0)) > .38:
            return 0, 0, 0, 0
        u, v = .87*x - .493*y, .493*x + .87*y
        planet = math.hypot(x, y)
        if math.hypot(u - .69, v + .166) < .097:
            return 240, 254, 255, 255
        if abs(math.hypot(u, v * 3) - .846) < .064 and (planet > .56 or v > 0):
            return 240, 254, 255, 255
        if planet < .56:
            if math.hypot(x - .18, y - .15) > .485:
                return 88, 240, 210, 255
            return 10, 56, 67, 255
        return 7, 19, 31, 255

    raw = bytearray()
    samples = 3 if size <= 64 else 2
    for j in range(size):
        for i in range(size):
            colors = [pixel(2*(i+(a+.5)/samples)/size - 1, 2*(j+(b+.5)/samples)/size - 1)
                      for b in range(samples) for a in range(samples)]
            raw.extend(sum(parts)//len(colors) for parts in zip(*colors))
    return png(size, size, bytes(raw))


def ico():
    sizes = [16, 24, 32, 48, 64, 128, 256]
    offset = 6 + 16 * len(sizes)
    entries = bytearray(struct.pack('<HHH', 0, 1, len(sizes)))
    data = bytearray()
    for size in sizes:
        image = icon(size)
        entries.extend(struct.pack('<4BHHII', size % 256, size % 256, 0, 0,
                                   1, 32, len(image), offset + len(data)))
        data.extend(image)
    return bytes(entries + data)


@lru_cache(maxsize=1)
def horizon(width, height):
    """Rasterize in the launcher so packaging needs no artwork or image libraries."""
    rand = random.Random(1997)
    w, h = width, height
    pixels = bytearray(w*h*3)
    sky = []
    for i in range(w):
        x = (i+.5)/w
        limb = .505 + (x-.856)**2 * 3.1
        sky.append(limb)
        fade = min(1, max(0, (x-.20)*1.96))
        bright = .45 + .55 * math.exp(-((x-.75)/.128)**2)
        if fade:
            wave = math.sin(86*x) + .8*math.cos(53*x+.72)
        for j in range(h):
            light = 0
            y = (j+.5)/h
            d = limb-y
            r, g, b = 7, 16, 26
            if fade:
                a = fade * bright
                if d >= 0:
                    light = a*(.28*math.exp(-1.7*d)+.78*math.exp(-13*d))
                    r += 6*light
                    g += 119*light
                    b += 147*light
                else:
                    bands = .51+.25*math.sin(68*d+wave)+.24*rand.random()
                    light = a*(.5+bands)*math.exp(9*d)
                    r += 15*light
                    g += 62*light
                    b += 75*light
                rim = a*math.exp(-abs(d)*107)
                r += 178*rim
                g += 212*rim
                b += 227*rim
                grain = (rand.random()-.5)*6*fade
                r, g, b = r+grain, g+grain, b+grain
            k = (j*w+i)*3
            pixels[k] = max(0, min(255, int(r)))
            pixels[k+1] = max(0, min(255, int(g)))
            pixels[k+2] = max(0, min(255, int(b)))

    def point(i, j, color, amount):
        if 0 <= i < w and 0 <= j < h:
            k = (j*w+i)*3
            for channel in range(3):
                pixels[k+channel] = min(255, pixels[k+channel]+int(amount*color[channel]))

    for n in range(450):
        x, y = rand.randrange(w), rand.randrange(h)
        if y/h > sky[x]:
            continue
        alpha = rand.random()**3 * min(1, max(0, (x/w-.22)*2))
        point(x, y, (166, 219, 236), alpha)
        if n % 7 == 0:
            for k in (1, 2, -1, -2):
                point(x+k, y, (99, 181, 235), .5*alpha/abs(k))
                point(x, y+k, (99, 181, 235), .5*alpha/abs(k))
    for n in range(116):
        x = rand.uniform(.48, 1.05)
        depth = rand.uniform(.035, .59)**1.3
        size = rand.uniform(.002, .021)
        tilt = rand.uniform(-1, 1)
        for _ in range(rand.randrange(12, 130)):
            dx = rand.gauss(0, size)
            i = int((x+dx)*w)
            if 0 <= i < w:
                d = depth + rand.gauss(0, size*.81) + tilt*dx
                if d > .014:
                    y = int((sky[i]+d)*h)
                    power = rand.random()**4 * max(.18, 1-d*1.6)
                    point(i, y, (255, 190, 108), power)
                    point(i+1, y, (166, 115, 67), power*.54)
    return f'P6\n{width} {height}\n255\n'.encode() + pixels
