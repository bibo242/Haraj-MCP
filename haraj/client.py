"""Async client for the real haraj.com.sa GraphQL + REST endpoints.

All methods below are wrappers around the actual operations the live
haraj.com.sa front end uses (captured 2026-08-17). No hallucinated filters.
"""

from __future__ import annotations

import asyncio
import logging
import random
from typing import Any, Optional

import httpx

from haraj.auth import HarajAuth
from haraj.constants import (
    GRAPHQL_ENDPOINT,
    GRAPHQL_ORIGIN,
    GRAPHQL_REFERER,
    LIVESTREAM_ENDPOINT,
    SEC_CH_UA,
    SEC_CH_UA_FULL_VERSION_LIST,
    SEC_CH_UA_PLATFORM,
    SEC_CH_UA_PLATFORM_VERSION,
    USER_AGENT,
)
from haraj.models import (
    LivestreamResponse,
    Post,
    SearchResult,
)
from haraj.queries import (
    COMMENTS_QUERY,
    FOLLOW_USER_MUTATION,
    GET_LOCKER_SHIPMENT_OFFER_QUERY,
    GET_OUTGOING_BUY_REQUESTS_LIST_QUERY,
    GET_TRENDING_KEYWORDS_QUERY,
    GET_USER_MENTION_SUGGESTIONS_QUERY,
    IS_FOLLOWING_TAG_QUERY,
    IS_FOLLOWING_USER_QUERY,
    LOGIN_MUTATION,
    NOTES_QUERY,
    POST_CONTACT_QUERY,
    POST_LIKE_INFO_QUERY,
    POSTS_QUERY,
    PROMOTED_POSTS_QUERY,
    REFRESH_ACCESS_TOKEN_MUTATION,
    RELATED_TAGS_QUERY,
    SEARCH_QUERY,
    SELLERS_LIST_QUERY,
    SEARCH_SUGGEST_QUERY,
    SIMILAR_POSTS_QUERY,
    USER_QUERY,
    USER_RATING_SUMMARY_QUERY,
)

log = logging.getLogger("haraj.client")


class HarajError(RuntimeError):
    """Raised on transport or schema errors."""


def _json(resp: httpx.Response) -> dict:
    try:
        return resp.json()
    except ValueError as exc:
        raise HarajError(f"Haraj did not answer with JSON: {resp.text[:200]}") from exc


def _tokens(reply: Optional[dict]) -> dict[str, str]:
    """The tokens of a login or renewal reply, named as in .env."""
    reply = reply or {}
    if reply.get("status") != 200 or not reply.get("accessToken"):
        raise HarajError(reply.get("message") or "Haraj refused the login.")
    tokens = {"HARAJ_JWT": reply["accessToken"]}
    if reply.get("refreshToken"):
        tokens["HARAJ_REFRESH_TOKEN"] = reply["refreshToken"]
    return tokens


