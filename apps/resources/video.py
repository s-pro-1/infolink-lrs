"""YouTube link handling.

Only YouTube links are accepted. We never download or copy videos: we store the
11-character video id and rebuild every URL ourselves from that id, so nothing
the user typed is ever placed into a page except the validated id.
"""
import json
import re
import urllib.request
from urllib.parse import parse_qs, quote, urlparse

from django.conf import settings
from django.core.exceptions import ValidationError

ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "www.youtu.be"}
MESSAGE = "Enter a YouTube video link, for example https://www.youtube.com/watch?v=..."


def parse_youtube_url(raw):
    """Return the video id, or raise ValidationError. Playlists, channels,
    other websites, look-alike domains and links with credentials are refused."""
    raw = (raw or "").strip()
    if not raw or len(raw) > 300:
        raise ValidationError(MESSAGE)
    if "://" not in raw:
        raw = "https://" + raw
    try:
        parts = urlparse(raw)
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        raise ValidationError(MESSAGE)
    if parts.scheme not in ("http", "https") or host not in HOSTS \
            or parts.username or parts.password or port is not None:
        raise ValidationError(MESSAGE)

    video_id = None
    if host.endswith("youtu.be"):
        video_id = parts.path.strip("/").split("/")[0]
    elif parts.path == "/watch":
        video_id = (parse_qs(parts.query).get("v") or [None])[0]
    else:
        match = re.match(r"^/(?:shorts|embed|live)/([^/?#]+)", parts.path)
        video_id = match.group(1) if match else None
    if not video_id or not ID_RE.match(video_id):
        raise ValidationError(MESSAGE)
    return video_id


def canonical_url(video_id):
    return f"https://www.youtube.com/watch?v={video_id}"


def thumbnail_url(video_id):
    return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"


def fetch_title(video_id):
    """Ask YouTube's public oEmbed endpoint for the title. Fails soft: returns None
    on any problem (offline, timeout, private video) and the uploader types a title."""
    if not settings.VIDEO_FETCH_TITLES:
        return None
    url = "https://www.youtube.com/oembed?format=json&url=" + quote(canonical_url(video_id), safe="")
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "LearningResourceHub/1.0"})
        with urllib.request.urlopen(request, timeout=4) as response:
            data = json.loads(response.read(65536).decode("utf-8", "replace"))
        return str(data.get("title", "")).strip()[:200] or None
    except Exception:  # noqa: BLE001 - any failure just means "no automatic title"
        return None
