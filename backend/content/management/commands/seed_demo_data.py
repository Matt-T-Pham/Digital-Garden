"""Django management command to seed idempotent Cozy-Tech demo data and local Pillow images."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw

from content.models import Category, Post, PostMedia, PostTag, Tag

_BASE83_CHARS = (
    "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz#$%*+,-.:;=?@[]^_{|}~"
)
DEMO_SLUG_PREFIX = "demo-"
DEMO_R2_KEY_PREFIX = "media/demo/"


def _srgb_to_linear(value: int) -> float:
    v = value / 255.0
    if v <= 0.04045:
        return v / 12.92
    return ((v + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(value: float) -> int:
    v = max(0.0, min(1.0, value))
    if v <= 0.0031308:
        return int(v * 12.92 * 255.0 + 0.5)
    return int((1.055 * (v ** (1.0 / 2.4)) - 0.055) * 255.0 + 0.5)


def _sign_pow(val: float, exp: float) -> float:
    return math.copysign(abs(val) ** exp, val)


def _encode83(value: int, length: int) -> str:
    chars: list[str] = []
    for i in range(1, length + 1):
        digit = (value // (83 ** (length - i))) % 83
        chars.append(_BASE83_CHARS[digit])
    return "".join(chars)


def encode_blurhash_from_image(
    image: Image.Image,
    *,
    components_x: int = 4,
    components_y: int = 3,
) -> str:
    """Compute a standard Wolt Base83 BlurHash string from a Pillow image."""
    sample = image.convert("RGB").resize((32, 32), Image.Resampling.BILINEAR)
    width, height = sample.size
    pixels = sample.tobytes()

    linear_r = [_srgb_to_linear(pixels[i]) for i in range(0, len(pixels), 3)]
    linear_g = [_srgb_to_linear(pixels[i + 1]) for i in range(0, len(pixels), 3)]
    linear_b = [_srgb_to_linear(pixels[i + 2]) for i in range(0, len(pixels), 3)]

    factors: list[tuple[float, float, float]] = []
    for y_comp in range(components_y):
        cos_y = [math.cos(math.pi * y_comp * y / height) for y in range(height)]
        for x_comp in range(components_x):
            cos_x = [math.cos(math.pi * x_comp * x / width) for x in range(width)]
            r_sum = 0.0
            g_sum = 0.0
            b_sum = 0.0
            for y in range(height):
                row_offset = y * width
                cy = cos_y[y]
                for x in range(width):
                    basis = cos_x[x] * cy
                    idx = row_offset + x
                    r_sum += basis * linear_r[idx]
                    g_sum += basis * linear_g[idx]
                    b_sum += basis * linear_b[idx]
            norm = 1.0 if (x_comp == 0 and y_comp == 0) else 2.0
            scale = norm / (width * height)
            factors.append((r_sum * scale, g_sum * scale, b_sum * scale))

    dc = factors[0]
    ac = factors[1:]
    result = [_encode83((components_x - 1) + (components_y - 1) * 9, 1)]

    if ac:
        actual_max = max(max(abs(c[0]), abs(c[1]), abs(c[2])) for c in ac)
        quant_max = max(0, min(82, math.floor(actual_max * 166.0 - 0.5)))
        max_val = (quant_max + 1) / 166.0
        result.append(_encode83(quant_max, 1))
    else:
        max_val = 1.0
        result.append(_encode83(0, 1))

    dc_val = (_linear_to_srgb(dc[0]) << 16) + (_linear_to_srgb(dc[1]) << 8) + _linear_to_srgb(dc[2])
    result.append(_encode83(dc_val, 4))

    for r_val, g_val, b_val in ac:
        qr = max(0, min(18, math.floor(_sign_pow(r_val / max_val, 0.5) * 9.0 + 9.5)))
        qg = max(0, min(18, math.floor(_sign_pow(g_val / max_val, 0.5) * 9.0 + 9.5)))
        qb = max(0, min(18, math.floor(_sign_pow(b_val / max_val, 0.5) * 9.0 + 9.5)))
        result.append(_encode83(qr * 19 * 19 + qg * 19 + qb, 2))

    return "".join(result)


@dataclass(frozen=True)
class DemoMediaSpec:
    filename: str
    width: int
    height: int
    top_rgb: tuple[int, int, int]
    bottom_rgb: tuple[int, int, int]
    accent_rgb: tuple[int, int, int]
    motif: str
    alt_text: str
    camera_metadata: dict[str, Any] | None


DEMO_MEDIA_SPECS: dict[str, DemoMediaSpec] = {
    "kelp-cover": DemoMediaSpec(
        filename="kelp-cover.webp",
        width=1600,
        height=900,
        top_rgb=(28, 59, 64),
        bottom_rgb=(17, 34, 38),
        accent_rgb=(111, 148, 117),
        motif="waves",
        alt_text="Sunlight filtering through Pacific giant kelp canopy at Point Lobos",
        camera_metadata={
            "make": "Fujifilm",
            "model": "X-T5",
            "lens_model": "XF16mmF1.4 R WR",
            "focal_length_mm": 16.0,
            "aperture_f": 4.0,
            "shutter_speed": "1/250",
            "iso": 400,
        },
    ),
    "kelp-macro": DemoMediaSpec(
        filename="kelp-macro.webp",
        width=1600,
        height=1067,
        top_rgb=(24, 46, 52),
        bottom_rgb=(42, 74, 68),
        accent_rgb=(212, 122, 82),
        motif="sun",
        alt_text="Nudibranch resting on hydrocoral along the Monterey reef wall",
        camera_metadata={
            "make": "Fujifilm",
            "model": "X-T5",
            "lens_model": "XF80mmF2.8 Macro",
            "focal_length_mm": 80.0,
            "aperture_f": 8.0,
            "shutter_speed": "1/160",
            "iso": 200,
        },
    ),
    "sqlite-desk": DemoMediaSpec(
        filename="sqlite-desk.webp",
        width=1600,
        height=900,
        top_rgb=(44, 40, 36),
        bottom_rgb=(28, 33, 30),
        accent_rgb=(184, 92, 56),
        motif="grid",
        alt_text="Warm tungsten desk setup running SQLite WAL benchmarks and Litestream",
        camera_metadata={
            "make": "Fujifilm",
            "model": "X100VI",
            "lens_model": "Fujinon 23mmF2",
            "focal_length_mm": 23.0,
            "aperture_f": 2.8,
            "shutter_speed": "1/125",
            "iso": 800,
        },
    ),
    "rav4-camp": DemoMediaSpec(
        filename="rav4-camp.webp",
        width=1600,
        height=900,
        top_rgb=(186, 118, 82),
        bottom_rgb=(45, 58, 50),
        accent_rgb=(244, 239, 230),
        motif="ridge",
        alt_text="Dawn fog lifting over the Eastern Sierra ridgeline from the RAV4 tailgate",
        camera_metadata={
            "make": "Fujifilm",
            "model": "X-T5",
            "lens_model": "XF35mmF1.4 R",
            "focal_length_mm": 35.0,
            "aperture_f": 2.0,
            "shutter_speed": "1/500",
            "iso": 160,
        },
    ),
    "rav4-stove": DemoMediaSpec(
        filename="rav4-stove.webp",
        width=1600,
        height=1067,
        top_rgb=(74, 88, 72),
        bottom_rgb=(38, 43, 38),
        accent_rgb=(212, 122, 82),
        motif="sun",
        alt_text="Morning pour-over coffee setup on the fold-out tailgate kitchen",
        camera_metadata={
            "make": "Fujifilm",
            "model": "X-T5",
            "lens_model": "XF35mmF1.4 R",
            "focal_length_mm": 35.0,
            "aperture_f": 2.2,
            "shutter_speed": "1/320",
            "iso": 200,
        },
    ),
    "bjj-mat": DemoMediaSpec(
        filename="bjj-mat.webp",
        width=1600,
        height=900,
        top_rgb=(64, 58, 52),
        bottom_rgb=(36, 33, 30),
        accent_rgb=(184, 92, 56),
        motif="grid",
        alt_text="Evening open-mat notebook sketching half-guard underhook frames",
        camera_metadata=None,
    ),
    "coastal-fog": DemoMediaSpec(
        filename="coastal-fog.webp",
        width=1600,
        height=900,
        top_rgb=(156, 168, 158),
        bottom_rgb=(66, 84, 74),
        accent_rgb=(244, 239, 230),
        motif="waves",
        alt_text="Marine layer drifting across Big Sur coastal bluffs at golden hour",
        camera_metadata={
            "make": "Fujifilm",
            "model": "X100VI",
            "lens_model": "Fujinon 23mmF2",
            "focal_length_mm": 23.0,
            "aperture_f": 5.6,
            "shutter_speed": "1/1000",
            "iso": 125,
        },
    ),
    "alpine-bivouac": DemoMediaSpec(
        filename="alpine-bivouac.webp",
        width=1600,
        height=900,
        top_rgb=(38, 52, 68),
        bottom_rgb=(22, 28, 34),
        accent_rgb=(235, 228, 216),
        motif="ridge",
        alt_text="Leap-day winter bivouac under crisp granite peaks",
        camera_metadata={
            "make": "Fujifilm",
            "model": "X-T5",
            "lens_model": "XF16mmF1.4 R WR",
            "focal_length_mm": 16.0,
            "aperture_f": 2.0,
            "shutter_speed": "2s",
            "iso": 1600,
        },
    ),
}


def generate_cozy_demo_image(spec: DemoMediaSpec, destination: Path) -> str:
    """Render a Cozy-Tech placeholder WebP image via Pillow and return its BlurHash."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (spec.width, spec.height))
    draw = ImageDraw.Draw(img)

    # Smooth vertical gradient background
    r1, g1, b1 = spec.top_rgb
    r2, g2, b2 = spec.bottom_rgb
    for y in range(spec.height):
        t = y / max(1, spec.height - 1)
        color = (
            int(r1 + (r2 - r1) * t),
            int(g1 + (g2 - g1) * t),
            int(b1 + (b2 - b1) * t),
        )
        draw.line([(0, y), (spec.width, y)], fill=color)

    w, h = spec.width, spec.height
    accent = spec.accent_rgb
    dark_band = (
        max(12, r2 - 8),
        max(12, g2 - 8),
        max(12, b2 - 8),
    )

    if spec.motif == "ridge":
        draw.ellipse(
            [int(w * 0.68), int(h * 0.16), int(w * 0.80), int(h * 0.16 + w * 0.12)],
            fill=accent,
        )
        draw.polygon(
            [
                (0, h),
                (0, int(h * 0.68)),
                (int(w * 0.24), int(h * 0.44)),
                (int(w * 0.48), int(h * 0.62)),
                (int(w * 0.74), int(h * 0.36)),
                (w, int(h * 0.58)),
                (w, h),
            ],
            fill=dark_band,
        )
    elif spec.motif == "waves":
        for band_idx in range(4):
            base_y = int(h * (0.52 + band_idx * 0.11))
            pts: list[tuple[int, int]] = [(0, h)]
            for x in range(0, w + 40, 40):
                wave_y = base_y + int(math.sin((x / w) * math.pi * 4 + band_idx) * 26)
                pts.append((x, wave_y))
            pts.append((w, h))
            shade = (
                max(10, int(accent[0] * (0.55 - band_idx * 0.08))),
                max(10, int(accent[1] * (0.55 - band_idx * 0.08))),
                max(10, int(accent[2] * (0.55 - band_idx * 0.08))),
            )
            draw.polygon(pts, fill=shade)
    elif spec.motif == "sun":
        cx, cy, radius = int(w * 0.5), int(h * 0.44), int(min(w, h) * 0.22)
        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=accent)
        draw.rectangle([0, int(h * 0.64), w, h], fill=dark_band)
    else:
        step = 80
        line_color = (
            min(240, r1 + 24),
            min(240, g1 + 24),
            min(240, b1 + 24),
        )
        for x in range(step, w, step):
            draw.line([(x, 0), (x, h)], fill=line_color, width=2)
        for y in range(step, h, step):
            draw.line([(0, y), (w, y)], fill=line_color, width=2)
        card_box = [int(w * 0.18), int(h * 0.22), int(w * 0.82), int(h * 0.78)]
        draw.rounded_rectangle(card_box, radius=24, outline=accent, width=6)

    img.save(destination, format="WEBP", quality=86, method=4)
    return encode_blurhash_from_image(img)


