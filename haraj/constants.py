"""Constants for the haraj.com.sa GraphQL endpoint.

Sourced from a real browser capture (2026-08-17) of the live haraj.com.sa
front end, not hallucinated.
"""

# The base URL is the same for every queryName; we override `queryName` per
# call. The live front end currently uses `version=N0.0.1, 2026-08-11 22/`
# (the build id the SPA was last built with).
GRAPHQL_ENDPOINT = (
    "https://graphql.haraj.com.sa/"
    "?queryName={queryName}"
    "&clientId=ukCF3x0g-lr4r-fkTY-1Uqm-YZs991uGF01vv3"
    "&version=N0.0.1%20,%202026-08-11%2022/"
)

GRAPHQL_ORIGIN = "https://haraj.com.sa"
GRAPHQL_REFERER = "https://haraj.com.sa/"

# The livestream endpoint is non-GraphQL (it's a custom REST API).
LIVESTREAM_ENDPOINT = "https://livestream.haraj.com.sa/streams"

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/149.0.0.0 Safari/537.36"
)

SEC_CH_UA = '"Brave";v="149", "Chromium";v="149", "Not)A;Brand";v="24"'
SEC_CH_UA_PLATFORM = '"Linux"'
SEC_CH_UA_PLATFORM_VERSION = '""'   # empty string — sent verbatim on every live call
SEC_CH_UA_FULL_VERSION_LIST = (
    '"Brave";v="149.0.0.0", "Chromium";v="149.0.0.0", "Not)A;Brand";v="24.0.0.0"'
)

# Names the `city` / `cities` filters accept, each tried live on 2026-12-30.
# The spelling matters: "المدينه" and "الباحه" return nothing.
REGIONS = (
    "الرياض", "مكه", "جده", "الطايف", "المدينة", "ينبع", "الشرقيه", "حفر الباطن",
    "القصيم", "أبها", "تبوك", "حائل", "جيزان", "نجران", "الباحة", "الجوف", "عرعر",
    "الكويت", "البحرين", "الإمارات",
)
