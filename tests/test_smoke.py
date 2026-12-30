"""Smoke tests for haraj-mcp.

Tests:
  1. All tools register with FastMCP.
  2. The version URL in constants.py is the live one (2026-08-11).
  3. The sec-ch-ua-platform-version header is in default headers.
  4. The searchSuggest query preserves the initalChars typo.
  5. The search query has duringDate + near variables (not hallucinated ones).
  6. Compact serializer has the right keys.
  7. JWT validation works (valid, expired, malformed).
  8. check_auth errors cleanly when .env is missing.
  9. End-to-end stdio: server responds to JSON-RPC initialize + tools/list.
 10. Tool descriptors mention the real argument names.
 11. Every tool declares all four annotation hints as booleans.
 12. Every tool parameter has a schema description.

Run:    python tests/test_smoke.py
"""

from __future__ import annotations

import asyncio
import base64
import json
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

# Make src/ importable when running from the project root.
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))


def banner(label: str) -> None:
    print(f"\n=== {label} ===", flush=True)


def make_jwt(payload: dict) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').rstrip(b"=").decode()
    body = base64.urlsafe_b64encode(json.dumps(payload).encode()).rstrip(b"=").decode()
    return f"{header}.{body}.sig"


def write_env(**values: str) -> str:
    """Write a throwaway .env and return its path."""
    path = Path(tempfile.mkdtemp()) / ".env"
    path.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
    return str(path)


def logged_in_env() -> str:
    return write_env(HARAJ_JWT=make_jwt({"id": "1", "exp": time.time() + 3600}),
                     LAST_REQUEST_ID="1:2:3")


@contextmanager
def fake_haraj(answer):
    """Reply to every HTTP request with answer(request) instead of the network."""
    client = partial(httpx.AsyncClient, transport=httpx.MockTransport(answer))
    with patch("httpx.AsyncClient", client):
        yield


def graphql(request) -> tuple[str, dict]:
    """The operation name and variables of a captured request."""
    return request.url.params["queryName"], json.loads(request.content)["variables"]


def data(**fields) -> httpx.Response:
    return httpx.Response(200, json={"data": fields})


def raw_post(**fields) -> dict:
    return {"id": 1, "title": "t", "postDate": 1, "updateDate": 2, "authorUsername": "seller",
            "authorId": 1, "URL": "1/x/", "bodyTEXT": "", "price": None, **fields}


# --- 1. all tools register ---

def test_server_registers_all_tools():
    from haraj_mcp import tools as t
    from haraj_mcp.server import build_server
    mcp = build_server()
    async def list_tools():
        return await mcp.list_tools()
    names = {x.name for x in asyncio.run(list_tools())}
    expected = set(t.TOOL_NAMES)
    missing = expected - names
    extra = names - expected
    assert not missing, f"tools registered in server but missing from TOOL_NAMES: {missing}"
    assert not extra, f"tools in server but not in TOOL_NAMES: {extra}"
    print(f"  OK  all {len(names)} tools registered: {sorted(names)}")


# --- 2. live version URL is set ---

def test_version_url_is_current():
    from haraj.constants import GRAPHQL_ENDPOINT
    # The endpoint uses a {queryName} placeholder now; check the version arg.
    assert "2026-08-11" in GRAPHQL_ENDPOINT, (
        f"GRAPHQL_ENDPOINT version is not 2026-08-11: {GRAPHQL_ENDPOINT!r}"
    )
    assert "ukCF3x0g-lr4r-fkTY-1Uqm-YZs991uGF01vv3" in GRAPHQL_ENDPOINT, "clientId missing"
    print(f"  OK  endpoint uses live version + clientId")


# --- 3. sec-ch-ua-platform-version header is sent ---

