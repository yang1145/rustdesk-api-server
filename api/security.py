import hmac
import random
import struct
import time
import zlib
from math import ceil

from django.core.cache import cache

CAPTCHA_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CAPTCHA_LENGTH = 4
CAPTCHA_TTL = 300

LOGIN_MAX_FAILURES = 5
LOGIN_WINDOW = 300
LOGIN_BLOCK = 600

IP_MAX_FAILURES = 20
IP_WINDOW = 600
IP_BLOCK = 600

CAPTCHA_COLORS = (
    (0, 91, 214),
    (0, 113, 255),
    (11, 79, 168),
    (10, 126, 164),
)

CAPTCHA_BACKGROUND = (244, 248, 255)
CAPTCHA_LINE_COLOR = (178, 204, 240)
CAPTCHA_NOISE_COLOR = (142, 181, 229)

# 5x7 点阵字形，避免依赖 Pillow 等第三方图像库
CAPTCHA_GLYPHS = {
    "A": (".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    "B": ("####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."),
    "C": (".###.", "#...#", "#....", "#....", "#....", "#...#", ".###."),
    "D": ("####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."),
    "E": ("#####", "#....", "#....", "####.", "#....", "#....", "#####"),
    "F": ("#####", "#....", "#....", "####.", "#....", "#....", "#...."),
    "G": (".###.", "#...#", "#....", "#.###", "#...#", "#...#", ".###."),
    "H": ("#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    "J": ("..###", "...#.", "...#.", "...#.", "...#.", "#..#.", ".##.."),
    "K": ("#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"),
    "L": ("#....", "#....", "#....", "#....", "#....", "#....", "#####"),
    "M": ("#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"),
    "N": ("#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"),
    "P": ("####.", "#...#", "#...#", "####.", "#....", "#....", "#...."),
    "Q": (".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"),
    "R": ("####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"),
    "S": (".####", "#....", "#....", ".###.", "....#", "....#", "####."),
    "T": ("#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."),
    "U": ("#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    "V": ("#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."),
    "W": ("#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"),
    "X": ("#...#", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "#...#"),
    "Y": ("#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."),
    "Z": ("#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"),
    "2": (".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"),
    "3": (".###.", "#...#", "....#", "..##.", "....#", "#...#", ".###."),
    "4": ("...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."),
    "5": ("#####", "#....", "####.", "....#", "....#", "#...#", ".###."),
    "6": ("..##.", ".#...", "#....", "####.", "#...#", "#...#", ".###."),
    "7": ("#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."),
    "8": (".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."),
    "9": (".###.", "#...#", "#...#", ".####", "....#", "...#.", ".##.."),
}


class _Canvas:
    """极简 RGB 画布，只实现验证码需要的绘制操作。"""

    def __init__(self, width, height, background):
        self.width = width
        self.height = height
        self.pixels = bytearray(background * (width * height))

    def set(self, x, y, color):
        if 0 <= x < self.width and 0 <= y < self.height:
            offset = (y * self.width + x) * 3
            self.pixels[offset:offset + 3] = bytes(color)

    def rect(self, x, y, width, height, color):
        for dy in range(height):
            for dx in range(width):
                self.set(x + dx, y + dy, color)

    def line(self, x0, y0, x1, y1, color):
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        while True:
            self.set(x0, y0, color)
            if x0 == x1 and y0 == y1:
                break
            err2 = 2 * err
            if err2 >= dy:
                err += dy
                x0 += sx
            if err2 <= dx:
                err += dx
                y0 += sy


def _png_bytes(canvas):
    """把画布编码成 PNG，纯标准库实现。"""

    def chunk(tag, data):
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    stride = canvas.width * 3
    raw = bytearray()
    for y in range(canvas.height):
        raw.append(0)
        raw.extend(canvas.pixels[y * stride:(y + 1) * stride])
    header = struct.pack(">IIBBBBB", canvas.width, canvas.height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b"")
    )


def _draw_glyph(canvas, glyph, x, y, scale, color, rng):
    slope = rng.uniform(-0.6, 0.6)
    for row, line in enumerate(glyph):
        shift = int(row * slope)
        for col, cell in enumerate(line):
            if cell == "#":
                canvas.rect(x + col * scale + shift, y + row * scale, scale, scale, color)


def generate_captcha_code(length=CAPTCHA_LENGTH):
    rng = random.SystemRandom()
    return "".join(rng.choice(CAPTCHA_ALPHABET) for _ in range(length))


def build_captcha_png(code):
    """Render a small PNG captcha with the standard library only."""
    width, height = 132, 42
    rng = random.SystemRandom()
    canvas = _Canvas(width, height, CAPTCHA_BACKGROUND)

    for _ in range(3):
        canvas.line(
            rng.randint(0, width),
            rng.randint(0, height),
            rng.randint(0, width),
            rng.randint(0, height),
            CAPTCHA_LINE_COLOR,
        )

    for _ in range(28):
        canvas.set(
            rng.randint(0, width - 1),
            rng.randint(0, height - 1),
            CAPTCHA_NOISE_COLOR,
        )

    scale = 4
    glyph_width = 5 * scale
    glyph_height = 7 * scale
    step = width // (len(code) + 1)
    for index, char in enumerate(code):
        glyph = CAPTCHA_GLYPHS.get(char)
        if glyph is None:
            continue
        x = step * (index + 1) - glyph_width // 2 + rng.randint(-2, 2)
        y = (height - glyph_height) // 2 + rng.randint(-3, 3)
        _draw_glyph(canvas, glyph, x, y, scale, rng.choice(CAPTCHA_COLORS), rng)

    return _png_bytes(canvas)


def validate_captcha(request, submitted):
    """Check and consume the captcha stored in the current session."""
    code = request.session.pop("rd_captcha_code", "")
    issued_at = request.session.pop("rd_captcha_ts", 0)
    if not code or not issued_at:
        return False
    try:
        issued_at = float(issued_at)
    except (TypeError, ValueError):
        return False
    if time.time() - issued_at > CAPTCHA_TTL:
        return False

    submitted = (submitted or "").strip().upper()
    if not submitted:
        return False
    return hmac.compare_digest(
        submitted.encode("utf-8", "ignore"), code.encode("utf-8")
    )


def _client_ip(request):
    return (request.META.get("REMOTE_ADDR") or "unknown").strip()


def _rate_targets(request, username):
    ip = _client_ip(request)
    account = (username or "").strip().lower()
    return (
        ("rd:login:ip:%s" % ip, IP_MAX_FAILURES, IP_WINDOW, IP_BLOCK),
        (
            "rd:login:account:%s:%s" % (ip, account),
            LOGIN_MAX_FAILURES,
            LOGIN_WINDOW,
            LOGIN_BLOCK,
        ),
    )


def login_block_seconds(request, username):
    """Return remaining block seconds for this IP / account, 0 when allowed."""
    now = time.time()
    wait = 0
    for key, _, _, _ in _rate_targets(request, username):
        state = cache.get(key) or {}
        try:
            blocked_until = float(state.get("blocked_until", 0))
        except (TypeError, ValueError):
            blocked_until = 0
        if blocked_until > now:
            wait = max(wait, int(ceil(blocked_until - now)))
    return wait


def record_login_failure(request, username):
    now = time.time()
    for key, max_failures, window, block in _rate_targets(request, username):
        state = cache.get(key) or {}
        try:
            first = float(state.get("first", now))
            count = int(state.get("count", 0))
            blocked_until = float(state.get("blocked_until", 0))
        except (TypeError, ValueError):
            first, count, blocked_until = now, 0, 0

        if blocked_until > now:
            continue
        if now - first > window:
            first, count = now, 0

        count += 1
        if count >= max_failures:
            blocked_until = now + block

        cache.set(
            key,
            {"first": first, "count": count, "blocked_until": blocked_until},
            max(window, block) + 60,
        )


def clear_login_failures(request, username):
    key = _rate_targets(request, username)[1][0]
    cache.delete(key)
