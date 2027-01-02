#!/usr/bin/env python3
"""Remixes of goblin-08-neon with monocle and/or top hat, on calmer backgrounds."""
import math
import os

from generate import (EAR_L, EAR_R, HEAD, EYE_L, EYE_R, MOUTH, TUSK_L, TUSK_R,
                      OUT, glow, svg)

G, PINK, YEL, GOLDN, CYAN = "#3dff8f", "#ff3dc8", "#ffe14d", "#ffc94a", "#3de0ff"


def neon_goblin(main=G, mouth=PINK, eye=YEL, tooth=YEL, bg="#07040f", body=None, w=9):
    s = f'fill="none" stroke="{main}" stroke-width="{w}" stroke-linejoin="round" stroke-linecap="round"'
    fill = body or bg
    return (
        f'<path d="{EAR_L}" fill="{body or "none"}" stroke="{main}" stroke-width="{w}" stroke-linejoin="round"/>'
        f'<path d="{EAR_R}" fill="{body or "none"}" stroke="{main}" stroke-width="{w}" stroke-linejoin="round"/>'
        f'<path d="{HEAD}" fill="{fill}" stroke="{main}" stroke-width="{w}" stroke-linejoin="round"/>'
        f'<path d="M184 230 L244 248" {s}/><path d="M328 230 L268 248" {s}/>'
        f'<path d="{EYE_L}" fill="{eye}"/><path d="{EYE_R}" fill="{eye}"/>'
        f'<ellipse cx="217" cy="263" rx="4" ry="9" fill="{fill}"/><ellipse cx="295" cy="263" rx="4" ry="9" fill="{fill}"/>'
        f'<path d="M256 252 C266 272 280 294 278 312 C276 324 262 328 250 322" {s}/>'
        f'<path d="{MOUTH}" fill="{fill}" stroke="{mouth}" stroke-width="{w-1}" stroke-linejoin="round"/>'
        f'<rect x="250" y="340" width="12" height="10" fill="{tooth}"/>'
        f'<path d="{TUSK_L}" fill="{fill}" stroke="{mouth}" stroke-width="5" stroke-linejoin="round"/>'
        f'<path d="{TUSK_R}" fill="{fill}" stroke="{mouth}" stroke-width="5" stroke-linejoin="round"/>'
    )


def monocle(col=GOLDN):
    """In goblin coordinates (right eye at 295,263)."""
    return (f'<circle cx="295" cy="263" r="32" fill="#fff" fill-opacity=".07" stroke="{col}" stroke-width="7"/>'
            f'<path d="M323 279 C348 302 352 340 334 382" fill="none" stroke="{col}" stroke-width="4" '
            'stroke-linecap="round" stroke-dasharray="1 9"/>')


def top_hat(line=PINK, band=GOLDN, fill="#07040f", tilt=0, dx=0, w=8):
    """Final (icon) coordinates; sits on the head when the goblin is placed with place()."""
    s = f'stroke="{line}" stroke-width="{w}" stroke-linejoin="round" stroke-linecap="round"'
    return (
        f'<g transform="translate({dx} 0) rotate({tilt} 256 182)">'
        f'<path d="M188 182 L198 74 Q256 62 314 74 L324 182 Z" fill="{fill}" {s}/>'
        f'<path d="M194 146 L318 146 M192 170 L320 170" stroke="{band}" stroke-width="{w}" stroke-linecap="round"/>'
        f'<path d="M140 184 Q256 204 372 184" fill="none" {s}/>'
        '</g>'
    )


def place(body, with_hat):
    """Goblin full size, or shrunk and moved down to leave room for a hat."""
    if not with_hat:
        return f'<g transform="translate(0 6)">{body}</g>'
    return f'<g transform="translate(256 290) scale(.86) translate(-256 -262)">{body}</g>'


def icon(bg_svg, gob, hat="", defs="", std=6, mon=GOLDN):
    inner = gob + (monocle(mon) if mon else "")
    return svg(
        bg_svg + f'<g filter="url(#ng)">{place(inner, bool(hat))}{hat}</g>',
        glow("ng", std) + defs,
    )


def radial(id_, c0, c1, cx=".5", cy=".5"):
    return (f'<radialGradient id="{id_}" cx="{cx}" cy="{cy}" r=".75"><stop offset="0" stop-color="{c0}"/>'
            f'<stop offset="1" stop-color="{c1}"/></radialGradient>')


icons = {}

# 1 noir: flat black, soft green aura, monocle only
icons["neon-01-noir-monocle"] = icon(
    '<rect width="512" height="512" fill="#07040f"/><rect width="512" height="512" fill="url(#aura)"/>',
    neon_goblin(), defs=radial("aura", "#0f3a24", "#07040f"))

