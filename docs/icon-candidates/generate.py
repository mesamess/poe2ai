#!/usr/bin/env python3
"""Generate 20 candidate icons (10 goblin, 10 finance) for Arbitrage Intelligence.

Every icon is a full-bleed 512x512 SVG (works as a maskable PWA icon: key
content stays inside the central safe circle). Rendering to PNG is done by
render.sh with ImageMagick/librsvg.
"""
import math
import os

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "svg")
os.makedirs(OUT, exist_ok=True)

BG = "#0d1117"
GOLD = "#c8a45c"


def svg(body, defs=""):
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 512 512">'
        f"<defs>{defs}</defs>{body}</svg>\n"
    )


def glow(fid, std):
    return (
        f'<filter id="{fid}" x="-50%" y="-50%" width="200%" height="200%">'
        f'<feGaussianBlur stdDeviation="{std}" result="b"/>'
        '<feMerge><feMergeNode in="b"/><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
    )


# ---------------------------------------------------------------- goblin parts
EAR_L = "M166 226 C136 206 104 196 70 194 C92 226 120 262 162 284 C170 266 170 246 166 226 Z"
EAR_R = "M346 226 C376 206 408 196 442 194 C420 226 392 262 350 284 C342 266 342 246 346 226 Z"
INEAR_L = "M162 238 C140 224 118 216 98 214 C114 236 136 258 162 272 Z"
INEAR_R = "M350 238 C372 224 394 216 414 214 C398 236 376 258 350 272 Z"
HEAD = ("M256 138 C322 138 352 180 356 236 C360 300 330 360 290 384 "
        "C274 394 238 394 222 384 C182 360 152 300 156 236 C160 180 190 138 256 138 Z")
BROW_L = "M180 224 L246 244 L244 256 L178 237 Z"
BROW_R = "M332 224 L266 244 L268 256 L334 237 Z"
EYE_L = "M188 260 Q214 244 242 264 Q214 280 188 260 Z"
EYE_R = "M324 260 Q298 244 270 264 Q298 280 324 260 Z"
NOSE = ("M254 246 C262 262 280 290 280 310 C280 324 266 330 254 326 "
        "C246 323 242 316 246 312 C254 316 262 312 262 304 C262 288 252 268 254 246 Z")
MOUTH = "M204 330 Q256 348 308 330 Q256 376 204 330 Z"
TUSK_L = "M216 343 L232 347 L224 326 Z"
TUSK_R = "M296 343 L280 347 L288 326 Z"


def goblin(skin="#6aaa4f", shade="#457d33", eye="#f5d142", pupil="#1a1408",
           mouth="#2a140c", tooth="#f4ecd8", gold="#e8b53a", brow=None,
           outline=None, ow=0, wart=True, eye_filter="", extra=""):
    brow = brow or shade
    st = f' stroke="{outline}" stroke-width="{ow}" stroke-linejoin="round"' if outline else ""
    ef = f' filter="url(#{eye_filter})"' if eye_filter else ""
    parts = [
        f'<path d="{EAR_L}" fill="{skin}"{st}/>',
        f'<path d="{EAR_R}" fill="{skin}"{st}/>',
        f'<path d="{INEAR_L}" fill="{shade}"/>',
        f'<path d="{INEAR_R}" fill="{shade}"/>',
        f'<path d="{HEAD}" fill="{skin}"{st}/>',
    ]
    if wart:
        parts.append(f'<circle cx="320" cy="300" r="7" fill="{shade}"/>')
    parts += [
        f'<path d="{BROW_L}" fill="{brow}"/>',
        f'<path d="{BROW_R}" fill="{brow}"/>',
        f'<g{ef}><path d="{EYE_L}" fill="{eye}"/><path d="{EYE_R}" fill="{eye}"/></g>',
        f'<ellipse cx="217" cy="263" rx="5" ry="10" fill="{pupil}"/>',
        f'<ellipse cx="295" cy="263" rx="5" ry="10" fill="{pupil}"/>',
        f'<path d="{NOSE}" fill="{shade}"/>',
        f'<path d="{MOUTH}" fill="{mouth}"/>',
        f'<rect x="249" y="339" width="14" height="12" rx="2" fill="{gold}"/>',
        f'<path d="{TUSK_L}" fill="{tooth}"/>',
        f'<path d="{TUSK_R}" fill="{tooth}"/>',
        extra,
    ]
    return "".join(parts)


icons = {}

# G01 flat -------------------------------------------------------------------
icons["goblin-01-flat"] = svg(
    f'<rect width="512" height="512" fill="{GOLD}"/>'
    '<circle cx="256" cy="262" r="200" fill="#b8924a"/>'
    + goblin()
)