def _safe_prior_year_date(base_date: date, years_back: int) -> date:
    target_year = base_date.year - years_back
    try:
        return base_date.replace(year=target_year)
    except ValueError:
        return date(target_year, base_date.month, 28)


def _local_date_to_utc(local_d: date, hour: int = 16) -> datetime:
    return datetime(local_d.year, local_d.month, local_d.day, hour, 0, 0, tzinfo=UTC)


class Command(BaseCommand):
    """Seed realistic idempotent demo posts, taxonomy, and Pillow WebP media for local testing."""

    help = (
        "Seed idempotent demo categories, tags, multi-year posts (with :::gear-loadout, "
        "On This Day, draft/future entries), and locally generated Pillow WebP images."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--clear",
            action="store_true",
            help="Remove seeded demo posts, demo media records, and generated demo images.",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Allow running even when DJANGO_DEBUG is false.",
        )
        parser.add_argument(
            "--base-url",
            default="http://localhost:8000",
            help="Base URL used to build local demo image public_url values.",
        )
        parser.add_argument(
            "--media-dir",
            default="",
            help="Override output directory for generated demo WebP files (defaults to static).",
        )

    def _default_media_dir(self) -> Path:
        return Path(settings.BASE_DIR) / "content" / "static" / "content" / "demo"

    def handle(self, *args: Any, **options: Any) -> str:
        if not settings.DEBUG and not options["force"]:
            raise CommandError(
                "Refusing to run seed_demo_data when DJANGO_DEBUG is false. "
                "Pass --force if you explicitly intend to seed this database."
            )

        media_dir = (
            Path(options["media_dir"]).resolve()
            if options["media_dir"]
            else self._default_media_dir()
        )

        if options["clear"]:
            return self._clear_demo_data(media_dir)

        base_url = str(options["base_url"]).rstrip("/")
        return self._seed_demo_data(base_url=base_url, media_dir=media_dir)

    def _clear_demo_data(self, media_dir: Path) -> str:
        with transaction.atomic():
            deleted_media, _ = PostMedia.objects.filter(
                r2_object_key__startswith=DEMO_R2_KEY_PREFIX
            ).delete()
            deleted_posts, _ = Post.objects.filter(slug__startswith=DEMO_SLUG_PREFIX).delete()

        removed_files = 0
        if media_dir.exists():
            for path in media_dir.glob("*.webp"):
                path.unlink(missing_ok=True)
                removed_files += 1

        summary = (
            f"Cleared demo data: {deleted_posts} posts, {deleted_media} media rows, "
            f"{removed_files} WebP files."
        )
        self.stdout.write(self.style.SUCCESS(summary))
        return summary

    def _seed_demo_data(self, *, base_url: str, media_dir: Path) -> str:
        today = timezone.now().date()
        one_year_ago = _safe_prior_year_date(today, 1)
        two_years_ago = _safe_prior_year_date(today, 2)
        recent_days_ago = today - timedelta(days=3)
        two_weeks_ago = today - timedelta(days=14)
        future_date = today + timedelta(days=14)

        # 1. Generate local Pillow WebP images + exact BlurHashes
        generated_media: dict[str, tuple[DemoMediaSpec, str, str]] = {}
        for key, spec in DEMO_MEDIA_SPECS.items():
            dest = media_dir / spec.filename
            blurhash = generate_cozy_demo_image(spec, dest)
            public_url = f"{base_url}/static/content/demo/{spec.filename}"
            generated_media[key] = (spec, public_url, blurhash)

        categories_data = [
            ("engineering", "Engineering", "cpu"),
            ("scuba", "Scuba", "waves"),
            ("jiu-jitsu", "Jiu-Jitsu", "shield"),
            ("photography", "Photography", "camera"),
            ("camping", "Camping", "tent"),
        ]
        tags_data = [
            ("software-architecture", "Software Architecture"),
            ("sqlite", "SQLite"),
            ("cloudflare", "Cloudflare"),
            ("monterey", "Monterey"),
            ("cold-water", "Cold Water"),
            ("car-camping-rav4", "Car Camping RAV4"),
            ("bjj-gi", "BJJ Gi"),
            ("macro", "Macro"),
            ("fujifilm", "Fujifilm"),
            ("gear-review", "Gear Review"),
        ]

        posts_data: list[dict[str, Any]] = [
            {
                "slug": "demo-monterey-kelp-drift",
                "title": "Point Lobos Cold-Water Kelp Drift",
                "category": "scuba",
                "tags": ["monterey", "cold-water", "gear-review"],
                "cover_key": "kelp-cover",
                "gallery_keys": ["kelp-macro"],
                "local_date": recent_days_ago,
                "is_draft": False,
                "markdown": (
                    "# Point Lobos Kelp Canopy\n\n"
                    "Dropped into Whalers Cove at 07:30 with 18 meters of crystal-clear visibility "
                    "and an 11C thermocline at 14 meters. Diving slow along the granite wall paid "
                    "off with bright Spanish shawl nudibranchs tucked into the hydrocoral.\n\n"
                    ':::gear-loadout{title="Cold-Water Scuba Rig" category="scuba"}\n'
                    "Tested in 11C Pacific swell with 45-minute bottom time.\n\n"
                    "- Drysuit: Santi E.Lite+ | 3.2 kg | exposure\n"
                    "- Regulator: Apeks XTX50 + DST | 1.1 kg | breathing\n"
                    "- Dive Computer: Shearwater Perdix 2 | 190 g | telemetry\n"
                    "- Primary Light: Halcyon Focus 2.0 | 850 g | lighting\n"
                    "- Backup Spool: 30m Nylon — 4 oz\n"
                    ":::\n\n"
                    "## Buoyancy Notes\n\n"
                    "Shifting 1 kg of trim weight higher onto the tank band flattened my "
                    "horizontal trim noticeably when hovering for macro frames."
                ),
            },
            {
                "slug": "demo-sqlite-wal-litestream-architecture",
                "title": "Running a Single-Tenant Digital Garden on SQLite WAL & Litestream",
                "category": "engineering",
                "tags": ["software-architecture", "sqlite", "cloudflare"],
                "cover_key": "sqlite-desk",
                "gallery_keys": [],
                "local_date": two_weeks_ago,
                "is_draft": False,
                "markdown": (
                    "# Boring Data Layers Win Long-Term\n\n"
                    "This digital garden runs on a single Django Ninja monolith backed by SQLite "
                    "in `WAL` mode with `IMMEDIATE` transactions, continuous Litestream WAL "
                    "replication to Cloudflare R2, and daily `VACUUM INTO` cold snapshots.\n\n"
                    "```sql\n"
                    "PRAGMA journal_mode = WAL;\n"
                    "PRAGMA synchronous = NORMAL;\n"
                    "PRAGMA foreign_keys = ON;\n"
                    "PRAGMA busy_timeout = 5000;\n"
                    "```\n\n"
                    "By caching public SvelteKit routes at the Cloudflare edge with `s-maxage` "
                    "and `stale-while-revalidate`, origin deploys stay completely invisible to "
                    "readers while keeping infrastructure costs tiny."
                ),
            },
            {
                "slug": "demo-rav4-eastern-sierra-camp",
                "title": "Eastern Sierra Dawn: RAV4 Car-Camping Kitchen & Sleep Platform",
                "category": "camping",
                "tags": ["car-camping-rav4", "gear-review", "fujifilm"],
                "cover_key": "rav4-camp",
                "gallery_keys": ["rav4-stove"],
                "local_date": one_year_ago,
                "is_draft": False,
                "markdown": (
                    "# Tailgate Coffee at 2,400 Meters\n\n"
                    "Parked above Bishop just before dusk as temperatures dropped to -2C. Having "
                    "a modular Baltic birch sleep platform inside the RAV4 turned a freezing wind "
                    "advisory into a quiet morning with hot pour-over coffee.\n\n"
                    ':::gear-loadout{title="RAV4 Car-Camping Kitchen" '
                    'category="car-camping-rav4"}\n'
                    "Compact two-person brew and dinner kit stored in one dry tote.\n\n"
                    "- Stove: Snow Peak Home & Camp | 1.4 kg | cooking\n"
                    "- Kettle: GSI Halulite 1L | 180 g | coffee\n"
                    "- Grinder: 1Zpresso JX-Pro (780 g) [coffee]\n"
                    "- Headlamp: Nitecore NU25 | 45 g | lighting\n"
                    "- Titanium Mug: Snow Peak 450ml — 2.5 oz\n"
                    ":::\n\n"
                    "Every item earns its footprint in the cargo bay—no gimmicks, fast teardown."
                ),
            },
            {
                "slug": "demo-on-this-day-coastal-fog-walk",
                "title": "Chasing Coastal Fog Along Highway 1 with a 23mm Prime",
                "category": "photography",
                "tags": ["fujifilm", "macro"],
                "cover_key": "coastal-fog",
                "gallery_keys": [],
                "local_date": two_years_ago,
                "is_draft": False,
                "markdown": (
                    "# One Camera, One Focal Length\n\n"
                    "Spent two quiet hours walking the coastal bluffs as the marine layer rolled "
                    "across the eucalyptus groves. Shooting exclusively at 23mm forced deliberate "
                    "footwork instead of leaning on a zoom ring.\n\n"
                    "> Warm parchment highlights and muted pine shadows hold up far better than "
                    "over-cranked contrast."
                ),
            },
            {
                "slug": "demo-leap-day-alpine-bivouac",
                "title": "Leap-Day Winter Bivouac on the Granite Shelf",
                "category": "camping",
                "tags": ["cold-water", "gear-review"],
                "cover_key": "alpine-bivouac",
                "gallery_keys": [],
                "local_date": date(2024, 2, 29),
                "is_draft": False,
                "markdown": (
                    "# February 29 Under Clear Granite Skies\n\n"
                    "A rare leap-day weather window opened up above treeline. Zero wind after "
                    "midnight, crisp starlight, and a fast morning descent before the sun "
                    "softened the corn snow.\n\n"
                    "This entry also verifies leap-day `02-29` lookups on the indexed "
                    "`published_month_day` generated column."
                ),
            },
            {
                "slug": "demo-half-guard-underhook-study",
                "title": "BJJ Notebook: Coyote Half-Guard Underhook & Knee-Tap Timing",
                "category": "jiu-jitsu",
                "tags": ["bjj-gi"],
                "cover_key": "bjj-mat",
                "gallery_keys": [],
                "local_date": date(2026, 9, 18),
                "is_draft": False,
                "markdown": (
                    "# Winning the Inside Space First\n\n"
                    "Six five-minute positional rounds focused solely on preventing the crossface "
                    "from bottom half-guard. Keeping the top forearm framed tight against the "
                    "collarbone buys the split second needed to shoot a deep underhook to the far "
                    "hip.\n\n"
                    "- Frame before hip-escaping.\n"
                    "- Keep your head tucked beneath their chin to deny the Darce.\n"
                    "- Chain the dogfight knee-tap directly into the roll-under sweep."
                ),
            },
            {
                "slug": "demo-zero-cls-blurhash-pipeline",
                "title": "Zero-CLS Photography: Client-Side EXIF Scrubbing & BlurHash Canvas",
                "category": "engineering",
                "tags": ["software-architecture", "cloudflare", "fujifilm"],
                "cover_key": "sqlite-desk",
                "gallery_keys": [],
                "local_date": date(2026, 7, 11),
                "is_draft": False,
                "markdown": (
                    "# Stripping GPS Before a Single Byte Leaves the Browser\n\n"
                    "High-resolution photography carries GPS coordinates and camera serial numbers "
                    "by default. Re-encoding uploads through an HTML5 Canvas scrubs all binary "
                    "EXIF segments client-side while preserving allowlisted exposure values "
                    "(aperture, shutter speed, ISO, focal length) for the garden archive."
                ),
            },
            {
                "slug": "demo-kimura-trap-transitions",
                "title": "Open Mat Debrief: Kimura Trap to Back-Take Mechanics",
                "category": "jiu-jitsu",
                "tags": ["bjj-gi"],
                "cover_key": None,
                "gallery_keys": [],
                "local_date": date(2026, 4, 22),
                "is_draft": False,
                "markdown": (
                    "# Controlling the Shoulder Line\n\n"
                    "Rather than forcing a low-percentage finish from top half-guard, using the "
                    "Kimura grip as a rotational lever reliably exposes the far shoulder and sets "
                    "up a clean chair-sit back take."
                ),
            },
            {
                "slug": "demo-street-photography-minimal-kit",
                "title": "Minimalist Rainy-Day Street Photography Loadout",
                "category": "photography",
                "tags": ["fujifilm", "gear-review"],
                "cover_key": "coastal-fog",
                "gallery_keys": [],
                "local_date": date(2025, 11, 5),
                "is_draft": False,
                "markdown": (
                    "# Travelling Light in Pacific Drizzle\n\n"
                    "Weather sealing matters far more than extra megapixels when mist starts "
                    "rolling in off the bay.\n\n"
                    ':::gear-loadout{title="Rainy Street Kit" category="photography"}\n'
                    "- Body: Fujifilm X100VI | 521 g | camera\n"
                    "- Filter: Weather-Resistant Adapter + UV | 38 g | protection\n"
                    "- Spare Battery: NP-W126S (50 g) [power]\n"
                    "- Sling: Peak Design 3L | 355 g | carry\n"
                    ":::"
                ),
            },
            {
                "slug": "demo-fts5-porter-stemming-notes",
                "title": "Sub-10ms Full-Text Search with SQLite FTS5 & Guarded Triggers",
                "category": "engineering",
                "tags": ["sqlite", "software-architecture"],
                "cover_key": None,
                "gallery_keys": [],
                "local_date": date(2025, 8, 19),
                "is_draft": False,
                "markdown": (
                    "# Why External-Content FTS5 Triggers Must Be Guarded\n\n"
                    "In SQLite FTS5 external-content tables, issuing a `'delete'` command for a "
                    "draft row that was never indexed corrupts the inverted index. Guarding both "
                    "`post_ad` and `post_au` with `old.is_draft = 0 AND old.published_at IS NOT "
                    "NULL` keeps search fast, consistent, and draft-isolated."
                ),
            },
            {
                "slug": "demo-carmel-river-night-dive",
                "title": "Carmel River Beach Night Dive: Bioluminescence & Basket Stars",
                "category": "scuba",
                "tags": ["monterey", "cold-water", "macro"],
                "cover_key": "kelp-macro",
                "gallery_keys": [],
                "local_date": date(2025, 5, 14),
                "is_draft": False,
                "markdown": (
                    "# Turning Off the Primary Light at 12 Meters\n\n"
                    "Once we cleared the surf zone and settled over the sand channel, clicking "
                    "off our lights revealed faint electric-blue bioluminescent trails with every "
                    "fin kick."
                ),
            },
            {
                "slug": "demo-cloudflare-edge-caching-notes",
                "title": "Masking Origin Restarts with Cloudflare s-maxage Stale-While-Revalidate",
                "category": "engineering",
                "tags": ["cloudflare", "software-architecture"],
                "cover_key": None,
                "gallery_keys": [],
                "local_date": date(2024, 10, 8),
                "is_draft": False,
                "markdown": (
                    "# Single-Container Simplicity Without Downtime\n\n"
                    "Persistent SQLite disks can only attach to one container at a time during "
                    "deployments. Serving public SvelteKit pages with `s-maxage=300` and "
                    "`stale-while-revalidate=86400` absorbs 20-second origin restarts silently at "
                    "the edge."
                ),
            },
            # Draft post (MUST stay isolated from public API & feeds)
            {
                "slug": "demo-secret-draft-notes",
                "title": "Unpublished Draft: Secret Cave Survey Coordinates",
                "category": "scuba",
                "tags": ["monterey"],
                "cover_key": None,
                "gallery_keys": [],
                "local_date": today,
                "is_draft": True,
                "markdown": (
                    "# Private Draft\n\n"
                    "This unpublished draft exists to verify that `Post.published` and FTS5 "
                    "never leak drafts to `/api/posts/`, `/api/search/`, or `/rss.xml`."
                ),
            },
            # Future-scheduled post (MUST stay isolated until published_at <= now())
            {
                "slug": "demo-future-expedition-plan",
                "title": "Scheduled Future Post: Channel Islands Liveaboard",
                "category": "scuba",
                "tags": ["cold-water", "gear-review"],
                "cover_key": None,
                "gallery_keys": [],
                "local_date": future_date,
                "is_draft": False,
                "markdown": (
                    "# Scheduled Entry\n\n"
                    "Scheduled two weeks in the future to verify `published_at <= now()` "
                    "enforcement across all public read routes."
                ),
            },
        ]

        with transaction.atomic():
            category_map: dict[str, Category] = {}
            for slug, name, icon_key in categories_data:
                cat, _ = Category.objects.update_or_create(
                    slug=slug,
                    defaults={"name": name, "icon_key": icon_key},
                )
                category_map[slug] = cat

            tag_map: dict[str, Tag] = {}
            for slug, name in tags_data:
                tag, _ = Tag.objects.update_or_create(slug=slug, defaults={"name": name})
                tag_map[slug] = tag

            seeded_posts = 0
            seeded_media = 0

            for entry in posts_data:
                cover_key = entry["cover_key"]
                cover_url: str | None = None
                cover_blurhash: str | None = None
                if cover_key:
                    _, cover_url, cover_blurhash = generated_media[cover_key]

                local_d: date = entry["local_date"]
                is_draft: bool = entry["is_draft"]
                published_at = None if is_draft else _local_date_to_utc(local_d)

                post, _ = Post.objects.update_or_create(
                    slug=entry["slug"],
                    defaults={
                        "title": entry["title"],
                        "excerpt": "",
                        "content_markdown": entry["markdown"],
                        "cover_image_url": cover_url,
                        "cover_blurhash": cover_blurhash,
                        "category": category_map[entry["category"]],
                        "published_at": published_at,
                        "published_local_date": None if is_draft else local_d,
                        "is_draft": is_draft,
                    },
                )
                seeded_posts += 1

                desired_tag_ids = [tag_map[t].id for t in entry["tags"]]
                PostTag.objects.filter(post=post).exclude(tag_id__in=desired_tag_ids).delete()
                for tag_id in desired_tag_ids:
                    PostTag.objects.get_or_create(post=post, tag_id=tag_id)

                media_keys_for_post = [
                    *([cover_key] if cover_key else []),
                    *entry["gallery_keys"],
                ]
                for media_key in media_keys_for_post:
                    spec, public_url, blurhash = generated_media[media_key]
                    r2_key = f"{DEMO_R2_KEY_PREFIX}{entry['slug']}-{spec.filename}"
                    PostMedia.objects.update_or_create(
                        r2_object_key=r2_key,
                        defaults={
                            "post": post,
                            "public_url": public_url,
                            "width": spec.width,
                            "height": spec.height,
                            "blurhash": blurhash,
                            "alt_text": spec.alt_text,
                            "camera_metadata_json": spec.camera_metadata,
                        },
                    )
                    seeded_media += 1

        summary = (
            f"Seeded demo garden: {len(category_map)} categories, {len(tag_map)} tags, "
            f"{seeded_posts} posts (12 published, 1 draft, 1 future-scheduled), "
            f"{seeded_media} PostMedia rows, and {len(generated_media)} Pillow WebP images "
            f"in {media_dir}."
        )
        self.stdout.write(self.style.SUCCESS(summary))
        return summary
