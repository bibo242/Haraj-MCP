"""Find and download the photos of a post."""

from __future__ import annotations

import re
from datetime import datetime, timezone

import httpx

from haraj.constants import USER_AGENT
from haraj.models import Post

KNOWN_CDN_HOSTS = ("mimg6cdn.haraj.com.sa", "img4cdn.haraj.com.sa")
PRIMARY_CDN = KNOWN_CDN_HOSTS[0]

_DATE_RE = re.compile(r"/(\d{4}-\d{1,2}-\d{1,2})/")


def _guess_date_folder(post: Post) -> str:
    for url in post.imagesList:
        match = _DATE_RE.search(url)
        if match:
            return match.group(1)
    dt = datetime.fromtimestamp(post.postDate, tz=timezone.utc)
    return f"{dt.year}-{dt.month}-{dt.day}"


def full_thumb_url(post: Post) -> str | None:
    if not post.thumbURL:
        return None
    if post.thumbURL.startswith("http"):
        return post.thumbURL
    date_folder = _guess_date_folder(post)
    return f"https://{PRIMARY_CDN}/userfiles30/{date_folder}/{post.thumbURL}"


def image_urls(post: Post, max_n: int = 5) -> list[str]:
    urls = list(post.imagesList)
    if not urls and post.thumbURL:
        full = full_thumb_url(post)
        if full:
            urls = [full]
    return urls[:max_n]


async def fetch_images(post: Post, max_n: int) -> list[tuple[str, bytes]]:
    """Download photos as (format, bytes). Photos that cannot be loaded are skipped."""
    photos = []
    # Its own client: the login headers must not reach the image host.
    async with httpx.AsyncClient(timeout=30.0, headers={"User-Agent": USER_AGENT}) as client:
        for url in image_urls(post, max_n=max_n):
            try:
                resp = await client.get(url)
            except httpx.HTTPError:
                continue
            kind, _, fmt = resp.headers.get("content-type", "").partition(";")[0].partition("/")
            if resp.status_code == 200 and kind == "image":
                photos.append((fmt, resp.content))
    return photos