# G02 line art ---------------------------------------------------------------
def line_goblin(c, w, fill_bg):
    base = f'fill="none" stroke="{c}" stroke-linejoin="round" stroke-linecap="round"'
    s = f'{base} stroke-width="{w}"'
    s6 = f'{base} stroke-width="{w*0.6}"'
    return (
        f'<path d="{EAR_L}" {s}/><path d="{EAR_R}" {s}/>'
        f'<path d="{HEAD}" fill="{fill_bg}" stroke="{c}" stroke-width="{w}" stroke-linejoin="round"/>'
        f'<path d="M140 232 C124 224 112 220 100 218" {s6}/>'
        f'<path d="M372 232 C388 224 400 220 412 218" {s6}/>'
        f'<path d="{BROW_L}" fill="{c}"/><path d="{BROW_R}" fill="{c}"/>'
        f'<path d="{EYE_L}" fill="{c}"/><path d="{EYE_R}" fill="{c}"/>'
        f'<ellipse cx="217" cy="263" rx="4" ry="9" fill="{fill_bg}"/>'
        f'<ellipse cx="295" cy="263" rx="4" ry="9" fill="{fill_bg}"/>'
        f'<path d="M256 250 C266 270 280 294 278 312 C276 324 262 328 250 322" {s}/>'
        f'<path d="{MOUTH}" {s}/>'
        f'<rect x="250" y="340" width="12" height="11" fill="{c}"/>'
        f'<path d="{TUSK_L}" fill="{fill_bg}" stroke="{c}" stroke-width="{w*0.5}" stroke-linejoin="round"/>'
        f'<path d="{TUSK_R}" fill="{fill_bg}" stroke="{c}" stroke-width="{w*0.5}" stroke-linejoin="round"/>'
    )

icons["goblin-02-line"] = svg(
    f'<rect width="512" height="512" fill="{BG}"/>'
    f'<circle cx="256" cy="262" r="214" fill="none" stroke="{GOLD}" stroke-width="4" opacity=".35"/>'
    + line_goblin(GOLD, 12, BG)
)

# G03 pixel art --------------------------------------------------------------
PIX_G = [
    "................",
    "................",
    ".....KKKKKK.....",
    "K...KGGGGGGK...K",
    "KKKKGGGGGGGGKKKK",
    "KggGGGGGGGGGGggK",
    ".KgGKKGGGGKKGgK.",
    "..KGYKGGGGKYGK..",
    "..KGGGGggGGGGK..",
    "..KGGGGGgGGgGK..",
    "...KGWKKKKWGK...",
    "...KGGKOOKGGK...",
    "....KGGGGGGK....",
    ".....KKKKKK.....",
    "................",
    "................",
]

def pixels(rows, pal, cell=32):
    out = []
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch in pal:
                out.append(f'<rect x="{x*cell}" y="{y*cell}" width="{cell}" height="{cell}" fill="{pal[ch]}"/>')
    return f'<g shape-rendering="crispEdges">{"".join(out)}</g>'

icons["goblin-03-pixel"] = svg(
    '<rect width="512" height="512" fill="#c8a45c"/>'
    + pixels(["................", ".O............O.", ] + ["................"] * 12
             + [".O............O.", "................"], {"O": "#f3d77a"})
    + pixels(PIX_G, {"K": "#1a1408", "G": "#6fbf4a", "g": "#3f7f2a",
                     "Y": "#ffe14d", "W": "#f4ecd8", "O": "#ff9d00"})
)