def test_platform_version_header():
    # Build a client and inspect its headers.
    from haraj_mcp.auth import load_auth_from_env
    from haraj_mcp import tools as t
    from haraj_mcp.auth import HarajAuth
    from haraj.client import HarajClient
    import asyncio

    auth = HarajAuth(jwt="eyJ.fake.jwt", last_request_id="1:2:3")
    client = HarajClient(auth)
    # _base_headers is a method; call it.
    headers = client._base_headers()
    assert "sec-ch-ua-platform-version" in headers, "missing sec-ch-ua-platform-version"
    assert headers["sec-ch-ua-platform-version"] == '""', (
        f"sec-ch-ua-platform-version should be empty string, got {headers['sec-ch-ua-platform-version']!r}"
    )
    # Also confirm the other client hints are present
    for h in ("sec-ch-ua", "sec-ch-ua-platform", "sec-ch-ua-full-version-list",
             "sec-ch-ua-mobile", "sec-ch-ua-bitness", "sec-ch-ua-arch", "sec-ch-ua-model"):
        assert h in headers, f"missing {h}"
    print(f"  OK  all client hints present, platform-version is empty string")


# --- 4. searchSuggest preserves the initalChars typo ---

def test_searchsuggest_typo():
    from haraj.queries import SEARCH_SUGGEST_QUERY
    # The live wire uses the typo. If we "fix" it, the server rejects the query.
    assert "$initalChars:" in SEARCH_SUGGEST_QUERY, "initalChars typo not preserved"
    assert "$initialChars:" not in SEARCH_SUGGEST_QUERY, "should NOT have $initialChars (with two i's)"
    # Sanity: the inner var ref is the same typo
    assert "initalChars: $initalChars" in SEARCH_SUGGEST_QUERY, "query body must use the same typo"
    print(f"  OK  searchSuggest uses the initalChars typo as the live server expects")


# --- 5. search has the real variable set, not hallucinated ones ---

def test_search_has_real_variables():
    from haraj.queries import SEARCH_QUERY
    # The variables the live site actually uses
    for v in ("$search", "$page", "$cities", "$duringDate", "$near",
              "$orderByPostId", "$tag", "$onlyWithImage"):
        assert v in SEARCH_QUERY, f"search op missing real variable {v}"
    print(f"  OK  search op has the real variable set")


# --- 6. compact serializer has the right keys ---

def test_compact_post_shape():
    from haraj_mcp.tools import _compact
    from haraj.models import Post
    p = Post.model_validate({
        "id": 185926519,
        "title": "للبيع شاشة BenQ",
        "postDate": 1785729404,
        "updateDate": 1785997335,
        "authorUsername": "a",
        "authorId": 1,
        "URL": "11185926519/x/",
        "bodyTEXT": "للبيع شاشة BenQ",
        "bodyHTML": "",
        "thumbURL": "x.jpg",
        "hasImage": True,
        "hasVideo": False,
        "city": "الشرقيه",
        "geoCity": "الدمام",
        "geoNeighborhood": "بدر",
        "tags": ["شاشات"],
        "imagesList": ["https://mimg6cdn.haraj.com.sa/test.jpg"],
        "price": {"formattedPrice": "650", "inputPrice": "650"},
    })
    c = _compact(p)
    expected_keys = {
        "id", "title", "price_sar", "price_display", "url",
        "city", "geo_city", "post_date", "has_image",
        "image_count", "thumb_urls", "tags", "has_price",
        "author_username", "update_date", "body",
    }
    assert set(c.keys()) == expected_keys, f"keys mismatch: {set(c.keys()) ^ expected_keys}"
    assert c["thumb_urls"] == ["https://mimg6cdn.haraj.com.sa/test.jpg"]
    assert c["image_count"] == 1
    print(f"  OK  compact dict has exactly the {len(expected_keys)} expected keys")


def test_compact_has_seller_cursor_and_short_body():
    from haraj_mcp.tools import _compact
    from haraj.models import Post
    c = _compact(Post.model_validate(raw_post(authorUsername="ali", updateDate=99, bodyTEXT="x" * 500)))
    assert c["author_username"] == "ali", "needed to look the seller up"
    assert c["update_date"] == 99, "needed as the before_update_date cursor"
    assert c["body"] == "x" * 200, "the description must be cut to 200 characters"
    print("  OK  compact dict has the seller, the paging cursor and a short body")


