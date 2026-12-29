import base64, re, math
from io import BytesIO
import cv2
import numpy as np
from PIL import Image
from skimage import measure
from matplotlib.textpath import TextPath
from matplotlib.font_manager import FontProperties

# 1. Extract embedded high-res card image from 'Adobe Scan 16-Dec-2026.svg'
with open("Adobe Scan 16-Dec-2026.svg", "r", encoding="utf-8", errors="ignore") as f:
    svg_text = f.read()

m = re.search(r'data:image/jpeg;base64,([^"]+)', svg_text)
img_pil = Image.open(BytesIO(base64.b64decode(m.group(1).replace("\n", ""))))
img = cv2.cvtColor(np.array(img_pil), cv2.COLOR_RGB2BGR)

H, W = img.shape[:2]
hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
SCALE = 90.0 / W  # 90.0 mm card width

def to_mm_poly(pts_px):
    out = np.empty_like(pts_px, dtype=float)
    out[:, 0] = pts_px[:, 0] * SCALE
    out[:, 1] = (H - pts_px[:, 1]) * SCALE
    return out

def mask_to_polys(mask, min_area=12, tol=0.8):
    padded = np.pad(mask.astype(np.uint8), 2, mode="constant", constant_values=0)
    polys = []
    for c in measure.find_contours(padded, 0.5):
        if len(c) < 6:
            continue
        pts = np.column_stack([c[:, 1] - 2, c[:, 0] - 2])
        if (pts[:, 0].max() - pts[:, 0].min()) * (pts[:, 1].max() - pts[:, 1].min()) < min_area:
            continue
        approx = measure.approximate_polygon(pts, tolerance=tol)
        if len(approx) >= 3:
            if not np.allclose(approx[0], approx[-1]):
                approx = np.vstack([approx, approx[0]])
            polys.append(approx)
    return polys

def text_glyph_polys(text_str, x_px, y_px, fontsize_px, bold=False, angle_deg=0.0, center=False):
    fp = FontProperties(family="DejaVu Sans", weight="bold" if bold else "normal")
    polys = TextPath((0, 0), text_str, size=fontsize_px, prop=fp).to_polygons()
    if not polys:
        return []
    if center:
        all_pts = np.vstack(polys)
        cx_l = (all_pts[:, 0].min() + all_pts[:, 0].max()) / 2.0
        cy_l = (all_pts[:, 1].min() + all_pts[:, 1].max()) / 2.0
    else:
        cx_l, cy_l = 0.0, 0.0
    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    res = []
    for p in polys:
        if len(p) < 3:
            continue
        lx, ly = p[:, 0] - cx_l, -(p[:, 1] - cy_l)
        rx = lx * ca - ly * sa + x_px
        ry = lx * sa + ly * ca + y_px
        res.append(np.vstack([np.column_stack([rx, ry]), [rx[0], ry[0]]]))
    return res

def circular_glyph_polys(text_str, cx, cy, radius_px, start_deg, end_deg, top=True, fontsize_px=22):
    widths = [0.55 if c in "IÍ' " else (1.18 if c in "MWOÓCDGQU" else (0.52 if c in "iljft.," else (1.32 if c in "mw" else 1.0))) for c in text_str]
    total_w, span, acc, out = sum(widths), end_deg - start_deg, 0.0, []
    for ch, w in zip(text_str, widths):
        ang = start_deg + ((acc + w / 2.0) / total_w) * span
        rad = math.radians(ang)
        gx, gy = cx + radius_px * math.cos(rad), cy + radius_px * math.sin(rad)
        if ch != " ":
            out.extend(text_glyph_polys(ch, gx, gy, fontsize_px, bold=True, angle_deg=(ang + 90 if top else ang - 90), center=True))
        acc += w
    return out

# Detect logo center & extract layers
lcx, lcy, lr = 1026.0, 265.9, 209.7
y_g, x_g = np.indices((H, W))
corner_zone = ((x_g - lcx)**2 + (y_g - lcy)**2) > (lr + 8)**2
corner_zone[130:800, 40:920] = False

m_r1 = cv2.inRange(hsv, np.array([0, 90, 60]), np.array([12, 255, 255]))
m_r2 = cv2.inRange(hsv, np.array([165, 90, 60]), np.array([180, 255, 255]))
m_red = cv2.bitwise_or(m_r1, m_r2)