# G04 low poly ---------------------------------------------------------------
def lerp_hex(a, b, t):
    a = [int(a[i:i+2], 16) for i in (1, 3, 5)]
    b = [int(b[i:i+2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))

def facets(tris, dark, light, seed=0):
    out = []
    for i, t in enumerate(tris):
        cx = sum(p[0] for p in t) / 3
        cy = sum(p[1] for p in t) / 3
        l = 0.55 + ((256 - cx) * 0.7 + (262 - cy) * 1.0) / 420
        l += (((i * 7919 + seed) % 13) - 6) / 60
        l = max(0, min(1, l))
        col = lerp_hex(dark, light, l)
        pts = " ".join(f"{x},{y}" for x, y in t)
        out.append(f'<polygon points="{pts}" fill="{col}" stroke="{col}" stroke-width="1.5" stroke-linejoin="round"/>')
    return "".join(out)

T, TL, TR = (256, 140), (196, 152), (316, 152)
L1, R1, L2, R2 = (162, 200), (350, 200), (156, 252), (356, 252)
L3, R3, L4, R4, B = (172, 312), (340, 312), (210, 366), (302, 366), (256, 390)
F, EL, ER, N = (256, 205), (208, 240), (304, 240), (256, 290)
CL, CR, M = (214, 320), (298, 320), (256, 352)
HEAD_TRIS = [
    (T, TL, F), (T, TR, F), (TL, L1, EL), (TL, EL, F), (TR, R1, ER), (TR, ER, F),
    (L1, L2, EL), (R1, R2, ER), (F, EL, N), (F, ER, N), (L2, L3, CL), (L2, CL, EL),
    (R2, R3, CR), (R2, CR, ER), (EL, CL, N), (ER, CR, N), (L3, L4, CL), (R3, R4, CR),
    (CL, L4, M), (CR, R4, M), (CL, M, N), (CR, M, N), (L4, B, M), (R4, B, M),
]
EAR_TRIS = [
    ((72, 196), (168, 216), (128, 246)), ((72, 196), (128, 246), (162, 288)),
    ((168, 216), (128, 246), (162, 288)),
    ((440, 196), (344, 216), (384, 246)), ((440, 196), (384, 246), (350, 288)),
    ((344, 216), (384, 246), (350, 288)),
]

icons["goblin-04-lowpoly"] = svg(
    '<rect width="512" height="512" fill="url(#bg4)"/>'
    + facets([((0, 0), (512, 0), (256, 200)), ((0, 0), (256, 200), (0, 512)),
              ((512, 0), (512, 512), (256, 200)), ((0, 512), (256, 200), (512, 512))],
             "#0d1117", "#243326", 3)
    + facets(EAR_TRIS, "#2c5e27", "#8fd06a", 5)
    + facets(HEAD_TRIS, "#2c5e27", "#8fd06a")
    + '<polygon points="180,222 246,244 244,256 178,236" fill="#1b3a18"/>'
      '<polygon points="332,222 266,244 268,256 334,236" fill="#1b3a18"/>'
      '<polygon points="190,260 216,248 242,264" fill="#ffe66b"/><polygon points="190,260 242,264 218,276" fill="#e0b21e"/>'
      '<polygon points="322,260 296,248 270,264" fill="#ffe66b"/><polygon points="322,260 270,264 294,276" fill="#e0b21e"/>'
      '<polygon points="217,252 222,263 217,274 212,263" fill="#1a1408"/>'
      '<polygon points="295,252 300,263 295,274 290,263" fill="#1a1408"/>'
      '<polygon points="256,248 284,316 250,324" fill="#2f6328"/><polygon points="256,248 250,324 246,312" fill="#3d7a33"/>'
      '<polygon points="206,332 256,344 306,332 256,368" fill="#2a140c"/>'
      '<polygon points="216,340 232,344 224,324" fill="#f4ecd8"/><polygon points="296,340 280,344 288,324" fill="#f4ecd8"/>'
      '<polygon points="249,342 263,342 263,354 249,354" fill="#f0c040"/>',
    '<linearGradient id="bg4" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1b2a20"/><stop offset="1" stop-color="#0d1117"/></linearGradient>'
)

# G05 coin emboss ------------------------------------------------------------
def scaled(body, s, cy=265):
    return f'<g transform="translate(256 256) scale({s}) translate(-256 -{cy})">{body}</g>'

coin_gob = dict(skin="#c49a45", shade="#8f6b25", eye="#fff1b8", pupil="#5a4214",
                mouth="#6e521a", tooth="#fff1b8", gold="#fff7d6", brow="#7a5a1c")
icons["goblin-05-coin"] = svg(
    f'<rect width="512" height="512" fill="{BG}"/>'
    '<circle cx="256" cy="256" r="236" fill="#6e521a"/>'
    '<circle cx="256" cy="256" r="236" fill="none" stroke="#a07a2c" stroke-width="14" stroke-dasharray="6 8"/>'
    '<circle cx="256" cy="256" r="220" fill="url(#coin)"/>'
    '<circle cx="256" cy="256" r="194" fill="none" stroke="#8f6b25" stroke-width="5"/>'
    '<circle cx="256" cy="256" r="186" fill="none" stroke="#fff1b8" stroke-width="2" opacity=".6"/>'
    + scaled(goblin(**{**coin_gob, "skin": "#fff1b8", "shade": "#fff1b8", "brow": "#fff1b8",
                       "eye": "#fff1b8", "mouth": "#fff1b8", "tooth": "#fff1b8"}).replace("<path", "<path opacity='.55'"), .74, 269)
    + f'<g transform="translate(4 5)">{scaled(goblin(**{k: "#5a4214" for k in coin_gob}), .74, 265)}</g>'
    + scaled(goblin(**coin_gob), .74, 265)
    + "".join(f'<path d="M{256+206*math.cos(a)} {256+206*math.sin(a)} l0 0" stroke="#8f6b25" stroke-width="10" stroke-linecap="round"/>'
              for a in [math.radians(d) for d in (200, 225, 250, 290, 315, 340)]),
    '<radialGradient id="coin" cx=".38" cy=".32" r=".8"><stop offset="0" stop-color="#ffe9a0"/>'
    '<stop offset=".55" stop-color="#d9b45e"/><stop offset="1" stop-color="#9c7630"/></radialGradient>'
)

# G06 silhouette with glowing eyes ------------------------------------------
rays = "".join(
    f'<path d="M256 262 L{256+600*math.cos(math.radians(a))} {262+600*math.sin(math.radians(a))} '
    f'L{256+600*math.cos(math.radians(a+7.5))} {262+600*math.sin(math.radians(a+7.5))} Z" fill="#d9b86a"/>'
    for a in range(0, 360, 15)
)
sil = "#14110c"
icons["goblin-06-silhouette"] = svg(
    f'<rect width="512" height="512" fill="{GOLD}"/>{rays}'
    '<rect width="512" height="512" fill="url(#vig)"/>'
    + goblin(skin=sil, shade=sil, brow=sil, eye="#ffd23f", pupil="#7a2a00", mouth="#5c1010",
             tooth="#f4ecd8", gold="#ffd23f", wart=False, eye_filter="g6"),
    glow("g6", 5)
    + '<radialGradient id="vig"><stop offset=".55" stop-color="#000" stop-opacity="0"/>'
      '<stop offset="1" stop-color="#3a2a08" stop-opacity=".55"/></radialGradient>'
)

# G07 chibi / cute -----------------------------------------------------------
icons["goblin-07-cute"] = svg(
    '<rect width="512" height="512" fill="url(#bg7)"/>'
    '<circle cx="110" cy="120" r="6" fill="#fff" opacity=".5"/><circle cx="410" cy="100" r="4" fill="#fff" opacity=".5"/>'
    '<circle cx="420" cy="420" r="5" fill="#fff" opacity=".4"/><circle cx="96" cy="400" r="3" fill="#fff" opacity=".4"/>'
    '<path d="M160 246 C124 220 90 206 60 206 C72 250 104 294 158 312 Z" fill="#7bd06a"/>'
    '<path d="M352 246 C388 220 422 206 452 206 C440 250 408 294 354 312 Z" fill="#7bd06a"/>'
    '<path d="M156 258 C130 240 106 230 86 228 C98 258 122 286 156 298 Z" fill="#f0a0a0" opacity=".7"/>'
    '<path d="M356 258 C382 240 406 230 426 228 C414 258 390 286 356 298 Z" fill="#f0a0a0" opacity=".7"/>'
    '<path d="M240 170 L236 136 L256 160 L268 128 L274 168 Z" fill="#4f9a3f"/>'
    '<ellipse cx="256" cy="284" rx="132" ry="118" fill="url(#skin7)"/>'
    '<circle cx="206" cy="278" r="34" fill="#fff"/><circle cx="306" cy="278" r="34" fill="#fff"/>'
    '<circle cx="210" cy="282" r="25" fill="#ffd23f"/><circle cx="302" cy="282" r="25" fill="#ffd23f"/>'
    '<circle cx="212" cy="284" r="15" fill="#1a1408"/><circle cx="300" cy="284" r="15" fill="#1a1408"/>'
    '<circle cx="219" cy="275" r="6" fill="#fff"/><circle cx="307" cy="275" r="6" fill="#fff"/>'
    '<circle cx="207" cy="291" r="2.5" fill="#fff"/><circle cx="295" cy="291" r="2.5" fill="#fff"/>'
    '<ellipse cx="168" cy="326" rx="20" ry="11" fill="#ff7b9c" opacity=".45"/>'
    '<ellipse cx="344" cy="326" rx="20" ry="11" fill="#ff7b9c" opacity=".45"/>'
    '<ellipse cx="256" cy="316" rx="11" ry="8" fill="#4f9a3f"/>'
    '<path d="M228 340 Q256 366 284 340" fill="none" stroke="#2a140c" stroke-width="7" stroke-linecap="round"/>'
    '<path d="M262 350 L272 348 L268 362 Z" fill="#fff"/>',
    '<linearGradient id="bg7" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#6b46c1"/><stop offset="1" stop-color="#2d1b5e"/></linearGradient>'
    '<radialGradient id="skin7" cx=".4" cy=".3" r=".8"><stop offset="0" stop-color="#a6e68f"/><stop offset="1" stop-color="#5fae4c"/></radialGradient>'
)

# G08 neon -------------------------------------------------------------------
neon_grid = "".join(
    f'<line x1="{x}" y1="512" x2="{256+(x-256)*0.25}" y2="380" stroke="#7a2cff" stroke-width="2" opacity=".35"/>'
    for x in range(-256, 800, 64)
) + "".join(
    f'<line x1="0" y1="{y}" x2="512" y2="{y}" stroke="#7a2cff" stroke-width="2" opacity=".35"/>'
    for y in (392, 412, 440, 476)
)
ns = 'fill="none" stroke="#3dff8f" stroke-width="9" stroke-linejoin="round" stroke-linecap="round"'
icons["goblin-08-neon"] = svg(
    f'<rect width="512" height="512" fill="#07040f"/>{neon_grid}'
    f'<g filter="url(#g8)">'
    f'<path d="{EAR_L}" {ns}/><path d="{EAR_R}" {ns}/>'
    f'<path d="{HEAD}" fill="#07040f" stroke="#3dff8f" stroke-width="9" stroke-linejoin="round"/>'
    f'<path d="M184 230 L244 248" {ns}/><path d="M328 230 L268 248" {ns}/>'
    f'<path d="{EYE_L}" fill="#ffe14d"/><path d="{EYE_R}" fill="#ffe14d"/>'
    '<ellipse cx="217" cy="263" rx="4" ry="9" fill="#07040f"/><ellipse cx="295" cy="263" rx="4" ry="9" fill="#07040f"/>'
    f'<path d="M256 252 C266 272 280 294 278 312 C276 324 262 328 250 322" {ns}/>'
    f'<path d="{MOUTH}" fill="none" stroke="#ff3dc8" stroke-width="8" stroke-linejoin="round"/>'
    '<rect x="250" y="340" width="12" height="10" fill="#ffe14d"/>'
    f'<path d="{TUSK_L}" fill="#07040f" stroke="#ff3dc8" stroke-width="5" stroke-linejoin="round"/>'
    f'<path d="{TUSK_R}" fill="#07040f" stroke="#ff3dc8" stroke-width="5" stroke-linejoin="round"/>'
    '</g>',
    glow("g8", 6)
)

# G09 hooded trader ----------------------------------------------------------
icons["goblin-09-hooded"] = svg(
    '<rect width="512" height="512" fill="url(#bg9)"/>'
    '<path d="M120 254 C96 238 74 230 52 230 C66 258 88 282 118 296 Z" fill="#5fa35a"/>'
    '<path d="M392 254 C416 238 438 230 460 230 C446 258 424 282 394 296 Z" fill="#5fa35a"/>'
    '<path d="M112 258 C96 248 84 244 72 242 C82 258 96 272 112 280 Z" fill="#3f7a3d"/>'
    '<path d="M400 258 C416 248 428 244 440 242 C430 258 416 272 400 280 Z" fill="#3f7a3d"/>'
    '<path d="M256 88 C352 88 402 184 406 300 C408 360 396 404 384 430 L128 430 C116 404 104 360 106 300 C110 184 160 88 256 88 Z" fill="url(#cloak)"/>'
    '<path d="M256 88 C300 120 318 160 322 176" fill="none" stroke="#2a1a10" stroke-width="4" opacity=".5"/>'
    '<path d="M256 168 C322 168 348 228 346 290 C344 352 302 386 256 386 C210 386 168 352 166 290 C164 228 190 168 256 168 Z" fill="url(#hole)"/>'
    '<g filter="url(#g9)"><path d="M196 262 Q218 250 240 266 Q218 276 196 262 Z" fill="#ffd23f"/>'
    '<path d="M316 262 Q294 250 272 266 Q294 276 316 262 Z" fill="#ffd23f"/></g>'
    '<ellipse cx="219" cy="264" rx="3.5" ry="8" fill="#5a1a00"/><ellipse cx="293" cy="264" rx="3.5" ry="8" fill="#5a1a00"/>'
    '<path d="M254 270 C262 286 276 306 276 320 C276 332 262 336 252 332 C246 330 244 324 248 320 C256 322 262 318 262 312 C262 300 252 286 254 270 Z" fill="#4f8f45"/>'
    '<path d="M214 340 Q256 354 298 340 Q256 376 214 340 Z" fill="#1a0606"/>'
    '<path d="M224 346 L238 350 L230 332 Z" fill="#f4ecd8"/><path d="M288 346 L274 350 L282 332 Z" fill="#f4ecd8"/>'
    '<rect x="250" y="348" width="12" height="10" rx="2" fill="#ffd23f"/>'
    '<circle cx="256" cy="420" r="40" fill="#8f6b25"/><circle cx="256" cy="418" r="36" fill="url(#coin9)"/>'
    '<circle cx="256" cy="418" r="26" fill="none" stroke="#8f6b25" stroke-width="3"/>'
    '<path d="M246 418 L256 404 L266 418 L256 432 Z" fill="#8f6b25"/>',
    glow("g9", 6)
    + '<radialGradient id="bg9" cx=".5" cy=".45" r=".7"><stop offset="0" stop-color="#2a1d36"/><stop offset="1" stop-color="#0d0812"/></radialGradient>'
      '<linearGradient id="cloak" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#6a4a8a"/><stop offset="1" stop-color="#2e1e42"/></linearGradient>'
      '<radialGradient id="hole" cx=".5" cy=".75" r=".7"><stop offset="0" stop-color="#1f3a1c"/><stop offset=".6" stop-color="#0a0806"/><stop offset="1" stop-color="#050403"/></radialGradient>'
      '<radialGradient id="coin9" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#ffe9a0"/><stop offset="1" stop-color="#c8a45c"/></radialGradient>'
)

# G10 gentleman merchant (gradient, top hat, monocle) ------------------------
merchant = goblin(skin="url(#skin10)", shade="#3b7430", eye="#ffd84a", brow="#2c5a24",
                  gold="#ffcf40")
icons["goblin-10-merchant"] = svg(
    '<rect width="512" height="512" fill="url(#bg10)"/>'
    f'<g transform="translate(256 290) scale(.86) translate(-256 -262)">{merchant}'
    '<circle cx="296" cy="263" r="32" fill="#fff" fill-opacity=".12" stroke="#ffcf40" stroke-width="7"/>'
    '<path d="M326 276 C350 300 352 340 336 380" fill="none" stroke="#ffcf40" stroke-width="4"/>'
    '</g>'
    # top hat sits on the head (head top at y≈172 after transform)
    '<ellipse cx="256" cy="180" rx="118" ry="22" fill="#15151c"/>'
    '<path d="M186 180 L196 72 Q256 60 316 72 L326 180 Z" fill="url(#hat)"/>'
    '<path d="M190 146 L322 146 L324 172 L188 172 Z" fill="#c8a45c"/>'
    '<ellipse cx="256" cy="70" rx="60" ry="10" fill="#2a2a36"/>'
    '<path d="M206 84 L202 140" stroke="#fff" stroke-opacity=".12" stroke-width="8" stroke-linecap="round"/>',
    '<radialGradient id="bg10" cx=".5" cy=".5" r=".7"><stop offset="0" stop-color="#3a2f12"/><stop offset="1" stop-color="#0d1117"/></radialGradient>'
    '<linearGradient id="skin10" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#8fd06a"/><stop offset="1" stop-color="#3f7a33"/></linearGradient>'
    '<linearGradient id="hat" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#2a2a36"/><stop offset="1" stop-color="#101016"/></linearGradient>'
)

# ============================================================ finance / market
GREEN, RED = "#3fb950", "#f85149"

def candle(x, w, hi, top, bot, lo, col, extra=""):
    return (f'<line x1="{x+w/2}" y1="{hi}" x2="{x+w/2}" y2="{lo}" stroke="{col}" stroke-width="8" stroke-linecap="round" {extra}/>'
            f'<rect x="{x}" y="{top}" width="{w}" height="{bot-top}" rx="6" fill="{col}" {extra}/>')

# F01 flat candlesticks ------------------------------------------------------
icons["market-01-candles"] = svg(
    f'<rect width="512" height="512" fill="{BG}"/>'
    f'<rect x="64" y="64" width="384" height="384" rx="64" fill="#161b22" stroke="{GOLD}" stroke-width="10"/>'
    + candle(124, 46, 246, 266, 340, 366, RED)
    + candle(194, 46, 214, 236, 312, 336, GREEN)
    + candle(264, 46, 222, 244, 280, 304, RED)
    + candle(334, 46, 130, 152, 248, 272, GREEN)
    + f'<line x1="104" y1="396" x2="408" y2="396" stroke="{GOLD}" stroke-width="6" stroke-linecap="round" opacity=".6"/>'
)

# F02 gradient uptrend -------------------------------------------------------
pts = [(84, 388), (168, 322), (228, 356), (306, 246), (356, 280), (420, 160)]
poly = " ".join(f"{x},{y}" for x, y in pts)
icons["market-02-uptrend"] = svg(
    '<rect width="512" height="512" fill="url(#bg12)"/>'
    f'<polygon points="{poly} 420,430 84,430" fill="url(#area12)"/>'
    f'<polyline points="{poly}" fill="none" stroke="#fff" stroke-width="24" stroke-linejoin="round" stroke-linecap="round"/>'
    '<path d="M360 140 L436 136 L432 212" fill="none" stroke="#fff" stroke-width="24" stroke-linejoin="round" stroke-linecap="round"/>',
    '<linearGradient id="bg12" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#1f6feb"/><stop offset="1" stop-color="#8957e5"/></linearGradient>'
    '<linearGradient id="area12" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".35"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
)

# F03 coin stacks ------------------------------------------------------------
def coin_stack(cx, base, n, rx=54, ry=20, th=26):
    out = []
    for i in range(n):
        y = base - i * th
        out.append(f'<path d="M{cx-rx} {y-th} L{cx-rx} {y} A{rx} {ry} 0 0 0 {cx+rx} {y} L{cx+rx} {y-th} Z" fill="url(#side3)"/>')
        out.append(f'<path d="M{cx-rx} {y-th/2} A{rx} {ry} 0 0 0 {cx+rx} {y-th/2}" fill="none" stroke="#7a5a1c" stroke-width="2" opacity=".6"/>')
    y = base - n * th
    out.append(f'<ellipse cx="{cx}" cy="{y}" rx="{rx}" ry="{ry}" fill="#f3d77a"/>')
    out.append(f'<ellipse cx="{cx}" cy="{y}" rx="{rx-12}" ry="{ry-6}" fill="none" stroke="#c8a45c" stroke-width="4"/>')
    return "".join(out)

icons["market-03-coinstacks"] = svg(
    '<rect width="512" height="512" fill="url(#bg13)"/>'
    '<ellipse cx="256" cy="412" rx="200" ry="30" fill="#000" opacity=".35"/>'
    + coin_stack(144, 404, 3) + coin_stack(256, 404, 5) + coin_stack(368, 404, 8)
    + '<path d="M120 190 L210 150 L260 170 L352 100" fill="none" stroke="#3fb950" stroke-width="14" stroke-linecap="round" stroke-linejoin="round"/>'
      '<path d="M318 96 L356 96 L356 134" fill="none" stroke="#3fb950" stroke-width="14" stroke-linecap="round" stroke-linejoin="round"/>',
    '<radialGradient id="bg13" cx=".5" cy=".4" r=".75"><stop offset="0" stop-color="#2b2410"/><stop offset="1" stop-color="#0d1117"/></radialGradient>'
    '<linearGradient id="side3" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#8f6b25"/><stop offset=".35" stop-color="#e0bd62"/><stop offset="1" stop-color="#8f6b25"/></linearGradient>'
)

# F04 balance scale line art -------------------------------------------------
gs = f'fill="none" stroke="{GOLD}" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"'
icons["market-04-scale"] = svg(
    f'<rect width="512" height="512" fill="{BG}"/>'
    f'<line x1="256" y1="132" x2="256" y2="388" {gs}/>'
    f'<path d="M196 404 L316 404 M216 388 L296 388" {gs}/>'
    f'<circle cx="256" cy="120" r="14" fill="{GOLD}"/>'
    f'<line x1="112" y1="168" x2="400" y2="168" {gs}/>'
    f'<path d="M124 168 L84 290 M124 168 L164 290 M388 168 L348 290 M388 168 L428 290" {gs.replace('width="12"', 'width="6"')}/>'
    f'<path d="M70 290 L178 290 Q124 346 70 290 Z" fill="#161b22" stroke="{GOLD}" stroke-width="10" stroke-linejoin="round"/>'
    f'<path d="M334 290 L442 290 Q388 346 334 290 Z" fill="#161b22" stroke="{GOLD}" stroke-width="10" stroke-linejoin="round"/>'
    '<circle cx="108" cy="272" r="16" fill="#f3d77a" stroke="#8f6b25" stroke-width="4"/>'
    '<circle cx="140" cy="272" r="16" fill="#f3d77a" stroke="#8f6b25" stroke-width="4"/>'
    '<circle cx="124" cy="246" r="16" fill="#f3d77a" stroke="#8f6b25" stroke-width="4"/>'
    '<path d="M362 262 L376 244 L400 244 L414 262 L388 288 Z" fill="#58a6ff" stroke="#1f3b63" stroke-width="4" stroke-linejoin="round"/>'
    '<path d="M362 262 L414 262 M376 244 L388 288 L400 244" fill="none" stroke="#1f3b63" stroke-width="3"/>'
)

# F05 triangular arbitrage ---------------------------------------------------
def arc_arrow(p, q, bend, col):
    (x1, y1), (x2, y2) = p, q
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy)
    cx, cy = mx - dy / L * bend, my + dx / L * bend
    return (f'<path d="M{x1:.1f} {y1:.1f} Q{cx:.1f} {cy:.1f} {x2:.1f} {y2:.1f}" fill="none" stroke="{col}" '
            'stroke-width="14" stroke-linecap="round" marker-end="url(#ah5)"/>')