def test_compact_thumb_cap_at_three():
    """A post with 5 images should return exactly 3 thumb_urls."""
    from haraj_mcp.tools import _compact
    from haraj.models import Post
    urls = [f"https://mimg6cdn.haraj.com.sa/img{i}.jpg" for i in range(5)]
    p = Post.model_validate({
        "id": 1, "title": "t", "postDate": 1, "updateDate": 1,
        "authorUsername": "a", "authorId": 1, "URL": "1/x/",
        "bodyTEXT": "", "bodyHTML": "", "thumbURL": "x.jpg",
        "hasImage": True, "hasVideo": False,
        "city": "x", "geoCity": "y", "tags": [],
        "imagesList": urls,
        "price": None,
    })
    c = _compact(p)
    assert c["image_count"] == 5, f"image_count should be 5 (total), got {c['image_count']}"
    assert len(c["thumb_urls"]) == 3, f"thumb_urls should be capped at 3, got {len(c['thumb_urls'])}"
    assert c["thumb_urls"] == urls[:3], "should return the first 3 URLs in order"
    print(f"  OK  5-image post -> thumb_urls capped at 3, image_count=5")


# --- 7. JWT validation ---

def test_jwt_validation():
    from haraj_mcp.auth import jwt_status

    future = time.time() + 3600
    s = jwt_status(make_jwt({"id": "123", "exp": future}))
    assert s["ok"] is True
    assert s["seconds_remaining"] > 3500
    assert s["user_id"] == "123"

    past = time.time() - 3600
    s = jwt_status(make_jwt({"id": "123", "exp": past}))
    assert s["ok"] is False
    assert "expired" in s["error"].lower()

    s = jwt_status("not.a.real.jwt")
    assert s["ok"] is False
    print(f"  OK  JWT validation: valid/expired/malformed all detected")


# --- 8. check_auth missing .env ---

def test_check_auth_missing():
    from haraj_mcp import tools
    out = asyncio.run(tools.check_auth(auth_path="/tmp/does_not_exist_at_all.env"))
    assert out["ok"] is False
    assert "HARAJ_JWT" in out["error"]
    print(f"  OK  check_auth errors cleanly when .env is missing")


# --- 9. end-to-end stdio ---

def test_stdio_e2e():
    """Spawn the server, send JSON-RPC initialize + tools/list, confirm response.

    Reads both replies before closing stdin: closing it shuts the server
    down, possibly before it has answered.
    """
    proc = subprocess.Popen(
        [sys.executable, "-m", "haraj_mcp"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    watchdog = threading.Timer(15, proc.kill)  # a silent server must not hang the test
    watchdog.start()
    try:
        messages = (
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                        "params": {"protocolVersion": "2024-11-05",
                                   "capabilities": {},
                                   "clientInfo": {"name": "smoke", "version": "0"}}})
            + "\n"
            + json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})
            + "\n"
            + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            + "\n"
        )
        proc.stdin.write(messages)
        proc.stdin.flush()
        responses = [json.loads(proc.stdout.readline() or "{}") for _ in range(2)]
    finally:
        watchdog.cancel()
        proc.kill()
        proc.communicate()
    init = responses[0]
    assert init.get("id") == 1
    assert "result" in init, f"no result in initialize: {init}"
    assert init["result"].get("serverInfo", {}).get("name") == "haraj"
    tools_resp = responses[1]
    assert tools_resp.get("id") == 2
    tool_names = {t["name"] for t in tools_resp["result"]["tools"]}
    from haraj_mcp.tools import TOOL_NAMES
    expected_tools = set(TOOL_NAMES)
    missing = expected_tools - tool_names
    assert not missing, f"missing tools from stdio response: {missing}"
    print(f"  OK  stdio server exposes all {len(tool_names)} tools")