class HarajClient:
    def __init__(
        self,
        auth: Optional[HarajAuth] = None,
        *,
        max_retries: int = 4,
        timeout: float = 30.0,
    ) -> None:
        self._auth = auth
        self._token = auth.jwt if auth else None
        self._max_retries = max_retries
        self._timeout = timeout
        self._client: Optional[httpx.AsyncClient] = None

    async def __aenter__(self) -> "HarajClient":
        self._client = httpx.AsyncClient(
            timeout=self._timeout,
            headers=self._base_headers(),
            http2=False,
        )
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def _base_headers(self) -> dict[str, str]:
        login = {}
        if self._auth:
            login["authorization"] = self._auth.authorization_header()
            if self._auth.last_request_id:
                login["lastRequestId"] = self._auth.last_request_id
        return {
            **login,
            "trackId": "",
            "Content-Type": "application/json",
            "Origin": GRAPHQL_ORIGIN,
            "Referer": GRAPHQL_REFERER,
            "User-Agent": USER_AGENT,
            "sec-ch-ua": SEC_CH_UA,
            "sec-ch-ua-platform": SEC_CH_UA_PLATFORM,
            "sec-ch-ua-platform-version": SEC_CH_UA_PLATFORM_VERSION,
            "sec-ch-ua-full-version-list": SEC_CH_UA_FULL_VERSION_LIST,
            "sec-ch-ua-mobile": "?0",
            "sec-ch-ua-bitness": '"64"',
            "sec-ch-ua-arch": '"x86"',
            "sec-ch-ua-model": '""',
            "Accept": "*/*",
            "Sec-GPC": "1",
            "Sec-Fetch-Site": "same-origin",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Dest": "empty",
        }

    # ---- low-level dispatcher ----

    async def _query(self, query_name: str, query: str, variables: dict, *, retry: bool = True) -> Any:
        """POST a GraphQL operation. Returns the raw `data` field.

        Pass retry=False for toggles: a lost reply may still have been applied.
        """
        if self._client is None:
            raise HarajError("HarajClient must be used as an async context manager.")
        url = GRAPHQL_ENDPOINT.format(queryName=query_name)
        body = {"query": query, "variables": variables}

        max_attempts = self._max_retries if retry else 1
        attempt = 0
        while True:
            attempt += 1
            try:
                resp = await self._client.post(url, json=body)
            except httpx.HTTPError as exc:
                if attempt >= max_attempts:
                    raise HarajError(f"HTTP error after {attempt} attempts: {exc}") from exc
                await self._sleep_backoff(attempt)
                continue

            if resp.status_code != 200:
                if resp.status_code in (401, 403):
                    raise HarajError(
                        f"Haraj rejected the login ({resp.status_code}). "
                        "Run `haraj-mcp login` in a terminal."
                    )
                if resp.status_code == 429 and attempt < max_attempts:
                    await self._sleep_backoff(attempt, base=5.0)
                    continue
                if attempt < max_attempts and resp.status_code >= 500:
                    await self._sleep_backoff(attempt)
                    continue
                raise HarajError(f"GraphQL HTTP {resp.status_code}: {resp.text[:300]}")

            data = _json(resp)
            if "errors" in data and data["errors"]:
                raise HarajError(f"GraphQL errors: {data['errors']}")
            return data.get("data") or {}

    async def _sleep_backoff(self, attempt: int, base: float = 2.0) -> None:
        delay = base * (2 ** (attempt - 1)) + random.uniform(0, 1.0)
        log.warning("Retrying after %.1fs (attempt %d)", delay, attempt)
        await asyncio.sleep(delay)

    # Neither is retried: repeated wrong passwords can lock an account, and a
    # refresh token may only work once.
    async def login(self, username: str, password: str) -> dict[str, str]:
        payload = await self._query(
            "login", LOGIN_MUTATION,
            {"username": username, "password": password, "oldToken": ""},
            retry=False,
        )
        return _tokens(payload.get("login"))

    async def renew_login(self, refresh_token: str) -> dict[str, str]:
        payload = await self._query(
            "refreshAccessToken", REFRESH_ACCESS_TOKEN_MUTATION,
            {"refreshToken": refresh_token},
            retry=False,
        )
        return _tokens(payload.get("refreshAccessToken"))

    # =========================================================================
    # Tool methods — one per real haraj operation. Argument lists mirror
    # what the live site actually sends in the captured requests.
    # Pages count from 0 here and from 1 at Haraj, which answers page 0 as
    # page 1, hence `page + 1`.
    # =========================================================================

    # 1. posts (FetchAds) — homepage/tag feed.
    async def fetch_feed(
        self,
        tag: str,
        *,
        city: Optional[str] = None,
        cities: Optional[list[str]] = None,
        page: int = 0,
        limit: int = 21,
        only_with_image: bool = False,
        only_with_video: bool = False,
        order_main_by_post_id: bool = False,
    ) -> dict:
        """Fetch the post feed for a tag."""
        variables: dict[str, Any] = {
            "tag": tag,
            "page": page + 1,
            "limit": limit,
        }
        if city:
            variables["city"] = city
        if cities:
            variables["cities"] = [c for c in cities if c]
        if only_with_image:
            variables["onlyWithImage"] = True
        if only_with_video:
            variables["onlyWithVideo"] = True
        if order_main_by_post_id:
            variables["orderMainByPostId"] = True
        return await self._query("posts", POSTS_QUERY, variables)

    # 2. promotedPosts.
    async def promoted_posts(
        self,
        tag: str,
        *,
        city: Optional[str] = None,
    ) -> list[Post]:
        payload = await self._query("promotedPosts", PROMOTED_POSTS_QUERY, {"tag": tag, "city": city})
        items = (payload.get("promotedPosts") or {}).get("items") or []
        return [Post.model_validate(p) for p in items]

    # 3. relatedTags — cities with post counts for a tag.
    async def related_tags(
        self,
        tag: str,
        *,
        city: Optional[str] = None,
    ) -> list[dict]:
        payload = await self._query(
            "relatedTags", RELATED_TAGS_QUERY, {"tag": tag, "city": city}
        )
        return payload.get("relatedTags") or []

    # 4. isFollowingTag.
    async def is_following_tag(
        self,
        tag: str,
        *,
        city: Optional[str] = None,
        model: Optional[int] = None,
    ) -> bool:
        payload = await self._query(
            "isFollowingTag",
            IS_FOLLOWING_TAG_QUERY,
            {"token": self._token, "tag": tag, "city": city, "model": model},
        )
        return bool(payload.get("isFollowingTag"))

    # 5. search — keyword search (the one the live site uses most).
    async def search(
        self,
        keyword: str,
        *,
        cities: Optional[list[str]] = None,
        city: Optional[str] = None,
        tag: Optional[str] = None,
        tags: Optional[list[str]] = None,
        page: int = 0,
        limit: int = 21,
        only_with_image: bool = False,
        only_with_video: bool = False,
        hide_show_rooms: bool = False,
        order_by_post_id: bool = False,
        during_date: Optional[str] = None,        # "1days" | "3days" | "1week" | "1months"
        near: Optional[str] = None,                # "@lat,lon" e.g. "@26.4336,50.1116"
        price_min: Optional[int] = None,
        price_max: Optional[int] = None,
    ) -> SearchResult:
        """The full search op with the real variable set the live site sends.

        Note: the live site never passes `id`, `authorUsername`, `carExtraInfo`,
        `userLocation`, or `notTag`. Try one live before adding it: `id` is
        ignored, while `priceRange` turned out to work.
        """
        variables: dict[str, Any] = {
            "search": keyword,
            "page": page + 1,
            "limit": limit,
        }
        if cities:
            cleaned = [c for c in cities if c]
            if cleaned:
                variables["cities"] = cleaned
        elif city:
            variables["city"] = city
        if tag:
            variables["tag"] = tag
        if tags:
            variables["tags"] = tags
        if only_with_image:
            variables["onlyWithImage"] = True
        if only_with_video:
            variables["onlyWithVideo"] = True
        if hide_show_rooms:
            variables["hideShowRooms"] = True
        if order_by_post_id:
            variables["orderByPostId"] = True
        if during_date:
            variables["duringDate"] = during_date
        if near:
            variables["near"] = near
        price_range = {}
        if price_min is not None or price_max is not None:
            # At least 1: posts without a price are stored as 0 and would flood the page.
            price_range["min"] = max(price_min or 0, 1)
            if price_max is not None:
                price_range["max"] = price_max
            variables["priceRange"] = price_range

        payload = await self._query("search", SEARCH_QUERY, variables)
        result_payload = payload.get("search") or {}
        result = SearchResult.model_validate(result_payload)
        if price_range:
            # Haraj ignores priceRange in some categories, such as cars, so check again.
            low, high = price_range["min"], price_range.get("max", float("inf"))
            result.items = [p for p in result.items if low <= (p.price_sar or 0) <= high]
        return result

    # 6. posts(id:) — one post by id.
    async def get_post(self, post_id: int) -> Optional[Post]:
        payload = await self._query("posts", POSTS_QUERY, {"id": [post_id]})
        for raw in (payload.get("posts") or {}).get("items") or []:
            if raw.get("id") == post_id:
                return Post.model_validate(raw)
        return None

    # similarPosts — related groups only; the post itself is not in the reply.
    async def similar_posts(self, post_id: int) -> dict:
        payload = await self._query(
            "similarPosts", SIMILAR_POSTS_QUERY,
            {"id": post_id, "lat": None, "lon": None},
        )
        return payload.get("similarPosts") or {}

    # 7. postLikeInfo.
    async def post_like_info(self, post_id: int) -> dict:
        payload = await self._query(
            "postLikeInfo", POST_LIKE_INFO_QUERY,
            {"id": post_id, "token": self._token},
        )
        return payload.get("postLikeInfo") or {}

    # 8. comments.
    async def comments(
        self,
        post_id: int,
        *,
        page: int = 0,
        oldest_first: bool = True,
        newest_first: bool = False,
    ) -> dict:
        payload = await self._query(
            "comments", COMMENTS_QUERY,
            {
                "postId": post_id,
                "commentsId": None,
                "page": page + 1,
                "token": self._token,
                "newestFirst": newest_first,
                "oldestFirst": oldest_first,
            },
        )
        return payload.get("comments") or {}

    # 9. user (full profile).
    async def user(
        self,
        *,
        username: Optional[str] = None,
        id: Optional[int] = None,
        handler: Optional[str] = None,
        rating_summary_only: bool = False,
    ) -> dict:
        query = USER_RATING_SUMMARY_QUERY if rating_summary_only else USER_QUERY
        payload = await self._query(
            "user", query,
            {
                "token": self._token,
                "id": id,
                "username": username,
                "handler": handler,
            },
        )
        return (payload.get("user") or {}) if not rating_summary_only \
            else ((payload.get("user") or {}).get("ratingSummery") or {})

    # 10. isFollowingUser.
    async def is_following_user(self, username: str) -> bool:
        payload = await self._query(
            "isFollowingUser", IS_FOLLOWING_USER_QUERY,
            {"token": self._token, "username": username},
        )
        return bool(payload.get("isFollowingUser"))

    # 11. notes — user notifications.
    async def notes(self, *, set_read: bool = False) -> dict:
        payload = await self._query(
            "notes", NOTES_QUERY,
            {"token": self._token, "setRead": set_read},
        )
        return payload.get("notes") or {}

    # 12. sellersList.
    async def sellers_list(
        self,
        tags: list[str],
        *,
        page: int = 0,
    ) -> dict:
        payload = await self._query(
            "sellersList", SELLERS_LIST_QUERY,
            {"tags": tags, "page": page + 1},
        )
        return payload.get("sellersList") or {}

    # 13. getLockerShipmentOffer.
    async def locker_shipment_offer(self, post_id: int) -> dict:
        payload = await self._query(
            "getLockerShipmentOffer", GET_LOCKER_SHIPMENT_OFFER_QUERY,
            {"postId": post_id},
        )
        return payload.get("getLockerShipmentOffer") or {}

    # 14. postContact.
    async def post_contact(
        self,
        post_id: int,
        *,
        is_manual_request: bool = False,
    ) -> dict:
        payload = await self._query(
            "postContact", POST_CONTACT_QUERY,
            {"postId": post_id, "isManualRequest": is_manual_request},
        )
        return payload.get("postContact") or {}

    # 15. followUser — mutation.
    async def follow_user(self, username: str) -> bool:
        payload = await self._query(
            "followUser", FOLLOW_USER_MUTATION,
            {"token": self._token, "username": username},
            retry=False,
        )
        return bool(payload.get("followUser"))

    # 17. searchSuggest — autocomplete. NOTE the typo `initalChars`.
    async def search_suggest(
        self,
        prefix: str,
        *,
        tag: Optional[str] = None,
    ) -> list[str]:
        payload = await self._query(
            "searchSuggest", SEARCH_SUGGEST_QUERY,
            {"initalChars": prefix, "tag": tag},
        )
        return (payload.get("searchSuggest") or {}).get("keywords") or []

    # 18. getTrendingKeywords.
    async def trending_keywords(self, range_in_days: int = 7) -> list[dict]:
        payload = await self._query(
            "getTrendingKeywords", GET_TRENDING_KEYWORDS_QUERY,
            {"rangeInDays": range_in_days},
        )
        return payload.get("getTrendingKeywords") or []

    # 19. getOutgoingBuyRequestsList — escrow history.
    async def outgoing_buy_requests(self, page: int = 0) -> dict:
        payload = await self._query(
            "getOutgoingBuyRequestsList", GET_OUTGOING_BUY_REQUESTS_LIST_QUERY,
            {"page": page},
        )
        return payload.get("getOutgoingBuyRequestsList") or {}

    # 20. getUserMentionSuggestions.
    async def user_mention_suggestions(self) -> list[dict]:
        payload = await self._query(
            "getUserMentionSuggestions", GET_USER_MENTION_SUGGESTIONS_QUERY, {}
        )
        return payload.get("getUserMentionSuggestions") or []

    # =========================================================================
    # Non-GraphQL: livestream REST endpoint
    # =========================================================================

    async def live_streams(self, limit: int = 40) -> LivestreamResponse:
        """Fetch currently-open haraj live shopping streams.

        Non-GraphQL — uses `https://livestream.haraj.com.sa/streams?limit=N`.
        The server caps `limit` at 40 in practice.
        """
        if self._client is None:
            raise HarajError("HarajClient must be used as an async context manager.")
        try:
            resp = await self._client.get(LIVESTREAM_ENDPOINT, params={"limit": limit})
        except httpx.HTTPError as exc:
            raise HarajError(f"HTTP error: {exc}") from exc
        if resp.status_code != 200:
            raise HarajError(
                f"Livestream HTTP {resp.status_code}: {resp.text[:200]}"
            )
        return LivestreamResponse.model_validate(_json(resp))