def shrink(p, q, r):
    dx, dy = q[0] - p[0], q[1] - p[1]
    L = math.hypot(dx, dy)
    return (p[0] + dx / L * r, p[1] + dy / L * r), (q[0] - dx / L * (r + 12), q[1] - dy / L * (r + 12))

A5, B5, C5 = (256, 124), (392, 360), (120, 360)
arrows5 = "".join(arc_arrow(*shrink(p, q, 72), -34, GOLD) for p, q in ((A5, B5), (B5, C5), (C5, A5)))
icons["market-05-triangle"] = svg(
    '<rect width="512" height="512" fill="url(#bg15)"/>' + arrows5
    + '<circle cx="256" cy="124" r="56" fill="url(#c1)" stroke="#8f6b25" stroke-width="6"/>'
      '<circle cx="256" cy="124" r="36" fill="none" stroke="#8f6b25" stroke-width="4"/>'
      '<circle cx="392" cy="360" r="56" fill="url(#c2)" stroke="#1f3b63" stroke-width="6"/>'
      '<path d="M392 328 L418 360 L392 392 L366 360 Z" fill="#cfe6ff"/>'
      '<circle cx="120" cy="360" r="56" fill="url(#c3)" stroke="#23532f" stroke-width="6"/>'
      '<path d="M120 330 C140 350 140 372 120 390 C100 372 100 350 120 330 Z" fill="#c9f5d2"/>'
      f'<path d="M236 290 L256 262 L276 290 M256 262 L256 318" fill="none" stroke="{GREEN}" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/>',
    '<radialGradient id="bg15" cx=".5" cy=".55" r=".7"><stop offset="0" stop-color="#1d2a3a"/><stop offset="1" stop-color="#0d1117"/></radialGradient>'
    f'<marker id="ah5" viewBox="0 0 10 10" refX="4" refY="5" markerWidth="3" markerHeight="3" orient="auto"><path d="M0 0 L10 5 L0 10 Z" fill="{GOLD}"/></marker>'
    '<radialGradient id="c1" cx=".35" cy=".3"><stop offset="0" stop-color="#ffe9a0"/><stop offset="1" stop-color="#c8a45c"/></radialGradient>'
    '<radialGradient id="c2" cx=".35" cy=".3"><stop offset="0" stop-color="#8cc4ff"/><stop offset="1" stop-color="#2f6fc4"/></radialGradient>'
    '<radialGradient id="c3" cx=".35" cy=".3"><stop offset="0" stop-color="#7ee08f"/><stop offset="1" stop-color="#2a8a3e"/></radialGradient>'
)