wave_blue_polys = mask_to_polys(cv2.GaussianBlur((cv2.inRange(hsv, np.array([95, 80, 30]), np.array([145, 255, 255])) & corner_zone).astype(np.float32), (5, 5), 0) > 0.5, 50, 0.9)
wave_red_polys = mask_to_polys(cv2.GaussianBlur((m_red & corner_zone).astype(np.float32), (5, 5), 0) > 0.5, 50, 0.9)

icon_zone = np.zeros((H, W), dtype=bool)
icon_zone[345:610, 68:128] = True
icon_polys = mask_to_polys(cv2.GaussianBlur((m_red & icon_zone).astype(np.float32), (3, 3), 0) > 0.45, 5, 0.5)

# Inner emblem extraction
crop_r = 128
icx, icy = int(round(lcx)), int(round(lcy))
inner_up = cv2.resize(img[icy - crop_r:icy + crop_r, icx - crop_r:icx + crop_r], (990, 990), interpolation=cv2.INTER_LANCZOS4)
ihsv = cv2.cvtColor(inner_up, cv2.COLOR_BGR2HSV)
iy, ix = np.indices((990, 990))
in_circ = ((ix - 495)**2 + (iy - 495)**2) < 475**2
m_swoosh_990 = cv2.GaussianBlur((cv2.bitwise_or(cv2.inRange(ihsv, np.array([0, 90, 60]), np.array([12, 255, 255])), cv2.inRange(ihsv, np.array([165, 90, 60]), np.array([180, 255, 255]))) & in_circ).astype(np.float32), (7, 7), 0) > 0.5
gbox = np.zeros_like(in_circ); gbox[225:535, 465:765] = True
m_head_990 = ((cv2.inRange(ihsv, np.array([95, 45, 10]), np.array([145, 255, 255])) & in_circ) & (~gbox)).astype(np.uint8) * 255
cv2.ellipse(m_head_990, (535, 405), (275, 265), 0, -78, -8, 255, 17)
m_head_990 = cv2.GaussianBlur(m_head_990.astype(np.float32) / 255.0, (7, 7), 0) > 0.5

escale = (2 * crop_r) / 990.0
map_emb = lambda pts: np.column_stack([lcx - crop_r + pts[:, 0] * escale, lcy - crop_r + pts[:, 1] * escale])
head_polys = [map_emb(p) for p in mask_to_polys(m_head_990, 40, 1.4)]
swoosh_polys = [map_emb(p) for p in mask_to_polys(m_swoosh_990, 40, 1.3)]

# Gear geometry
gx, gy, r_in, r_rt, r_tp = 610, 380, 66, 104, 132
g_pts = [[gx - 10, gy - 138], [gx + 8, gy - 138], [gx + 14, gy - r_rt]]
for a in [-76, -51, -25.5, 0, 25.5, 51, 76]:
    for ad, r in [(a - 8.5, r_rt), (a - 5.5, r_tp), (a + 5.5, r_tp), (a + 8.5, r_rt)]:
        g_pts.append([gx + r * math.cos(math.radians(ad)), gy + r * math.sin(math.radians(ad))])
g_pts.extend([[gx + 14, gy + r_rt], [gx + 8, gy + 138], [gx - 10, gy + 138], [gx - 10, gy - 138]])
d_pts = [[gx + 16, gy - r_in]] + [[gx + 16 + r_in * math.cos(math.radians(d)), gy + r_in * math.sin(math.radians(d))] for d in np.linspace(-90, 90, 32)] + [[gx + 16, gy - r_in]]
gear_closed_polys = [map_emb(np.array(g_pts)), map_emb(np.array(d_pts))]
gear_open_polys = [map_emb(np.array(t, dtype=float)) for t in [
    [[gx - 10, gy - 65], [gx - 48, gy - 65], [gx - 72, gy - 92]],
    [[gx - 10, gy - 22], [gx - 88, gy - 22]],
    [[gx - 10, gy + 22], [gx - 55, gy + 22], [gx - 76, gy + 48]],
    [[gx - 10, gy + 78], [gx - 32, gy + 98]],
]]
gear_circles = [(lcx - crop_r + cx * escale, lcy - crop_r + cy * escale, 16.0 * escale) for cx, cy in [(gx - 84, gy - 105), (gx - 104, gy - 22), (gx - 88, gy + 62), (gx - 44, gy + 110)]]