# --- 10. tools/list descriptors include key real args ---

def test_tool_descriptors_mention_real_args():
    from haraj_mcp.server import build_server
    mcp = build_server()
    async def list_tools():
        return await mcp.list_tools()
    tools = {t.name: t for t in asyncio.run(list_tools())}
    # search must mention duringDate (a real live variable) but NOT
    # carExtraInfo (a never-used hallucinated variable the old client had)
    search_desc = tools["search"].description
    assert "during_date" in search_desc or "duringDate" in search_desc, (
        "search tool description should mention during_date"
    )
    # search_suggest must say "prefix" (not "initial_chars")
    suggest_desc = tools["search_suggest"].description
    assert "prefix" in suggest_desc
    print(f"  OK  tool descriptors mention real variable names")


# --- 11. every tool declares all four annotation hints as booleans ---

def test_all_tools_have_full_annotations():
    """OpenAI's directory rejects tools missing any of the four hints, or
    with non-boolean values. Assert every tool declares all four."""
    from haraj_mcp.server import build_server

    mcp = build_server()

    async def list_tools():
        return await mcp.list_tools()

    hints = ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")
    # Tools that mutate remote state must not claim to be read-only.
    mutating = {"notes", "follow_user"}
    for tool in asyncio.run(list_tools()):
        ann = tool.annotations
        assert ann is not None, f"{tool.name} has no annotations"
        for hint in hints:
            value = getattr(ann, hint)
            assert isinstance(value, bool), (
                f"{tool.name}.{hint} must be a boolean, got {value!r}"
            )
        if tool.name in mutating:
            assert ann.readOnlyHint is False, f"{tool.name} mutates but claims readOnly"
        else:
            assert ann.readOnlyHint is True, f"{tool.name} should be read-only"
        # None of these tools destroy data.
        assert ann.destructiveHint is False, f"{tool.name} should not be destructive"
    print(f"  OK  all tools declare all four boolean annotation hints")


# --- 12. every tool parameter carries a schema description ---

def test_all_params_have_descriptions():
    """TDQS (Glama) penalizes 0% schema description coverage, and agents
    can't infer parameter intent from bare types. Assert every parameter
    of every tool has a non-empty description in its JSON schema."""
    from haraj_mcp.server import build_server

    mcp = build_server()

    async def list_tools():
        return await mcp.list_tools()

    total = 0
    undocumented = []
    for tool in asyncio.run(list_tools()):
        props = (tool.inputSchema or {}).get("properties", {})
        for name, spec in props.items():
            total += 1
            if not spec.get("description"):
                undocumented.append(f"{tool.name}.{name}")
    assert not undocumented, f"parameters missing descriptions: {undocumented}"
    assert total >= 52, f"expected at least 52 documented parameters, got {total}"
    print(f"  OK  all {total} tool parameters have schema descriptions")


# --- 13. post details and similar posts ---

def test_get_post_details_returns_the_requested_post():
    from haraj_mcp import tools

    def answer(request):
        op, variables = graphql(request)
        if op == "posts":
            wanted = variables.get("id") == [42]
            return data(posts={"items": [raw_post(id=42, title="the post")] if wanted else []})
        return data(similarPosts={"id": 42, "groupTags": []})

    with fake_haraj(answer):
        found = asyncio.run(tools.get_post_details(42, auth_path=logged_in_env()))
        short = asyncio.run(tools.get_post_details(42, full=False, auth_path=logged_in_env()))
        missing = asyncio.run(tools.get_post_details(7, auth_path=logged_in_env()))
    assert found["post"].get("title") == "the post", f"wrong post returned: {found}"
    assert "bodyTEXT" in found["post"] and "bodyTEXT" not in short["post"], "full=False must be compact"
    assert missing["ok"] is False, "an unknown id must be reported as not found"
    print("  OK  get_post_details returns the post that was asked for")