# F06 pixel bar chart --------------------------------------------------------
def _pix_market():
    g = [["."] * 16 for _ in range(16)]
    for c0, top in ((2, 12), (5, 11), (8, 10), (11, 9)):      # rising bars
        for r in range(top, 14):
            g[r][c0], g[r][c0 + 1] = "G", "H"
    for x in range(1, 15):                                     # base line
        g[14][x] = "W"
    for x in range(2, 10):                                     # arrow shaft (2 px)
        g[12 - x][x] = g[12 - x][x + 1] = "Y"
    for r in range(5):                                         # solid arrow head, tip top-right
        for x in range(9 + r, 14):
            g[2 + r][x] = "Y"
    return ["".join(r) for r in g]

PIX_M = _pix_market()
icons["market-06-pixel"] = svg(
    '<rect width="512" height="512" fill="#1d1a12"/>'
    + pixels(PIX_M, {"G": "#5ee06f", "H": "#2f9a45", "Y": "#ffd23f", "W": "#8b949e"})
)

# F07 neon candles -----------------------------------------------------------
ne = 'fill="none" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"'
def ncandle(x, hi, top, bot, lo, col):
    return (f'<line x1="{x+20}" y1="{hi}" x2="{x+20}" y2="{top}" stroke="{col}" {ne}/>'
            f'<line x1="{x+20}" y1="{bot}" x2="{x+20}" y2="{lo}" stroke="{col}" {ne}/>'
            f'<rect x="{x}" y="{top}" width="40" height="{bot-top}" rx="4" stroke="{col}" {ne}/>')