# Text layers
logo_text_polys = circular_glyph_polys("SPÉCIALISÉ PRODUCTS", lcx, lcy, 169.5, -163, -17, True, 24.0) + circular_glyph_polys("Customized Solutions Company", lcx, lcy, 171.0, 155, 25, False, 19.0)
card_text_polys = []
for txt, x, y, sz, b in [
    ("Advait", 76, 207, 46, True), ("Patil", 282, 207, 46, False),
    ("TECHNICAL SALES ENGINEER", 77, 262, 24.5, True),
    ("+91 9152496206", 135, 393, 26.5, True),
    ("advait@specialiseproducts.com", 135, 452, 26.5, True),
    ("www.specialiseproducts.com", 135, 514, 26.5, True),
    ("Specialise Products Private Limited", 135, 581, 26.5, True),
    ("Office # 706, Kamdhenu Commerz Premises", 135, 627, 24.5, True),
    ("Co-Op Soc. Ltd, Plot # 2, Sector 14,", 135, 675, 24.5, True),
    ("Kharghar 410210 (Navi Mumbai), RAIGAD,", 135, 722, 24.5, True),
    ("Maharashtra, INDIA.", 135, 769, 24.5, True),
]:
    card_text_polys.extend(text_glyph_polys(txt, x, y, sz, bold=b))

# Write AutoCAD R12 DXF
lines = []
add = lambda c, v: lines.append(f"{c}\n{v}\n")
add(0, "SECTION"); add(2, "HEADER"); add(9, "$ACADVER"); add(1, "AC1009"); add(9, "$INSUNITS"); add(70, 4); add(0, "ENDSEC")
add(0, "SECTION"); add(2, "ENTITIES")

def write_poly(pts_px, layer, closed=True):
    pts = to_mm_poly(pts_px)
    if closed and len(pts) > 2 and np.allclose(pts[0], pts[-1]):
        pts = pts[:-1]
    add(0, "POLYLINE"); add(8, layer); add(66, 1); add(10, 0.0); add(20, 0.0); add(30, 0.0); add(70, 1 if closed else 0)
    for xm, ym in pts:
        add(0, "VERTEX"); add(8, layer); add(10, round(float(xm), 4)); add(20, round(float(ym), 4)); add(30, 0.0)
    add(0, "SEQEND"); add(8, layer)

def write_circ(cx, cy, r, layer):
    add(0, "CIRCLE"); add(8, layer); add(10, round(cx * SCALE, 4)); add(20, round((H - cy) * SCALE, 4)); add(30, 0.0); add(40, round(r * SCALE, 4))

def write_pt(x, y):
    add(0, "POINT"); add(8, "KEY_POINTS"); add(10, round(x * SCALE, 4)); add(20, round((H - y) * SCALE, 4)); add(30, 0.0)

write_poly(np.array([[0, 0], [W, 0], [W, H], [0, H]], dtype=float), "CARD_BORDER", True)
for p in wave_blue_polys: write_poly(p, "CORNER_WAVES_BLUE", True)
for p in wave_red_polys: write_poly(p, "CORNER_WAVES_RED", True)
for p in icon_polys: write_poly(p, "CONTACT_ICONS", True)
for p in card_text_polys: write_poly(p, "CARD_TEXT", True)
for cx, cy, r in [(lcx, lcy, 204.0), (lcx, lcy, 135.5), (lcx - 169.5, lcy, 5.8), (lcx + 169.5, lcy, 5.8)]: write_circ(cx, cy, r, "LOGO_RINGS")
for p in logo_text_polys: write_poly(p, "LOGO_TEXT", True)
for p in head_polys: write_poly(p, "LOGO_EMBLEM_HEAD", True)
for p in swoosh_polys: write_poly(p, "LOGO_EMBLEM_SWOOSH", True)
for p in gear_closed_polys: write_poly(p, "LOGO_EMBLEM_GEAR", True)
for p in gear_open_polys: write_poly(p, "LOGO_EMBLEM_GEAR", False)
for cx, cy, r in gear_circles: write_circ(cx, cy, r, "LOGO_EMBLEM_GEAR")
for kx, ky in [(0, 0), (W, 0), (W, H), (0, H), (lcx, lcy), (lcx - 169.5, lcy), (lcx + 169.5, lcy), (lcx - crop_r + 610 * escale, lcy - crop_r + 380 * escale)] + [(c[0], c[1]) for c in gear_circles]:
    write_pt(kx, ky)

add(0, "ENDSEC"); add(0, "EOF")
with open("Specialise_Products_Card.dxf", "w", encoding="ascii") as f:
    f.writelines(lines)
print("Saved Specialise_Products_Card.dxf")