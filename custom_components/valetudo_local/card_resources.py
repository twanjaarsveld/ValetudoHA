"""Install the bundled card as a first-class Lovelace resource."""

from urllib.parse import urlsplit

CARD_PATH = "/valetudoha/valetudoha-card.js"
ROBOT_ICON_PATH = "/valetudoha/robot.png"
CARD_VERSION = "0.1.10"
CARD_URL = f"{CARD_PATH}?v={CARD_VERSION}"


def _is_our_resource(url):
    """Match only the integration's own local resource, regardless of version."""
    if not isinstance(url, str):
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return not parts.scheme and not parts.netloc and parts.path == CARD_PATH


async def async_ensure_card_resource(resources):
    """Load storage first, then register or upgrade our resource idempotently.

    Only called for HA's ResourceStorageCollection; YAML resources remain
    user-managed. Do not edit the dashboard configuration or unrelated entries.
    """
    await resources.async_get_info()
    for item in resources.async_items():
        if not _is_our_resource(item.get("url")):
            continue
        if item.get("url") != CARD_URL or item.get("type") != "module":
            await resources.async_update_item(
                item["id"], {"url": CARD_URL, "res_type": "module"}
            )
        return
    await resources.async_create_item({"url": CARD_URL, "res_type": "module"})
