"""Configuration loader for the ASIN video automation pipeline.

Every channel-specific value (channel name, affiliate tag, audit sheet,
schedule slots, playlists, ...) lives here so the same code can run any
channel. Resolution order:

1. ``$ASIN_PIPELINE_CONFIG`` — explicit path to a JSON config file.
2. ``config.json`` beside this file (``automation/config.json``).

User values deep-merge over ``DEFAULTS``: dicts merge key by key,
lists and scalars replace wholesale. Copy ``config.example.json`` to
``config.json`` and fill in your channel's values (``config.json`` is
gitignored). The defaults reproduce the reference channel's behavior,
except ``audit_sheet_id`` which has no safe default and must be set.
"""
import copy
import json
import os


class ConfigError(RuntimeError):
    """Raised when a required config value is missing or unusable."""


DEFAULTS = {
    # Channel identity
    "channel_name": "Smart Picks",
    "amazon_tag": "smartpicks36-20",
    "website_line": "🌐 For more kitchen product guides, visit: https://kitchenexpertpro.com",
    "niche_label": "kitchen",
    "language": "en",
    "category_id": 26,  # YouTube category: Howto & Style

    # Audit Google Sheet (create your own; see docs/SETUP-AUTOMATION.md)
    "audit_sheet_id": "",
    "audit_tab": "Audit Log",

    # Google Drive intake
    "drive_folder_name": "Video Inputs",
    "drive_folder_id_fallback": "",

    # Scheduling (primary = channel owner's timezone; secondary = main
    # audience timezone shown next to it in reports and the audit sheet)
    "primary_timezone": "Asia/Dhaka",
    "primary_tz_label": "BD",
    "secondary_timezone": "America/New_York",
    "secondary_tz_label": "ET",
    "publish_slots": ["17:30", "18:30", "19:30", "20:30", "21:30",
                      "22:30", "00:00", "01:30", "04:30", "06:30"],
    "max_per_day": 10,
    "schedule_start_date": "2026-12-13",

    # Paths / accounts ("" = resolve automatically)
    "uploader_dir": "",
    "builder_dir": "",
    "channel_intro_path": "",
    "youtube_project": "amazon-tube-pro",

    # Description tails
    "keywords_tail": ["kitchen essentials", "amazon kitchen finds"],
    "hashtags_tail": ["#KitchenEssentials", "#KitchenGadgets", "#AmazonFinds"],

    # Related-video picker: subcategory clusters (phrase rules first,
    # then single-token rules), adjacency, and cluster -> playlist map.
    "default_cluster": "kitchen-gadgets",
    "clusters": [
        ["small-appliances", ["air fryer", "slow cooker", "instant pot",
                              "pressure cooker", "rice cooker", "ice cream maker",
                              "yogurt maker", "bread maker", "food processor",
                              "stand mixer", "electric kettle", "egg cooker",
                              "egg bite", "sandwich maker", "waffle maker",
                              "pizzelle", "slushie", "blender", "juicer",
                              "toaster", "microwave", "appliance", "machine"]],
        ["grilling-outdoor", ["turkey fryer", "kamado", "grill", "smoker",
                              "bbq", "barbecue", "charcoal", "griddle",
                              "fire starter"]],
        ["coffee-tea", ["coffee", "espresso", "french press", "tea", "teapot",
                        "frother", "kettle", "pour over", "cold brew", "moka"]],
        ["knives-cutlery", ["knife", "knives", "cleaver", "sharpener",
                            "cutting board", "shears", "scissors", "nakiri",
                            "carving", "cutlery", "honing", "whetstone"]],
        ["drinkware-bar", ["cocktail", "champagne", "wine glass", "flute",
                           "tumbler", "mug", "glass", "glasses", "decanter",
                           "shaker", "bartender", "pitcher", "carafe",
                           "drinkware", "cup", "pint"]],
        ["tableware-dining", ["dinnerware", "cereal bowl", "soup bowl", "bowl",
                              "plate", "platter", "placemat", "napkin",
                              "flatware", "silverware", "serving", "tableware",
                              "dining", "trivet"]],
        ["bakeware", ["bakeware", "cake pan", "loaf pan", "muffin", "bundt",
                      "pie dish", "pie pan", "scone", "jelly roll", "baking pan",
                      "baking dish", "bread cloche", "cloche", "cookie sheet",
                      "sheet pan", "springform", "ramekin", "baking"]],
        ["baking-tools", ["churro", "piping", "cookie press", "cake leveler",
                          "leveler", "turntable", "pie weights", "decorating",
                          "gingerbread", "cake pop", "mold", "mould", "whisk",
                          "rolling pin", "spatula", "pastry", "fondant",
                          "icing", "spritz", "cookie cutter"]],
        ["cookware", ["cookware", "skillet", "saucepan", "dutch oven", "wok",
                      "tagine", "roaster", "frying pan", "cast iron", "pan",
                      "pot", "stockpot", "griddle pan", "sauce pot"]],
        ["storage-organization", ["organizer", "organization", "storage",
                                  "container", "canister", "jar", "rack",
                                  "holder", "dispenser", "drawer", "shelf",
                                  "pantry", "spice jar"]],
        ["kitchen-gadgets", ["gadget", "peeler", "slicer", "opener", "press",
                             "tool", "gadget", "scoop", "grater", "zester",
                             "masher", "strainer", "colander", "tongs",
                             "thermometer", "scale"]],
    ],
    "adjacent_clusters": {
        "cookware": ["bakeware", "knives-cutlery", "grilling-outdoor"],
        "bakeware": ["baking-tools", "cookware"],
        "baking-tools": ["bakeware", "cookware"],
        "knives-cutlery": ["cookware", "kitchen-gadgets"],
        "coffee-tea": ["small-appliances", "drinkware-bar"],
        "tableware-dining": ["drinkware-bar", "storage-organization"],
        "drinkware-bar": ["tableware-dining", "coffee-tea"],
        "storage-organization": ["kitchen-gadgets", "tableware-dining"],
        "small-appliances": ["kitchen-gadgets", "coffee-tea"],
        "grilling-outdoor": ["cookware", "kitchen-gadgets"],
        "kitchen-gadgets": ["small-appliances", "storage-organization",
                            "knives-cutlery"],
    },
    "playlists": {
        "cookware": "Cookware & Bakeware",
        "bakeware": "Baking Essentials",
        "baking-tools": "Baking Essentials",
        "knives-cutlery": "Kitchen Gadgets & Tools",
        "coffee-tea": "Coffee & Tea",
        "tableware-dining": "Tableware & Dining",
        "drinkware-bar": "Tableware & Dining",
        "storage-organization": "Kitchen Storage & Organization",
        "small-appliances": "Small Appliances",
        "grilling-outdoor": "Kitchen Gadgets & Tools",
        "kitchen-gadgets": "Kitchen Gadgets & Tools",
    },
}

