"""The stars the eye cannot see: 300,000 real ones down to magnitude 10, for zooming in and for the journey.

    pip install numpy pandas scipy pillow
    python3 scripts/build_deep.py athyg_32_reduced_m10.csv.gz                     # web/public/data/deep.bin
    python3 scripts/build_deep.py --photo athyg_v32-1.csv.gz athyg_v32-2.csv.gz   # sharpens milkyway.jpg

Source: AT-HYG 3.2 by David Nash (astronexus), CC BY-SA 4.0. It joins Tycho-2 with Gaia, Hipparcos and others.
https://codeberg.org/astronexus/athyg

deep.bin holds one column after the other, for n stars, little endian:
    Int16 x 3 n   direction (J2000 unit vector x 32767)
    Int16 x 3 n   proper motion vector (rad per year / 5e-5 x 32767)
    Uint8 x n     magnitude x 25
    Uint8 x n     (B-V + 0.5) x 90
"""
import json, sys
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path(__file__).resolve().parents[1] / 'web' / 'public' / 'data'
MAS = np.pi / 180 / 3600 / 1000
COLUMNS = ['hip', 'ra', 'dec', 'mag', 'ci', 'pm_ra', 'pm_dec']


def directions(d):
    a, b = np.radians(d.ra.to_numpy() * 15), np.radians(d.dec.to_numpy())
    u = np.column_stack([np.cos(b) * np.cos(a), np.cos(b) * np.sin(a), np.sin(b)])
    east = np.column_stack([-np.sin(a), np.cos(a), np.zeros(len(a))])
    north = np.column_stack([-np.sin(b) * np.cos(a), -np.sin(b) * np.sin(a), np.cos(b)])
    # pm_ra is measured along the sky already (it includes the cosine of the declination)
    w = east * (d.pm_ra.fillna(0).to_numpy() * MAS)[:, None] + north * (d.pm_dec.fillna(0).to_numpy() * MAS)[:, None]
    return u, w


def stars(path):
    from scipy.spatial import cKDTree
    d = pd.read_csv(path, usecols=COLUMNS, low_memory=False)
    d = d[(d.mag > 5) & (d.mag <= 10)].sort_values('mag')
    u, w = directions(d)
    # leave out what the main catalogue draws already: the same place within 20 arc seconds, about as bright
    main = np.fromfile(DATA / 'stars.bin', '<f4').reshape(-1, 8)
    gap, near = cKDTree(main[:, :3]).query(u)
    known = (gap < 1e-4) & (np.abs(main[near, 6] - d.mag.to_numpy()) < 1.5)
    keep = ~known & (d.mag.to_numpy() > 6.2)
    d, u, w = d[keep], u[keep], w[keep]
    out = np.rint(u * 32767).astype('<i2').tobytes() + np.rint(np.clip(w / 5e-5, -1, 1) * 32767).astype('<i2').tobytes()
    out += np.rint(d.mag.to_numpy() * 25).clip(0, 255).astype('u1').tobytes()
    out += np.rint((d.ci.fillna(0.6).to_numpy() + 0.5) * 90).clip(0, 255).astype('u1').tobytes()
    (DATA / 'deep.bin').write_bytes(out)
    print(f'{len(d):,} stars, {known.sum():,} were known, {len(out) / 1e6:.1f} MB')


# The panorama is turned by 3.8 degrees against the sky. Measured on the blurs that 52 bright stars left in it: with this
# rotation each lies on its catalogue place to 0.11 degrees (rms). It turns a J2000 direction into the one to look up.
TURNED = np.array([[0.99844517, 0.03964878, 0.03918182], [-0.03825921, 0.9986335, -0.03560013], [-0.04053978, 0.03404571, 0.99859772]])


def straightened(img):
    from scipy import ndimage as ndi
    h, w = img.shape[:2]
    smooth = [ndi.spline_filter(img[..., c], order=3, mode='grid-wrap').astype(np.float32) for c in range(3)]
    out = np.empty_like(img)
    ra = (np.arange(w) + .5) / w * 2 * np.pi
    for top in range(0, h, 256):
        rows = np.arange(top, min(h, top + 256))
        dec = (.5 - (rows + .5) / h) * np.pi
        a, b = np.meshgrid(ra, dec)
        v = TURNED @ np.stack([np.cos(b) * np.cos(a), np.cos(b) * np.sin(a), np.sin(b)]).reshape(3, -1)
        x = (np.arctan2(v[1], v[0]) / (2 * np.pi) % 1) * w - .5
        y = (.5 - np.arcsin(np.clip(v[2], -1, 1)) / np.pi) * h - .5
        for c in range(3):
            out[rows[0]:rows[-1] + 1, :, c] = ndi.map_coordinates(smooth[c], [y, x], order=3, mode='grid-wrap', prefilter=False).reshape(len(rows), w)
    return np.clip(out, 0, 1)