def test_similar_posts_are_grouped_and_compact():
    from haraj_mcp import tools

    def answer(request):
        return data(similarPosts={"id": 42, "groupTags": [
            {"tag": "cars", "city": "x", "posts": {"items": [raw_post(id=5)]}},
            {"tag": "empty", "city": None, "posts": None},
        ]})

    with fake_haraj(answer):
        out = asyncio.run(tools.similar_posts(42, auth_path=logged_in_env()))
    assert [g["tag"] for g in out["groups"]] == ["cars", "empty"]
    assert out["groups"][0]["posts"][0]["id"] == 5
    assert "bodyTEXT" not in out["groups"][0]["posts"][0], "similar posts must be compact"
    print("  OK  similar_posts returns compact groups")


# --- login setup ---

def test_login_values_are_read_forgivingly():
    from haraj_mcp.auth import AuthError, load_auth_from_env
    pasted = load_auth_from_env(write_env(HARAJ_JWT="Bearer eyJ.a.b", LAST_REQUEST_ID="1:2:3"))
    assert pasted.authorization_header() == "Bearer eyJ.a.b", "'Bearer ' must not be doubled"

    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    jwt = next(l for l in example.splitlines() if l.startswith("HARAJ_JWT=")).partition("=")[2]
    try:
        load_auth_from_env(write_env(HARAJ_JWT=jwt, LAST_REQUEST_ID="1:2:3"))
        raise SystemExit("the untouched example token was accepted")
    except AuthError as exc:
        assert "not set" in str(exc)

    with patch.dict("os.environ", {"HARAJ_JWT": "eyJ.env.b", "LAST_REQUEST_ID": "1:2:3"}):
        assert load_auth_from_env(write_env(HARAJ_JWT="eyJ.file.b")).jwt == "eyJ.env.b"
    print("  OK  login values: Bearer prefix, untouched example and environment variables")


def test_unrelated_env_file_does_not_hide_the_login():
    from haraj_mcp.auth import load_auth_from_env
    home, cwd = Path(logged_in_env()).parent, Path(write_env(OTHER_APP="1")).parent
    with patch("pathlib.Path.cwd", return_value=cwd), patch("pathlib.Path.home", return_value=home):
        assert load_auth_from_env().last_request_id == "1:2:3"
    print("  OK  an unrelated .env in the working folder is skipped")


# --- 14. login is only needed for account tools ---

def test_public_tools_work_without_a_valid_login():
    from haraj_mcp import tools
    seen = []

    def answer(request):
        seen.append(request)
        return data(search={"items": [raw_post()]}, comments={"items": []})

    expired = write_env(HARAJ_JWT=make_jwt({"exp": time.time() - 60}), LAST_REQUEST_ID="1:2:3")
    with fake_haraj(answer):
        for env in ("/tmp/does_not_exist_at_all.env", expired):
            out = asyncio.run(tools.search("x", auth_path=env))
            assert out.get("count") == 1, f"search must work logged out: {out}"
            assert "error" not in asyncio.run(tools.comments(1, auth_path=env))
    assert all("authorization" not in r.headers for r in seen), "must not send a dead token"
    print("  OK  public tools work with a missing or expired login")


def test_account_tools_ask_for_login_without_calling_haraj():
    from haraj_mcp import tools
    calls = []

    def answer(request):
        calls.append(request)
        return data()

    env = write_env(HARAJ_JWT=make_jwt({"exp": time.time() - 60}), LAST_REQUEST_ID="1:2:3")
    with fake_haraj(answer):
        for call in (tools.notes(auth_path=env), tools.follow_user("a", auth_path=env),
                     tools.is_following_user("a", auth_path=env), tools.is_following_tag("a", auth_path=env),
                     tools.outgoing_buy_requests(auth_path=env), tools.user_mention_suggestions(auth_path=env),
                     tools.locker_shipment_offer(1, auth_path=env), tools.post_contact(1, auth_path=env)):
            out = asyncio.run(call)
            assert out.get("ok") is False and "expired" in out["error"], out
    assert not calls, "an expired login must be reported before calling Haraj"
    print("  OK  account tools report an expired login")


