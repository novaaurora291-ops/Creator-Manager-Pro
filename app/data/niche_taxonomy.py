"""Niche taxonomy: the ONE place that defines main niches, their sub-niches and icons (v1.27.0).

Every consumer (the Video Manager "All Niches" cascade menu, the All Sub-Niches control, the niche filter) reads it
through ``get_taxonomy()`` / the helpers below, never through its own hardcoded list. A later database-backed
taxonomy only has to change ``get_taxonomy()`` (return ``NicheGroup`` rows loaded from the DB); the widgets stay as
they are.

The stored data model is unchanged: a creator / video keeps its own ``niche`` string (one of ``CREATOR_NICHES`` such as
"Protective & Textured", "Comedy", "Tech", or any text a saved creator / Gemini wrote) and its ``sub_niches`` tuple
(hair sub-niches from ``HAIR_NICHES``). The cascade menu only *groups* those stored niches under the owner's display
niches::

    All Niches
    Hair & Beauty   >  All Hair Sub-Niches, Dreadlocks, Silk Press, Box Braids, Twists, Taper/Fade, 360 Waves,
                       Edge Control, ... (then every other HAIR_NICHES sub-niche, data order)
    Comedy & Skits
    Lifestyle
    Tech & Gaming
    Fitness

Mapping decisions (documented in PROJECT_GUIDE.md):

* Hair & Beauty = the five ``HAIR_NICHES`` categories (Protective & Textured, Barber & Modern Cuts, Transformations,
  Styling & Care, Female Kids Styles) + the literal labels "Hair & Beauty" / "Hair" / "Beauty".
  Its sub-niches are all ``HAIR_NICHES`` sub-niches: the mockup's seven first, the rest after them.
* Comedy & Skits = Comedy; Lifestyle = Lifestyle, Fashion, Food, Travel, Motivation; Tech & Gaming = Tech, Gaming;
  Fitness = Fitness, Health. Only Hair & Beauty has sub-niches in the data model, so only it shows a chevron.
* Free-text niches of saved creators are matched by keyword (``"braids & locs"`` -> Hair & Beauty,
  ``"funny skits"`` -> Comedy & Skits). A niche that matches no group (Education, Automotive, Art & Design, custom
  text) is listed as its own extra row after Fitness while videos use it, so no video becomes unreachable.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.data.sample_data import HAIR_NICHES

ALL_NICHES = "All Niches"
ALL_SUB_NICHES = "All Sub-Niches"
HAIR_AND_BEAUTY = "Hair & Beauty"

# The owner's mockup order of the Hair & Beauty flyout; the remaining HAIR_NICHES sub-niches follow in data order.
_HAIR_FIRST = ("Dreadlocks", "Silk Press", "Box Braids", "Twists", "Taper/Fade", "360 Waves", "Edge Control")
HAIR_SUB_NICHES: tuple[str, ...] = tuple(dict.fromkeys(
    [*_HAIR_FIRST, *(name for names in HAIR_NICHES.values() for name in names)]))


@dataclass(frozen=True)
class NicheGroup:
    label: str                       # shown in the menu / on the button and stored in VideosPage.filters["niche"]
    icon: str                        # app.resources.icons name (black outline)
    members: tuple[str, ...]         # stored niche strings that belong to this group (case-insensitive)
    keywords: tuple[str, ...] = ()   # fallback words for free-text niches
    sub_niches: tuple[str, ...] = ()
    all_sub_label: str = ""          # first flyout row ("All Hair Sub-Niches")


NICHE_GROUPS: tuple[NicheGroup, ...] = (
    NicheGroup(HAIR_AND_BEAUTY, "scissors", (*HAIR_NICHES, "Hair & Beauty", "Hair", "Beauty", "Hair Care"),
               ("hair", "beauty", "braid", "locs", "dread", "barber", "fade", "wig", "curl", "salon", "makeup"),
               HAIR_SUB_NICHES, "All Hair Sub-Niches"),
    NicheGroup("Comedy & Skits", "smile", ("Comedy", "Comedy & Skits", "Skits"), ("comedy", "skit", "funny", "humor",
                                                                                    "meme", "prank")),
    NicheGroup("Lifestyle", "coffee", ("Lifestyle", "Fashion", "Food", "Travel", "Motivation"),
               ("lifestyle", "fashion", "food", "travel", "motivat", "vlog", "cook", "style")),
    NicheGroup("Tech & Gaming", "gamepad", ("Tech", "Gaming", "Tech & Gaming", "Technology"),
               ("tech", "gaming", "game", "gadget", "esport")),
    NicheGroup("Fitness", "dumbbell", ("Fitness", "Health", "Gym", "Workout"),
               ("fitness", "gym", "workout", "health", "yoga", "sport")),
)
_DEFAULT_TAXONOMY = NICHE_GROUPS


def get_taxonomy() -> tuple[NicheGroup, ...]:
    """Main niches in menu order (label, icon, stored niches they cover, sub-niches). Single accessor for all UI."""
    return _DEFAULT_TAXONOMY


def group_by_label(label: str) -> NicheGroup | None:
    return next((group for group in get_taxonomy() if group.label == label), None)


def is_group(label: str) -> bool:
    return group_by_label(label) is not None


def icon_for(label: str) -> str:
    """Icon name (``app.resources.icons``) of a main niche; "tag" for niches outside the taxonomy."""
    group = group_by_label(label)
    return group.icon if group else "tag"


def group_for_niche(niche: str) -> str | None:
    """Display group of a stored niche ("Protective & Textured" -> "Hair & Beauty"); None = no group."""
    key = (niche or "").strip().casefold()
    if not key:
        return None
    for group in get_taxonomy():
        if any(key == member.casefold() for member in group.members):
            return group.label
    for group in get_taxonomy():
        if any(word in key for word in group.keywords):
            return group.label
    return None


def group_for_sub_niche(sub_niche: str) -> str | None:
    key = (sub_niche or "").strip().casefold()
    return next((group.label for group in get_taxonomy()
                 if any(key == name.casefold() for name in group.sub_niches)), None)


def sub_niches_for(label: str) -> tuple[str, ...]:
    group = group_by_label(label)
    return group.sub_niches if group else ()


def all_sub_niches() -> list[str]:
    return list(dict.fromkeys(name for group in get_taxonomy() for name in group.sub_niches))


def extra_niches(niches) -> list[str]:
    """Stored niches (in first-seen order) that no group covers -> their own menu rows."""
    out: dict[str, None] = {}
    for niche in niches:
        text = (niche or "").strip()
        if text and group_for_niche(text) is None and not is_group(text):
            out.setdefault(text, None)
    return list(out)


def niche_matches(stored_niche: str, selected: str) -> bool:
    """Does a video with ``stored_niche`` pass the niche filter ``selected`` ("All" / group label / extra niche)?"""
    if not selected or selected == "All" or selected == ALL_NICHES:
        return True
    if is_group(selected):
        return group_for_niche(stored_niche) == selected
    return (stored_niche or "").strip().casefold() == selected.strip().casefold()
