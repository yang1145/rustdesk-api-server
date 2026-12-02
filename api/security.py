import hmac
import random
import time
from io import BytesIO
from math import ceil

from django.core.cache import cache
from PIL import Image, ImageDraw, ImageFilter, ImageFont

CAPTCHA_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CAPTCHA_LENGTH = 4
CAPTCHA_TTL = 300

LOGIN_MAX_FAILURES = 5
LOGIN_WINDOW = 300
LOGIN_BLOCK = 600

IP_MAX_FAILURES = 20
IP_WINDOW = 600
IP_BLOCK = 600

FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/arial.ttf",
)

CAPTCHA_COLORS = (
    (0, 91, 214),
    (0, 113, 255),
    (11, 79, 168),
    (10, 126, 164),
)


def _load_font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        pass
    for path in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


def generate_captcha_code(length=CAPTCHA_LENGTH):
    rng = random.SystemRandom()
    return "".join(rng.choice(CAPTCHA_ALPHABET) for _ in range(length))


def build_captcha_png(code):
    """Render a small PNG captcha. The answer never appears as plain text."""
    width, height = 132, 42
    rng = random.SystemRandom()
    image = Image.new("RGB", (width, height), (244, 248, 255))
    draw = ImageDraw.Draw(image)

    for _ in range(3):
        draw.line(
            (
                (rng.randint(0, width), rng.randint(0, height)),
                (rng.randint(0, width), rng.randint(0, height)),
            ),
            fill=(178, 204, 240),
            width=1,
        )

    for _ in range(28):
        draw.point(
            (rng.randint(0, width - 1), rng.randint(0, height - 1)),
            fill=(142, 181, 229),
        )

    step = width / (len(code) + 1)
    for index, char in enumerate(code):
        char_font = _load_font(rng.randint(23, 27))
        char_image = Image.new("RGBA", (44, 44), (0, 0, 0, 0))
        char_draw = ImageDraw.Draw(char_image)
        bbox = char_draw.textbbox((0, 0), char, font=char_font)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]
        char_draw.text(
            ((44 - text_w) / 2 - bbox[0], (44 - text_h) / 2 - bbox[1]),
            char,
            font=char_font,
            fill=rng.choice(CAPTCHA_COLORS),
        )
        char_image = char_image.rotate(
            rng.randint(-16, 16),
            resample=Image.Resampling.BICUBIC,
            expand=False,
        )
        x = int(step * (index + 1) - 22 + rng.randint(-2, 2))
        y = int(height / 2 - 22 + rng.randint(-3, 3))
        image.paste(char_image, (x, y), char_image)

    image = image.filter(ImageFilter.SMOOTH)
    buffer = BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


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