# --- 15. retries ---

def test_follow_user_is_never_sent_twice():
    from haraj_mcp import tools
    calls = []

    def lost_reply(request):
        calls.append(request)
        raise httpx.ReadTimeout("reply lost", request=request)

    def server_error(request):
        calls.append(request)
        return httpx.Response(502)

    with patch("haraj.client.HarajClient._sleep_backoff", AsyncMock()):
        for answer in (lost_reply, server_error):
            calls.clear()
            with fake_haraj(answer):
                out = asyncio.run(tools.follow_user("a", auth_path=logged_in_env()))
            assert out["ok"] is False
            assert len(calls) == 1, f"a toggle sent {len(calls)} times can undo itself"
        calls.clear()
        with fake_haraj(server_error):
            asyncio.run(tools.search("x", auth_path=logged_in_env()))
        assert len(calls) == 4, "reads must still be retried"
    print("  OK  follow_user is sent once, reads are retried")


def test_network_trouble_gives_a_clear_error():
    from haraj_mcp import tools

    def down(request):
        raise httpx.ConnectError("no route", request=request)

    def web_page(request):
        return httpx.Response(200, text="<html>maintenance</html>")

    with patch("haraj.client.HarajClient._sleep_backoff", AsyncMock()):
        for answer in (down, web_page):
            with fake_haraj(answer):
                for call in (tools.live_streams, partial(tools.search, "x")):
                    try:
                        out = asyncio.run(call(auth_path=logged_in_env()))
                    except Exception as exc:
                        raise AssertionError(f"tool crashed with {type(exc).__name__}") from exc
                    assert out["ok"] is False and out["error"], out
    print("  OK  network trouble is reported as an error")


# --- 16. paging ---

def test_second_page_is_not_a_copy_of_the_first():
    """Haraj counts pages from 1 and answers page 0 as page 1; the tools count from 0."""
    from haraj_mcp import tools
    sent = []

    def answer(request):
        sent.append(graphql(request))
        return data()

    with fake_haraj(answer):
        for page in (0, 1):
            asyncio.run(tools.fetch_feed("t", page=page, auth_path=logged_in_env()))
            asyncio.run(tools.search("x", page=page, auth_path=logged_in_env()))
            asyncio.run(tools.comments(1, page=page, auth_path=logged_in_env()))
            asyncio.run(tools.sellers_list(["t"], page=page, auth_path=logged_in_env()))
    for op in ("posts", "search", "comments", "sellersList"):
        pages = [variables["page"] for name, variables in sent if name == op]
        assert pages == [1, 2], f"{op} asked Haraj for pages {pages}"
    print("  OK  the first two pages are Haraj's pages 1 and 2")


# --- 17. prices ---

def test_search_price_filter():
    from haraj_mcp import tools
    sent = []

    def answer(request):
        sent.append(graphql(request)[1].get("priceRange"))
        return data()

    with fake_haraj(answer):
        for limits in ({}, {"price_min": 500, "price_max": 1500}, {"price_min": 500}, {"price_max": 300}):
            asyncio.run(tools.search("x", auth_path=logged_in_env(), **limits))
    # max alone must also ask for min 1, or Haraj fills the page with price-0 posts
    assert sent == [None, {"min": 500, "max": 1500}, {"min": 500}, {"min": 1, "max": 300}], sent
    print("  OK  price_min / price_max are sent as priceRange")