icons["market-07-neon"] = svg(
    '<rect width="512" height="512" fill="#07040f"/>'
    + "".join(f'<line x1="{x}" y1="80" x2="{x}" y2="432" stroke="#7a2cff" stroke-width="1.5" opacity=".25"/>' for x in range(96, 440, 48))
    + "".join(f'<line x1="80" y1="{y}" x2="432" y2="{y}" stroke="#7a2cff" stroke-width="1.5" opacity=".25"/>' for y in range(96, 440, 48))
    + '<g filter="url(#g17)">'
    + ncandle(100, 280, 300, 372, 398, "#ff3dc8")
    + ncandle(168, 236, 256, 330, 352, "#3dff8f")
    + ncandle(236, 250, 270, 310, 330, "#ff3dc8")
    + ncandle(304, 170, 192, 280, 300, "#3dff8f")
    + ncandle(372, 110, 128, 214, 236, "#3dff8f")
    + '<polyline points="96,380 188,300 256,318 324,220 412,130" fill="none" stroke="#3de0ff" stroke-width="6" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="2 14"/>'
    + '</g>',
    glow("g17", 5)
)

# F08 exchange cycle ---------------------------------------------------------
def arc(r, a0, a1):
    x0, y0 = 256 + r * math.cos(math.radians(a0)), 256 + r * math.sin(math.radians(a0))
    x1, y1 = 256 + r * math.cos(math.radians(a1)), 256 + r * math.sin(math.radians(a1))
    return f"M{x0:.1f} {y0:.1f} A{r} {r} 0 0 1 {x1:.1f} {y1:.1f}"