def without_bright_stars(img):
    """The photograph still has a blur where each bright star was. In 14,000 years Vega moves more than a degree, and
    the blur would stay behind. So those spots are filled in from the ground around them."""
    from scipy import ndimage as ndi
    h, w = img.shape[:2]
    main = np.fromfile(DATA / 'stars.bin', '<f4').reshape(-1, 8)
    for x, y, z, *_, mag, _ in main[main[:, 6] < 3.6]:
        dec, ra = np.degrees(np.arcsin(z)), np.degrees(np.arctan2(y, x)) % 360
        cx, cy, stretch = ra / 360 * w, (90 - dec) / 180 * h, 1 / max(.12, np.cos(np.radians(dec)))
        r = 6 + 2.3 * (3.6 - mag)
        rows = np.arange(max(0, int(cy - 3 * r)), min(h, int(cy + 3 * r) + 1))
        cols = np.arange(int(cx - 3 * r * stretch), int(cx + 3 * r * stretch) + 1)
        part = img[np.ix_(rows, cols % w)]
        far = np.hypot((cols[None] - cx) / stretch, rows[:, None] - cy) / r
        keep = np.clip((far - 1) / .5, 0, 1).astype(np.float32)
        sigma = (r * .7, r * .7 * stretch)
        around = np.stack([ndi.gaussian_filter(part[..., c] * keep, sigma) for c in range(3)], -1) / (ndi.gaussian_filter(keep, sigma)[..., None] + 1e-4)
        img[np.ix_(rows, cols % w)] = part * keep[..., None] + around * (1 - keep[..., None])
    return img


def photo(paths):
    """The photograph is sharp to about a quarter of a degree. Below that the real thing is stars too faint to draw one by
    one, so two million of them are added where they are, and the dust lanes get their contrast back."""
    from PIL import Image
    from scipy import ndimage as ndi
    source = DATA.parents[2] / 'scripts' / 'milkyway_soft.jpg'  # what build_milkyway.py writes
    img = np.array(Image.open(source).convert('RGB'), np.float32) / 255
    h, w = img.shape[:2]
    img = without_bright_stars(straightened(img))
    blur = lambda a, s: np.stack([ndi.gaussian_filter(a[..., c], (s, s), mode=('nearest', 'wrap')) for c in range(3)], -1)
    fine, mid, wide = blur(img, 2.0), blur(img, 7.0), blur(img, 26.0)
    light = wide @ np.array([.3, .59, .11], np.float32)
    band = np.clip((light - .06) / .14, 0, 1)[..., None]
    # away from the band the photograph holds nothing but its own noise, which runs into streaks at the galactic poles
    calm = np.clip((light - .035) / .035, 0, 1)[..., None]
    img = wide + calm * (img - wide)
    img = np.clip(img + band * (.45 * (img - fine) + .85 * (fine - mid) + .45 * (mid - wide)), 0, 1)
    grain = np.zeros((h, w, 3), np.float32)
    n = 0
    names = pd.read_csv(paths[0], nrows=0).columns  # the second file goes on without a header
    for i, p in enumerate(paths):
        for d in pd.read_csv(p, names=names, skiprows=0 if i else 1, usecols=COLUMNS, chunksize=400000, low_memory=False):
            d = d[(d.mag > 10) & (d.mag < 12.6)]
            n += len(d)
            x, y = d.ra.to_numpy() / 24 * w - .5, (90 - d.dec.to_numpy()) / 180 * h - .5
            flux = 10 ** (-.4 * .62 * (d.mag.to_numpy() - 10))
            t = np.clip((d.ci.fillna(.6).to_numpy() + .35) / 2.2, 0, 1)
            tint = np.column_stack([.80 + .25 * t, .88 + .02 * t, 1.05 - .45 * t])
            x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
            fx, fy = x - x0, y - y0
            for dx, dy, part in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
                for c in range(3):
                    np.add.at(grain[..., c], ((y0 + dy).clip(0, h - 1), (x0 + dx) % w), flux * part * tint[:, c])
    # Round points on the sky. Towards the poles a degree of right ascension is more pixels wide, so a star is as well
    for c in range(3):
        grain[..., c] = ndi.gaussian_filter1d(grain[..., c], .42, axis=0, mode='nearest')
    for row in range(h):
        stretch = min(40, 1 / max(.02, np.cos(np.radians(90 - (row + .5) / h * 180))))
        grain[row] = ndi.gaussian_filter1d(grain[row], .42 * stretch, axis=0, mode='wrap') * stretch
    out = np.clip(img + grain * .2, 0, 1)
    Image.fromarray((out * 255 + .5).astype(np.uint8)).save(DATA / 'milkyway.jpg', quality=84, subsampling=0, optimize=True, progressive=True)
    print(f'{n:,} faint stars in the photograph, {(DATA / "milkyway.jpg").stat().st_size / 1e6:.1f} MB')


if __name__ == '__main__':
    if sys.argv[1] == '--photo':
        photo(sys.argv[2:])
    else:
        stars(sys.argv[1])
