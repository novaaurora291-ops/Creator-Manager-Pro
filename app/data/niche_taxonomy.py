"""Niche taxonomy: the ONE place every consumer reads main niches, sub-niches and icons from (v1.27.0, DB in v1.28+).

Since the DB-backed taxonomy milestone ``get_taxonomy()`` reads the ``niches`` / ``sub_niches`` tables of the app
database (``<data dir>/creators.db``, seeded from the bundled ``app/data/niches_taxonomy.json`` by
``app/storage/taxonomy_store.py`` whenever a store opens the database). The 10 main niches (in seed order) are::

    Barber Cuts, Braids & Locs, Hair Styling, Kids Hairstyles, Transformations,
    Comedy & Skits, Fashion & Beauty, Lifestyle & Food, Fitness, Tech & Gaming

each with its own sub-niches (83 in total) and Lucide icon names (``app/resources/lucide/<name>.svg``).

Stored data is never rewritten: a creator / video keeps its original ``niche`` text (legacy values such as
"Protective & Textured", "Comedy", "Tech" or any free text) and its ``sub_niches`` texts. They are *mapped* to the
taxonomy with the rules below; ``taxonomy_store`` persists the result in link tables (``creator_niche_links``,
``creator_sub_niche_links``, ``video_niche_links``) and every UI filter uses the same rules through this module.

Main niche of a record (``resolve_niche_slug``):

1. legacy Hair & Beauty niche ("Protective & Textured", "Barber & Modern Cuts", "Transformations", "Styling & Care",
   "Female Kids Styles", "Hair & Beauty", "Hair", "Beauty", "Hair Care") with mapped sub-niches -> the sub-niche
   map decides (the parent of a mapped sub-niche; the niche-map result wins when one of the sub-niches belongs to it);
2. exact niche name / slug;
3. ``legacy_map`` of the seed JSON (old niche name -> new slug);
4. keyword match (``NICHE_KEYWORDS``, e.g. "funny skits" -> Comedy & Skits);
5. parent of the first mapped sub-niche;
6. otherwise unmatched: the record keeps its text, shows under All Niches and gets its own extra filter row.

Sub-niche text -> slug (``resolve_sub_slug``): exact name / slug, ``legacy_sub_map`` of the JSON, then
``SUB_ALIASES`` (inferred aliases for the remaining old hair sub-niches); otherwise unmatched (kept, still visible).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.data.sample_data import HAIR_NICHES

ALL_NICHES = "All Niches"
ALL_SUB_NICHES = "All Sub-Niches"
SEED_PATH = Path(__file__).with_name("niches_taxonomy.json")

# Old niche texts that belonged to the v1.27.0 "Hair & Beauty" group: their sub-niches decide the new main niche.
LEGACY_HAIR_NICHES = frozenset(name.casefold() for name in (*HAIR_NICHES, "Hair & Beauty", "Hair", "Beauty",
                                                             "Hair Care"))

# Inferred aliases for old hair sub-niches the seed JSON's legacy_sub_map does not cover (old text -> new sub slug).
# "Durags/Bonnets" has no counterpart and stays unmatched (still visible on the creator, never dropped).
SUB_ALIASES = {
    "Wigs/Weaves": "wigs-and-installs",
    "Buzz Cut": "buzz-and-crop",
    "Hair Fibers": "hair-growth",
    "Co-Washing": "wash-day",
    "Bubble Braids": "puffs-and-ponytails",
    "Space Buns": "puffs-and-ponytails",
    "Ponytails & Puffs": "puffs-and-ponytails",
    "Silk Press Kids": "silk-press",
    "Box Braids Kids": "kids-braids",
}

# Keyword fallback for free-text niches (checked in this order; substring match on the lower-cased text).
NICHE_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("kids-hair", ("kids hair", "kid hair", "kids style", "toddler", "children's hair")),
    ("transformations", ("transform", "makeover", "before/after", "before & after", "glow up", "glow-up")),
    ("barber-cuts", ("barber", "fade", "taper", "haircut", "buzz", "360 wave", "line-up", "lineup", "beard")),
    ("braids-locs", ("braid", "locs", "dread", "twist", "cornrow", "knotless")),
    ("hair-styling", ("hair", "wig", "weave", "silk press", "curl", "salon", "edges")),
    ("comedy-skits", ("comedy", "skit", "funny", "humor", "humour", "meme", "prank", "parody", "stand-up")),
    ("fashion-beauty", ("fashion", "beauty", "makeup", "outfit", "streetwear", "sneaker", "nail", "skincare",
                        "jewel")),
    ("fitness", ("fitness", "gym", "workout", "health", "yoga", "sport", "calisthenic", "bodybuild", "running")),
    ("tech-gaming", ("tech", "gaming", "game", "gadget", "esport", "unbox")),
    ("lifestyle-food", ("lifestyle", "food", "travel", "motivat", "vlog", "cook", "recipe", "mukbang", "chef",
                        "parenting", "home decor")),
)


@dataclass(frozen=True)
class SubNiche:
    slug: str
    name: str
    icon: str
    niche_slug: str


@dataclass(frozen=True)
class NicheGroup:
    label: str                       # niche name: shown in menus / on buttons; VideosPage.filters["niche"] value
    icon: str                        # icon name (Lucide file in app/resources/lucide or an app.resources.icons name)
    members: tuple[str, ...]         # stored niche texts that map to this niche (its name + legacy_map names)
    keywords: tuple[str, ...] = ()   # fallback words for free-text niches
    sub_niches: tuple[str, ...] = ()  # sub-niche names in sort order
    all_sub_label: str = ""          # first flyout row ("All Braids & Locs Sub-Niches")
    slug: str = ""
    subs: tuple[SubNiche, ...] = ()  # sub-niches with slug + icon (same order as sub_niches)
    sub_aliases: tuple[tuple[str, str], ...] = ()   # (old sub-niche text, new sub slug)

    @property
    def key(self) -> str:
        return self.slug or self.label


# ---------------------------------------------------------------------------------------------- loading
def load_seed(path: Path | None = None) -> dict:
    return json.loads(Path(path or SEED_PATH).read_text(encoding="utf-8"))


def groups_from_rows(niches, subs, aliases) -> tuple[NicheGroup, ...]:
    """Build NicheGroups from DB rows / seed dicts: niches (slug, name, icon), subs (slug, name, icon, niche_slug),
    aliases (kind, alias, slug) - kind "niche" or "sub_niche"."""
    by_niche: dict[str, list[SubNiche]] = {}
    for sub in subs:
        by_niche.setdefault(sub["niche_slug"], []).append(
            SubNiche(sub["slug"], sub["name"], sub["icon"] or "tag", sub["niche_slug"]))
    niche_aliases: dict[str, list[str]] = {}
    sub_aliases: dict[str, list[tuple[str, str]]] = {}
    sub_parent = {sub.slug: sub.niche_slug for items in by_niche.values() for sub in items}
    for alias in aliases:
        if alias["kind"] == "niche":
            niche_aliases.setdefault(alias["slug"], []).append(alias["alias"])
        elif alias["slug"] in sub_parent:
            sub_aliases.setdefault(sub_parent[alias["slug"]], []).append((alias["alias"], alias["slug"]))
    keywords = dict(NICHE_KEYWORDS)
    groups = []
    for niche in niches:
        items = tuple(by_niche.get(niche["slug"], ()))
        groups.append(NicheGroup(
            label=niche["name"],
            icon=niche["icon"] or "tag",
            members=tuple(dict.fromkeys((niche["name"], *niche_aliases.get(niche["slug"], ())))),
            keywords=keywords.get(niche["slug"], ()),
            sub_niches=tuple(sub.name for sub in items),
            all_sub_label=f"All {niche['name']} Sub-Niches",
            slug=niche["slug"],
            subs=items,
            sub_aliases=tuple(sub_aliases.get(niche["slug"], ())),
        ))
    return tuple(groups)


def seed_rows(seed: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """(niches, subs, aliases) rows of the seed JSON + SUB_ALIASES, in sort order."""
    niches, subs = [], []
    for index, niche in enumerate(seed.get("niches", [])):
        niches.append({"slug": niche["slug"], "name": niche["name"], "icon": niche.get("icon") or "tag",
                       "sort_order": index})
        for sub_index, sub in enumerate(niche.get("sub_niches", [])):
            subs.append({"slug": sub["slug"], "name": sub["name"], "icon": sub.get("icon") or "tag",
                         "niche_slug": niche["slug"], "sort_order": sub_index})
    aliases = [{"kind": "niche", "alias": old, "slug": slug, "source": "legacy_map"}
               for old, slug in seed.get("legacy_map", {}).items()]
    aliases += [{"kind": "sub_niche", "alias": old, "slug": slug, "source": "legacy_sub_map"}
                for old, slug in seed.get("legacy_sub_map", {}).items()]
    known = {alias["alias"] for alias in aliases if alias["kind"] == "sub_niche"}
    aliases += [{"kind": "sub_niche", "alias": old, "slug": slug, "source": "alias"}
                for old, slug in SUB_ALIASES.items() if old not in known]
    return niches, subs, aliases


@lru_cache(maxsize=1)
def _seed_groups() -> tuple[NicheGroup, ...]:
    """Fallback when the database cannot be opened: the bundled seed, same shape as the DB taxonomy."""
    return groups_from_rows(*seed_rows(load_seed()))


_DB_CACHE: dict[str, tuple[NicheGroup, ...]] = {}


def invalidate_cache() -> None:
    _DB_CACHE.clear()
    _LAST_INDEX.clear()


def get_taxonomy() -> tuple[NicheGroup, ...]:
    """Main niches in sort order (label, icon, sub-niches...) read from the app database. Single accessor for all UI."""
    try:
        from app.storage.creator_store import data_dir
        from app.storage import taxonomy_store

        path = data_dir() / "creators.db"
        key = str(path)
        if key not in _DB_CACHE:
            _DB_CACHE[key] = taxonomy_store.load_groups(path)
        return _DB_CACHE[key] or _seed_groups()
    except Exception:  # noqa: BLE001 - a broken / locked database must not break the filters
        return _seed_groups()


# ---------------------------------------------------------------------------------------------- lookups
@dataclass(frozen=True)
class _Index:
    groups: tuple[NicheGroup, ...]
    by_label: dict
    by_slug: dict
    niche_lookup: dict      # casefold text -> niche slug (name, slug, legacy names)
    names_lookup: dict      # casefold niche name / slug -> niche slug
    sub_lookup: dict        # casefold text -> sub slug (name, slug, aliases)
    subs: dict              # sub slug -> SubNiche
    sub_by_name: dict       # sub name -> SubNiche
    memo: dict              # (niche text, sub texts) -> resolve_niche result


def _index(groups: tuple[NicheGroup, ...]) -> _Index:
    by_label = {group.label: group for group in groups}
    by_slug = {group.key: group for group in groups}
    names = {}
    lookup = {}
    sub_lookup = {}
    subs = {}
    sub_by_name = {}
    for group in groups:
        names[group.label.casefold()] = group.key
        names[group.key.casefold()] = group.key
        for member in group.members:
            lookup.setdefault(member.strip().casefold(), group.key)
        items = group.subs or tuple(SubNiche(name, name, "tag", group.key) for name in group.sub_niches)
        for sub in items:
            subs[sub.slug] = sub
            sub_by_name.setdefault(sub.name, sub)
            sub_lookup.setdefault(sub.name.casefold(), sub.slug)
            sub_lookup.setdefault(sub.slug.casefold(), sub.slug)
    for group in groups:
        for alias, slug in group.sub_aliases:
            if slug in subs:
                sub_lookup.setdefault(alias.strip().casefold(), slug)
    lookup.update(names)
    return _Index(groups, by_label, by_slug, lookup, names, sub_lookup, subs, sub_by_name, {})


_LAST_INDEX: list[_Index] = []


def index(groups: tuple[NicheGroup, ...] | None = None) -> _Index:
    """Lookup index of ``groups`` (default: ``get_taxonomy()``); cached by identity."""
    groups = get_taxonomy() if groups is None else groups
    for idx in _LAST_INDEX:
        if idx.groups is groups:
            return idx
    idx = _index(groups)
    _LAST_INDEX[:] = [idx, *_LAST_INDEX[:3]]
    return idx


def group_by_label(label: str) -> NicheGroup | None:
    return index().by_label.get(label)


def group_by_slug(slug: str) -> NicheGroup | None:
    return index().by_slug.get(slug)


def is_group(label: str) -> bool:
    return group_by_label(label) is not None


def icon_for(label: str) -> str:
    """Icon name of a main niche; "tag" for niches outside the taxonomy."""
    group = group_by_label(label) or group_by_slug(label)
    return group.icon if group else "tag"


def sub_niche_by_slug(slug: str) -> SubNiche | None:
    return index().subs.get(slug)


def sub_niche_by_name(name: str) -> SubNiche | None:
    return index().sub_by_name.get(name)


def resolve_sub_slug(text: str, groups: tuple[NicheGroup, ...] | None = None) -> str | None:
    """Stored sub-niche text -> sub-niche slug (exact name / slug, legacy_sub_map, SUB_ALIASES); None = unmatched."""
    key = (text or "").strip().casefold()
    return index(groups).sub_lookup.get(key) if key else None


def resolve_sub_slugs(texts, groups: tuple[NicheGroup, ...] | None = None) -> tuple[str, ...]:
    return tuple(dict.fromkeys(slug for slug in (resolve_sub_slug(text, groups) for text in texts or ()) if slug))


def _keyword_slug(key: str, idx: _Index) -> str | None:
    for group in idx.groups:
        if any(word in key for word in group.keywords):
            return group.key
    return None


def resolve_niche(niche: str, sub_niches=(), groups: tuple[NicheGroup, ...] | None = None) -> tuple[str | None, str]:
    """(main niche slug or None, method) for a stored niche text + its sub-niche texts. See the module docstring."""
    idx = index(groups)
    memo_key = (niche or "", tuple(sub_niches or ()))
    if memo_key not in idx.memo:
        idx.memo[memo_key] = _resolve_niche(idx, niche, sub_niches)
    return idx.memo[memo_key]


def _resolve_niche(idx: _Index, niche: str, sub_niches) -> tuple[str | None, str]:
    key = (niche or "").strip().casefold()
    parents = [idx.subs[slug].niche_slug for slug in resolve_sub_slugs(sub_niches, idx.groups) if slug in idx.subs]
    mapped = idx.niche_lookup.get(key) if key else None
    if key in LEGACY_HAIR_NICHES and parents:
        return (mapped if mapped in parents else parents[0]), "sub_niche"
    if key and key in idx.names_lookup:
        return idx.names_lookup[key], "name"
    if mapped:
        return mapped, "legacy_map"
    if key:
        found = _keyword_slug(key, idx)
        if found:
            return found, "keyword"
    if parents:
        return parents[0], "sub_niche"
    return None, "unmatched"


def resolve_niche_slug(niche: str, sub_niches=()) -> str | None:
    return resolve_niche(niche, sub_niches)[0]


def record_niche_slug(record) -> str | None:
    """Main niche slug of a Creator / Video: the DB link when loaded (``niche_slug``; "" = unmatched), else mapped."""
    loaded = getattr(record, "niche_slug", None)
    if loaded is not None:
        return loaded or None
    return resolve_niche_slug(getattr(record, "niche", ""), getattr(record, "sub_niches", ()))


def record_sub_slugs(record) -> tuple[str, ...]:
    loaded = getattr(record, "sub_niche_slugs", None)
    if loaded is not None:
        return tuple(loaded)
    return resolve_sub_slugs(getattr(record, "sub_niches", ()))


def matches_main_niche(record, selected: str) -> bool:
    """Does a creator / video pass a main-niche filter? ``selected``: "All" / niche slug / niche name / raw extra text.
    A record matches a niche when its main niche is it or one of its sub-niches belongs to it."""
    if not selected or selected in ("All", ALL_NICHES):
        return True
    group = group_by_slug(selected) or group_by_label(selected)
    if group is None:
        return (getattr(record, "niche", "") or "").strip().casefold() == selected.strip().casefold()
    if record_niche_slug(record) == group.key:
        return True
    subs = index().subs
    return any(subs[slug].niche_slug == group.key for slug in record_sub_slugs(record) if slug in subs)


# ---------------------------------------------------------------------- v1.27.0 helpers (label based, kept)
def group_for_niche(niche: str) -> str | None:
    """Display niche (name) of a stored niche text ("Protective & Textured" -> "Braids & Locs"); None = no niche."""
    slug = resolve_niche_slug(niche)
    group = group_by_slug(slug) if slug else None
    return group.label if group else None


def group_for_sub_niche(sub_niche: str) -> str | None:
    slug = resolve_sub_slug(sub_niche)
    sub = sub_niche_by_slug(slug) if slug else None
    group = group_by_slug(sub.niche_slug) if sub else None
    return group.label if group else None


def sub_niches_for(label: str) -> tuple[str, ...]:
    group = group_by_label(label) or group_by_slug(label)
    return group.sub_niches if group else ()


def all_sub_niches() -> list[str]:
    return list(dict.fromkeys(name for group in get_taxonomy() for name in group.sub_niches))


def extra_niches(niches) -> list[str]:
    """Stored niches (in first-seen order) that map to no taxonomy niche -> their own menu rows."""
    out: dict[str, None] = {}
    for niche in niches:
        text = (niche or "").strip()
        if text and resolve_niche_slug(text) is None and not is_group(text):
            out.setdefault(text, None)
    return list(out)


def extra_records_niches(records) -> list[str]:
    """Like ``extra_niches`` but per record (its sub-niches can still map it): niches of unmatched records."""
    out: dict[str, None] = {}
    for record in records:
        text = (getattr(record, "niche", "") or "").strip()
        if text and record_niche_slug(record) is None and not is_group(text):
            out.setdefault(text, None)
    return list(out)


def niche_matches(stored_niche: str, selected: str, sub_niches=()) -> bool:
    """Does a record with ``stored_niche`` (+ sub-niche texts) pass the niche filter ``selected``?"""
    class _Record:
        niche = stored_niche
    record = _Record()
    record.sub_niches = tuple(sub_niches or ())
    return matches_main_niche(record, selected)


def sub_niche_matches(record, selected: str) -> bool:
    """Sub-niche filter by name / slug ("All" passes); compares mapped slugs, falls back to the raw text."""
    if not selected or selected == "All" or selected == ALL_SUB_NICHES:
        return True
    slug = resolve_sub_slug(selected)
    if slug:
        return slug in record_sub_slugs(record)
    return any((value or "").strip().casefold() == selected.strip().casefold()
               for value in getattr(record, "sub_niches", ()))