dark8 = "#1a1408"
icons["market-08-exchange"] = svg(
    '<rect width="512" height="512" fill="url(#bg18)"/>'
    f'<path d="{arc(150, 196, 322)}" fill="none" stroke="{dark8}" stroke-width="36" stroke-linecap="round" marker-end="url(#ah8)"/>'
    f'<path d="{arc(150, 16, 142)}" fill="none" stroke="{dark8}" stroke-width="36" stroke-linecap="round" marker-end="url(#ah8)"/>'
    f'<circle cx="256" cy="256" r="64" fill="{dark8}"/>'
    f'<circle cx="256" cy="256" r="24" fill="none" stroke="{GOLD}" stroke-width="10"/>'
    + "".join(
        f'<line x1="{256+30*math.cos(math.radians(a)):.1f}" y1="{256+30*math.sin(math.radians(a)):.1f}" '
        f'x2="{256+44*math.cos(math.radians(a)):.1f}" y2="{256+44*math.sin(math.radians(a)):.1f}" stroke="{GOLD}" stroke-width="10" stroke-linecap="round"/>'
        for a in (45, 135, 225, 315)),
    '<linearGradient id="bg18" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#e9c979"/><stop offset="1" stop-color="#a07a2c"/></linearGradient>'
    f'<marker id="ah8" viewBox="0 0 10 10" refX="3" refY="5" markerWidth="2.4" markerHeight="2.4" orient="auto"><path d="M0 0 L10 5 L0 10 Z" fill="{dark8}"/></marker>'
)