def test_price_filter_holds_when_haraj_ignores_it():
    """Haraj applies priceRange to some searches and ignores it in others, such as cars."""
    from haraj_mcp import tools
    prices = ("400", "500", "1500", "77000", "0", None)
    posts = [raw_post(id=i, price=p and {"formattedPrice": p, "inputPrice": p}) for i, p in enumerate(prices)]

    with fake_haraj(lambda request: data(search={"items": posts})):
        both = asyncio.run(tools.search("x", price_min=500, price_max=1500, auth_path=logged_in_env()))
        low = asyncio.run(tools.search("x", price_min=500, auth_path=logged_in_env()))
        none = asyncio.run(tools.search("x", auth_path=logged_in_env()))
    assert [p["price_sar"] for p in both["posts"]] == [500, 1500], both["posts"]
    assert [p["price_sar"] for p in low["posts"]] == [500, 1500, 77000], low["posts"]
    assert none["count"] == len(prices), "without a price filter nothing may be dropped"
    print("  OK  posts outside the price range are dropped")


def test_price_zero_means_no_price():
    from haraj_mcp.tools import _compact
    from haraj.models import Post
    c = _compact(Post.model_validate(raw_post(price={"formattedPrice": "0", "inputPrice": "0"})))
    assert c["has_price"] is False and c["price_sar"] is None, c
    print("  OK  price 0 is reported as no price")


# --- 18. defaults ---

def test_posts_without_photos_are_included_by_default():
    from haraj_mcp import tools
    from haraj_mcp.server import build_server
    sent = []

    def answer(request):
        sent.append(graphql(request)[1].get("onlyWithImage"))
        return data()

    with fake_haraj(answer):
        for extra in ({}, {"only_with_image": True}):
            asyncio.run(tools.search("x", auth_path=logged_in_env(), **extra))
            asyncio.run(tools.fetch_feed("t", auth_path=logged_in_env(), **extra))
    assert sent == [None, None, True, True], f"onlyWithImage sent as {sent}"
    for tool in asyncio.run(build_server().list_tools()):
        if tool.name in ("search", "fetch_feed"):
            assert tool.inputSchema["properties"]["only_with_image"]["default"] is False, tool.name
    print("  OK  posts without photos are included unless asked otherwise")


# --- 19. regions ---

def test_agent_is_told_the_region_names_that_work():
    from haraj_mcp.server import build_server
    tools = {t.name: t.inputSchema["properties"] for t in asyncio.run(build_server().list_tools())}
    for tool in ("search", "fetch_feed"):
        for param in ("city", "cities"):
            text = tools[tool][param]["description"]
            assert "المدينة" in text and "الباحة" in text, f"{tool}.{param} does not list the regions"
            # these spellings return nothing
            assert "المدينه" not in text and "الباحه" not in text
    print("  OK  region names are listed in the schema")


# --- 20. photos ---

def test_post_images_returns_pictures_without_leaking_the_login():
    from haraj_mcp.server import build_server
    photos = [f"https://mimg6cdn.haraj.com.sa/{name}.jpg" for name in ("a", "gone", "c", "d")]
    seen = []

    def answer(request):
        if request.url.host == "graphql.haraj.com.sa":
            return data(posts={"items": [raw_post(id=42, imagesList=photos)]})
        seen.append(request)
        if "gone" in request.url.path:
            return httpx.Response(404)
        return httpx.Response(200, content=b"JPEG", headers={"content-type": "image/jpeg"})

    with patch.dict("os.environ", {"HARAJ_MCP_ENV": logged_in_env()}), fake_haraj(answer):
        out = asyncio.run(build_server().call_tool("post_images", {"post_id": 42, "max_images": 3}))
    assert [(c.type, c.mimeType, base64.b64decode(c.data)) for c in out] == [("image", "image/jpeg", b"JPEG")] * 2, out
    assert len(seen) == 3, "max_images must limit the downloads"
    assert all("authorization" not in r.headers for r in seen), "the login must not be sent to the image host"
    print("  OK  post_images returns the pictures and keeps the login private")


def test_post_images_explains_when_there_is_nothing_to_show():
    from haraj_mcp import tools
    with fake_haraj(lambda request: data(posts={"items": [raw_post(id=1)]})):
        assert "no photos" in asyncio.run(tools.post_images(1, auth_path=logged_in_env()))["error"]
        assert "not found" in asyncio.run(tools.post_images(2, auth_path=logged_in_env()))["error"]
    print("  OK  post_images explains missing posts and photos")