# 2 site colours + thin gold ring, hat + monocle
icons["neon-02-site-ring"] = icon(
    '<rect width="512" height="512" fill="#0d1117"/>'
    '<circle cx="256" cy="256" r="234" fill="none" stroke="#c8a45c" stroke-width="6" opacity=".7"/>',
    neon_goblin(bg="#0d1117"), top_hat(line=G, band=GOLDN, fill="#0d1117"))

# 3 velvet purple, magenta hat + gold monocle
icons["neon-03-velvet"] = icon(
    '<rect width="512" height="512" fill="url(#vel)"/>',
    neon_goblin(bg="#1a0d2e"), top_hat(fill="#1a0d2e"),
    defs=radial("vel", "#3b1a5e", "#0e0619", cy=".45"))

# 4 emerald with gold dust, rakish tilted hat, no monocle
dust = "".join(
    f'<circle cx="{x}" cy="{y}" r="{r}" fill="#ffc94a" opacity="{o}"/>'
    for x, y, r, o in [(70, 90, 3, .6), (440, 70, 2, .5), (462, 300, 3, .4), (54, 330, 2, .5),
                       (100, 460, 3, .4), (420, 450, 2, .5), (380, 110, 2, .35), (130, 180, 2, .35)])
icons["neon-04-emerald-tilt"] = icon(
    f'<rect width="512" height="512" fill="url(#em)"/>{dust}',
    neon_goblin(bg="#06170f"), top_hat(line=PINK, fill="#06170f", tilt=-12, dx=14), mon=None,
    defs=radial("em", "#0f3d27", "#041009", cy=".45"))

# 5 spotlight from above, filled dark-green body, hat + monocle
icons["neon-05-spotlight"] = icon(
    '<rect width="512" height="512" fill="#050407"/>'
    '<path d="M196 0 L316 0 L470 512 L42 512 Z" fill="url(#beam)"/>'
    '<ellipse cx="256" cy="470" rx="190" ry="26" fill="#fff" opacity=".06"/>',
    neon_goblin(body="#143d24", bg="#143d24"), top_hat(line=G, band=PINK, fill="#0b0b10"),
    defs='<linearGradient id="beam" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".16"/>'
         '<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')

# 6 all-gold neon on black
icons["neon-06-gold"] = icon(
    '<rect width="512" height="512" fill="#0a0804"/><rect width="512" height="512" fill="url(#gaura)"/>',
    neon_goblin(main=GOLDN, mouth=GOLDN, eye="#fff3c0", tooth="#fff3c0", bg="#0a0804"),
    top_hat(line=GOLDN, band="#fff3c0", fill="#0a0804"), mon="#fff3c0",
    defs=radial("gaura", "#2b2208", "#0a0804"))

# 7 faint candlestick chart behind, hat + monocle
def ghost_candle(x, hi, top, bot, lo, col):
    return (f'<line x1="{x+14}" y1="{hi}" x2="{x+14}" y2="{lo}" stroke="{col}" stroke-width="4"/>'
            f'<rect x="{x}" y="{top}" width="28" height="{bot-top}" rx="3" fill="{col}"/>')
chart = "".join(ghost_candle(x, *v) for x, *v in [
    (30, 330, 350, 420, 440, "#f85149"), (74, 300, 316, 380, 400, "#3fb950"), (118, 310, 330, 360, 380, "#f85149"),
    (384, 200, 220, 300, 320, "#3fb950"), (428, 150, 166, 240, 262, "#3fb950"), (472, 100, 118, 190, 210, "#3fb950")])
icons["neon-07-chart"] = icon(
    f'<rect width="512" height="512" fill="#0d1117"/><g opacity=".22">{chart}</g>',
    neon_goblin(bg="#0d1117"), top_hat(line=PINK, band=GOLDN, fill="#0d1117"))

# 8 cyan variant with pink halo ring, tilted hat + monocle
icons["neon-08-cyan-halo"] = icon(
    '<rect width="512" height="512" fill="#060812"/>'
    f'<circle cx="256" cy="268" r="206" fill="none" stroke="{PINK}" stroke-width="5" opacity=".55" filter="url(#ng)"/>',
    neon_goblin(main=CYAN, mouth=PINK, bg="#060812"),
    top_hat(line=PINK, band=CYAN, fill="#060812", tilt=10, dx=-10))

# 1 without a background (the installed site/PWA icon): goblin only, enlarged to fill the canvas.
# The face keeps its dark fill so it stays readable on light browser tabs.
icons["neon-01-noir-monocle-transparent"] = svg(
    '<g filter="url(#ng)" transform="translate(256 256) scale(1.18) translate(-256 -266)">'
    + neon_goblin() + monocle(GOLDN) + '</g>',
    glow("ng", 6))

for name, s in icons.items():
    with open(os.path.join(OUT, name + ".svg"), "w") as f:
        f.write(s)
print(len(icons), "neon remixes written")
