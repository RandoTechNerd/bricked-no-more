"""Generates assets/logo.svg: a 3D brick with NO MORE spray painted on it.

Letters are hand-drawn stroke paths (no font), roughed up with SVG filters.
Run:  python assets/make_logo.py
"""

import random
from pathlib import Path

random.seed(7)
OUT = Path(__file__).resolve().parent

# letter strokes in a 52 x 80 box
LETTERS = {
    "N": "M5,77 L7,5 L45,75 L47,3",
    "O": "M26,3 C46,3 50,30 49,44 C48,68 38,78 25,77 C9,76 3,60 4,40 C5,15 12,3 26,3 Z",
    "M": "M3,77 L6,5 L26,46 L45,4 L49,77",
    "R": "M7,77 L7,5 C30,1 46,10 44,25 C42,39 27,41 9,41 L45,77",
    "E": "M46,5 L7,5 L6,77 L47,77 M7,40 L37,40",
}
WORD = "NO MORE"
LW, GAP, SPACE = 52, 9, 22
# drips: (letter index in WORD, x in letter box, length)
DRIPS = [(0, 5, 34), (0, 47, 16), (3, 49, 40), (5, 6, 22), (5, 47, 30), (6, 7, 26), (6, 45, 14)]


def tag_group():
    parts, x, idx = [], 0, 0
    boxes = []
    for ch in WORD:
        if ch == " ":
            x += SPACE
            idx += 1
            continue
        parts.append(f'<path d="{LETTERS[ch]}" transform="translate({x},0)"/>')
        boxes.append((idx, x))
        x += LW + GAP
        idx += 1
    width = x - GAP
    drips = []
    xpos = dict(boxes)
    for i, lx, ln in DRIPS:
        if i in xpos:
            px = xpos[i] + lx
            drips.append(f'<path d="M{px},74 L{px + random.uniform(-1, 1):.1f},{78 + ln}"/>'
                         f'<circle cx="{px:.1f}" cy="{80 + ln}" r="4.2"/>')
    return "\n      ".join(parts), "\n      ".join(drips), width


def speckles(width, n=90):
    dots = []
    for _ in range(n):
        x = random.uniform(-14, width + 14)
        y = random.uniform(-14, 96)
        r = random.choice([0.8, 1.0, 1.3, 1.6, 2.0])
        o = random.uniform(0.35, 0.9)
        dots.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" opacity="{o:.2f}"/>')
    return "\n      ".join(dots)


def pits(n=70):
    # little holes and grains in the clay face (front face spans 90..550 x 150..330)
    out = []
    for _ in range(n):
        x, y = random.uniform(100, 540), random.uniform(160, 322)
        r = random.uniform(0.8, 2.6)
        c = random.choice(["#6e2014", "#7a2616", "#d9785b"])
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{c}" opacity="{random.uniform(.35, .8):.2f}"/>')
    return "\n    ".join(out)


letters, drips, width = tag_group()
scale = 0.98
tag_w = width * scale
tx = 320 - tag_w / 2
svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 680 400" width="680" height="400" role="img" aria-label="Bricked No More logo: a brick with NO MORE spray painted on it">
  <defs>
    <linearGradient id="front" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#c24a30"/><stop offset="1" stop-color="#9c3522"/>
    </linearGradient>
    <linearGradient id="top" x1="0" y1="1" x2="0" y2="0">
      <stop offset="0" stop-color="#d8643f"/><stop offset="1" stop-color="#e57b55"/>
    </linearGradient>
    <linearGradient id="side" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="#86301f"/><stop offset="1" stop-color="#6c2417"/>
    </linearGradient>
    <filter id="clay" x="0" y="0" width="100%" height="100%">
      <feTurbulence type="fractalNoise" baseFrequency=".9" numOctaves="3" seed="4" result="n"/>
      <feColorMatrix in="n" type="matrix" values="0 0 0 0 0.25  0 0 0 0 0.07  0 0 0 0 0.03  0 0 0 .55 -.12" result="tint"/>
      <feComposite in="tint" in2="SourceGraphic" operator="in"/>
    </filter>
    <filter id="rough" x="-10%" y="-20%" width="120%" height="140%">
      <feTurbulence type="fractalNoise" baseFrequency=".09" numOctaves="2" seed="11" result="t"/>
      <feDisplacementMap in="SourceGraphic" in2="t" scale="5" xChannelSelector="R" yChannelSelector="G"/>
    </filter>
    <filter id="mist" x="-20%" y="-40%" width="140%" height="180%">
      <feGaussianBlur stdDeviation="6"/>
    </filter>
    <filter id="shadow" x="-20%" y="-20%" width="140%" height="160%">
      <feGaussianBlur stdDeviation="9"/>
    </filter>
    <clipPath id="face"><path d="M90,150 L550,150 L550,330 L104,330 L90,316 Z"/></clipPath>
  </defs>

  <!-- ground shadow -->
  <ellipse cx="345" cy="352" rx="270" ry="20" fill="#000" opacity=".28" filter="url(#shadow)"/>

  <!-- brick: top, side, front (front has a chipped bottom-left corner) -->
  <path d="M90,150 L152,96 L612,96 L550,150 Z" fill="url(#top)"/>
  <path d="M550,150 L612,96 L612,274 L550,330 Z" fill="url(#side)"/>
  <path d="M90,150 L550,150 L550,330 L104,330 L90,316 Z" fill="url(#front)"/>
  <g filter="url(#clay)"><path d="M90,150 L152,96 L612,96 L612,274 L550,330 L104,330 L90,316 Z" fill="#fff"/></g>
  <!-- edges -->
  <path d="M90,150 L550,150 L612,96 M550,150 L550,330" fill="none" stroke="#f08a63" stroke-opacity=".5" stroke-width="2"/>
  <g clip-path="url(#face)">
    {pits()}
    <!-- crack -->
    <path d="M550,206 L532,214 L536,226 L518,240 L522,248" fill="none" stroke="#5a1a10" stroke-width="2.2" stroke-linecap="round" opacity=".8"/>
  </g>

  <!-- spray paint -->
  <g clip-path="url(#face)">
    <g transform="translate({tx:.1f},190) rotate(-5 {width / 2:.0f} 40) scale({scale})">
      <g fill="none" stroke="#fff35c" stroke-width="22" stroke-linecap="round" stroke-linejoin="round" opacity=".38" filter="url(#mist)">
      {letters}
      </g>
      <g fill="#fff35c" opacity=".8">
      {speckles(width)}
      </g>
      <g filter="url(#rough)">
        <g fill="none" stroke="#1d1a17" stroke-width="15" stroke-linecap="round" stroke-linejoin="round" opacity=".55" transform="translate(2.5,3)">
      {letters}
        </g>
        <g fill="none" stroke="#fff35c" stroke-width="12" stroke-linecap="round" stroke-linejoin="round">
      {letters}
        </g>
        <g fill="#fff35c" stroke="#fff35c" stroke-width="5" stroke-linecap="round">
      {drips}
        </g>
      </g>
    </g>
  </g>
</svg>
'''
(OUT / "logo.svg").write_text(svg, encoding="utf-8", newline="\n")
print("wrote", OUT / "logo.svg", "tag width", round(tag_w))