# F09 crystal ball -----------------------------------------------------------
icons["market-09-crystal"] = svg(
    '<rect width="512" height="512" fill="url(#bg19)"/>'
    '<path d="M186 372 L326 372 L350 420 L162 420 Z" fill="url(#stand)"/>'
    '<rect x="146" y="414" width="220" height="22" rx="8" fill="#8f6b25"/>'
    '<circle cx="256" cy="232" r="150" fill="url(#ball)"/>'
    '<g filter="url(#g19)"><polyline points="150,300 206,250 246,272 300,196 356,160" fill="none" stroke="#ffd23f" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/>'
    '<path d="M326 152 L360 158 L352 192" fill="none" stroke="#ffd23f" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/></g>'
    '<ellipse cx="206" cy="158" rx="52" ry="30" transform="rotate(-30 206 158)" fill="#fff" opacity=".28"/>'
    '<circle cx="256" cy="232" r="150" fill="none" stroke="#c9b8ff" stroke-width="3" opacity=".5"/>',
    glow("g19", 5)
    + '<radialGradient id="bg19" cx=".5" cy=".45" r=".75"><stop offset="0" stop-color="#2a1a4a"/><stop offset="1" stop-color="#0b0716"/></radialGradient>'
      '<radialGradient id="ball" cx=".4" cy=".35" r=".75"><stop offset="0" stop-color="#8a6cf0"/><stop offset=".7" stop-color="#3b1f8a"/><stop offset="1" stop-color="#1e0f4a"/></radialGradient>'
      '<linearGradient id="stand" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#8f6b25"/><stop offset=".4" stop-color="#e0bd62"/><stop offset="1" stop-color="#8f6b25"/></linearGradient>'
)

# F10 AI monogram with trend line --------------------------------------------
trend = "92,352 170,300 214,326 300,226 360,250 428,150"
icons["market-10-monogram"] = svg(
    f'<rect width="512" height="512" fill="{BG}"/>'
    f'<path d="M104 410 L200 112 L296 410" fill="none" stroke="{GOLD}" stroke-width="52" stroke-linejoin="miter" stroke-miterlimit="10"/>'
    f'<rect x="336" y="112" width="52" height="298" fill="{GOLD}"/>'
    f'<polyline points="{trend}" fill="none" stroke="{BG}" stroke-width="42" stroke-linejoin="round" stroke-linecap="round"/>'
    f'<polyline points="{trend}" fill="none" stroke="{GREEN}" stroke-width="18" stroke-linejoin="round" stroke-linecap="round"/>'
    f'<path d="M392 146 L432 146 L432 186" fill="none" stroke="{BG}" stroke-width="42" stroke-linejoin="round" stroke-linecap="round"/>'
    f'<path d="M392 146 L432 146 L432 186" fill="none" stroke="{GREEN}" stroke-width="18" stroke-linejoin="round" stroke-linecap="round"/>'
)

for name, s in icons.items():
    with open(os.path.join(OUT, name + ".svg"), "w") as f:
        f.write(s)
print(len(icons), "icons written to", OUT)