_cache = {"path": None, "mtime": None, "cfg": None}


def config_path():
    env = os.environ.get("ASIN_PIPELINE_CONFIG")
    if env:
        return env
    return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "config.json")


def _deep_merge(base, override):
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def load_config():
    """Merged config (defaults + user file). Cached by path + mtime."""
    path = config_path()
    mtime = os.path.getmtime(path) if os.path.exists(path) else None
    if _cache["cfg"] is not None and _cache["path"] == path \
            and _cache["mtime"] == mtime:
        return _cache["cfg"]
    cfg = copy.deepcopy(DEFAULTS)
    if mtime is not None:
        with open(path, encoding="utf-8") as f:
            cfg = _deep_merge(cfg, json.load(f))
    _cache.update({"path": path, "mtime": mtime, "cfg": cfg})
    return cfg


def get(key, default=None):
    return load_config().get(key, default)


def require_audit_sheet_id():
    sheet_id = (get("audit_sheet_id") or "").strip()
    if not sheet_id:
        raise ConfigError(
            "audit_sheet_id is not configured. Create the audit Google "
            "Sheet (see docs/SETUP-AUTOMATION.md), then set "
            "\"audit_sheet_id\" in automation/config.json "
            "(copy automation/config.example.json to start).")
    return sheet_id


def resolve_uploader_dir(queue_dir=None):
    """Locate the youtube-uploader directory.

    Order: config uploader_dir -> sibling ../youtube-uploader of the
    drive-queue dir -> ~/workspace/youtube-uploader.
    """
    configured = (get("uploader_dir") or "").strip()
    if configured:
        return os.path.expanduser(configured)
    if queue_dir:
        sibling = os.path.join(os.path.dirname(os.path.abspath(queue_dir)),
                               "youtube-uploader")
        if os.path.exists(os.path.join(sibling, "youtube_uploader.py")):
            return sibling
    return os.path.expanduser("~/workspace/youtube-uploader")


def resolve_builder_dir():
    """Locate the countdown-builder projects root.

    Order: config builder_dir -> ~/workspace/countdown-builder ->
    <repo>/work/countdown-builder.
    """
    configured = (get("builder_dir") or "").strip()
    if configured:
        return os.path.expanduser(configured)
    live = os.path.expanduser("~/workspace/countdown-builder")
    if os.path.isdir(live):
        return live
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(repo_root, "work", "countdown-builder")