# --- 21. login command and automatic renewal ---

EXPIRED = make_jwt({"id": "1", "exp": time.time() - 60})
FRESH = make_jwt({"id": "1", "exp": time.time() + 3600})


def run_login(env: str, answer) -> int:
    from haraj_mcp.login import login
    with patch.dict("os.environ", {"HARAJ_MCP_ENV": env}), fake_haraj(answer), \
            patch("builtins.input", return_value="0500000000"), \
            patch("getpass.getpass", return_value="s3cret-pass"):
        return login()


def test_login_saves_the_tokens_but_never_the_password():
    from haraj_mcp.auth import load_auth_from_env
    env = write_env(OTHER="keep me", HARAJ_JWT=EXPIRED, LAST_REQUEST_ID="1:2:3")
    sent = []

    def answer(request):
        sent.append(graphql(request))
        return data(login={"status": 200, "accessToken": FRESH, "refreshToken": "r1"})

    assert run_login(env, answer) == 0
    assert sent[0][1]["username"] == "0500000000" and sent[0][1]["password"] == "s3cret-pass"
    saved = Path(env).read_text(encoding="utf-8")
    assert "s3cret-pass" not in saved and "0500000000" not in saved
    assert "OTHER=keep me" in saved and EXPIRED not in saved
    assert Path(env).stat().st_mode & 0o777 == 0o600, "only the user may read the tokens"
    auth = load_auth_from_env(env)
    assert (auth.jwt, auth.refresh_token, auth.last_request_id) == (FRESH, "r1", "")
    print("  OK  login saves the tokens, not the password")


def test_refused_login_changes_nothing_and_is_sent_once():
    env = write_env(HARAJ_JWT=EXPIRED)
    before, calls = Path(env).read_text(encoding="utf-8"), []

    def answer(request):
        calls.append(request)
        return data(login={"status": 403, "accessToken": "", "message": "wrong password"})

    assert run_login(env, answer) == 1
    assert Path(env).read_text(encoding="utf-8") == before
    assert len(calls) == 1, "retrying a wrong password can lock the account"
    print("  OK  a refused login changes nothing")


def test_expired_login_renews_itself_once():
    from haraj_mcp import tools
    env = write_env(HARAJ_JWT=EXPIRED, HARAJ_REFRESH_TOKEN="r1")
    ops = []

    def answer(request):
        op, variables = graphql(request)
        ops.append(op)
        if op == "refreshAccessToken":
            assert variables == {"refreshToken": "r1"}
            return data(refreshAccessToken={"status": 200, "accessToken": FRESH, "refreshToken": "r2"})
        if op == "notes":
            assert request.headers["authorization"] == f"Bearer {FRESH}"
        return data()

    async def together():
        return await asyncio.gather(tools.notes(auth_path=env), tools.notes(auth_path=env))

    with fake_haraj(answer):
        asyncio.run(tools.search("x", auth_path=env))
        assert ops == ["search"], "public tools must not spend the refresh token"
        for out in asyncio.run(together()):
            assert "error" not in out, out
    assert ops.count("refreshAccessToken") == 1, "two calls at once must renew only once"
    saved = Path(env).read_text(encoding="utf-8")
    assert "r2" in saved and FRESH in saved and "r1" not in saved
    print("  OK  an expired login renews itself once")


def test_refused_renewal_says_how_to_log_in():
    from haraj_mcp import tools
    env = write_env(HARAJ_JWT=EXPIRED, HARAJ_REFRESH_TOKEN="dead")
    with fake_haraj(lambda request: data(refreshAccessToken={"status": 403, "message": "no"})):
        out = asyncio.run(tools.notes(auth_path=env))
    assert out["ok"] is False and "haraj-mcp login" in out["error"], out
    print("  OK  a refused renewal says to log in again")


def main() -> int:
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            banner(name)
            test()
    print("\nAll smoke tests passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())