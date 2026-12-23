"""Which other bot answers a question better than the language model.

"ask weather in Montreal" has a real answer: the wx bot's. The model cannot run
a bot, and the notes search cannot be relied on to name it (it wants two words in
common, and "weather in Montreal" shares one with the wx bot's page), so plain
rules pick the command here and the tinyllm bot replies "send: wx Montreal".

Precision over reach: beyond the topic, a question may only hold small words, a
time and a place. Anything else ("how does weather affect radio?", "what to do in
an earthquake") is a question about the topic and goes to the model.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from app.bots.bots_utils.tinyllm.llm_docs import _STOPWORDS


@dataclass(frozen=True)
class _Topic:
    # Patterns over the folded question (lowercase, no accents).
    english: str
    french: str
    name_en: str
    name_fr: str
    # Commands that answer it, best first; the first one this node has is used.
    commands: tuple[str, ...]
    takes_place: bool = False


_LATER = r"\b(?:tomorrow|tonight|week|weekend|demain|semaine|ce soir)\b"
_HELP = _Topic(
    r"\b(?:(?:what|which|list|show)\b.*\b(?:bots?|commands?)|what can (?:you|this bot) do)\b",
    r"\b(?:(?:quels?|quelles?|liste|montre)\b.*\b(?:bots?|commandes?)|que (?:peux.tu|sais.tu) faire)\b",
    "the list of commands",
    "la liste des commandes",
    ("help", "bots"),
)
_WEATHER = _Topic(
    r"\b(?:weather(?: forecast| report)?|forecast|temperature|snow(?:ing)?|rain(?:ing)?)\b",
    r"\b(?:meteo|previsions?(?: meteo)?|temperature|quel temps|neiger?|pleuvoir|pleut|pluie)\b",
    "the weather",
    "la météo",
    ("wx", "gwx"),
    takes_place=True,
)
_RAIN = _Topic(
    r"\brain(?:ing)?\b",
    r"\b(?:pleuvoir|pleut|pluie)\b",
    "rain in the next 2 hours",
    "la pluie des 2 prochaines heures",
    ("rain", "wx", "gwx"),
    takes_place=True,
)
_TOPICS = (
    _Topic(
        r"\b(?:air quality|aqi|smog)\b",
        r"\b(?:qualite de l air|smog)\b",
        "air quality",
        "la qualité de l'air",
        ("aqi",),
        takes_place=True,
    ),
    _Topic(
        r"\b(?:sun ?rise|sun ?set)\b",
        r"\b(?:lever|coucher) (?:du|de) soleil\b",
        "sunrise and sunset",
        "le lever et le coucher du soleil",
        ("sun",),
        takes_place=True,
    ),
    _Topic(
        r"\b(?:moon phase|phase of the moon|(?:full|new) moon)\b",
        r"\b(?:phase de la lune|(?:pleine|nouvelle) lune)\b",
        "the moon",
        "la lune",
        ("moon",),
    ),
    _Topic(
        r"\b(?:latest|last|recent|any) (?:earth)?quakes?\b",
        r"\b(?:derniers? (?:seismes?|tremblements? de terre)|seismes? recents?)\b",
        "recent earthquakes",
        "les derniers séismes",
        ("quake",),
    ),
    _Topic(
        r"\b(?:hf|band) conditions\b",
        r"\bconditions (?:hf|des bandes)\b",
        "HF band conditions",
        "les conditions HF",
        ("bands",),
    ),
    _Topic(
        r"\b(?:auroras?|northern lights)\b",
        r"\baurores?(?: boreales?)?\b",
        "the aurora outlook",
        "les aurores",
        ("aurora",),
    ),
    _Topic(
        r"\b(?:planes?|airplanes?|aircraft) (?:overhead|nearby|above)\b",
        r"\bavions? (?:au.dessus|proches?|dans le ciel)\b",
        "aircraft overhead",
        "les avions proches",
        ("airplanes",),
    ),
    _RAIN,
    _WEATHER,
)

# A question about the topic, not for its current value.
_ABOUT = re.compile(
    r"\b(?:why|should|do|does|did|if|during|explain|pourquoi|faire|si|explique|temperature (?:for|pour)"
    r"|how (?!is\b|s\b|hot\b|cold\b|warm\b)|comment (?!est\b|sera\b))"
)
# "What is rain?", "what's an aurora": a definition ("what is THE weather" is not).
_DEFINITION = re.compile(r"\W*(?:what(?: is| are| s)?(?: an?)?|define|qu est.ce qu.*)\W*")
_PREPOSITIONS = frozenset(
    ["in", "at", "for", "near", "around", "a", "au", "aux", "en", "pour", "vers"]
)
# Words that change nothing about which bot answers.
_FILLER = _STOPWORDS | frozenset(
    [
        "s",
        "t",
        "m",
        "re",
        "have",
        "today",
        "tomorrow",
        "tonight",
        "now",
        "currently",
        "current",
        "soon",
        "later",
        "outside",
        "here",
        "week",
        "weekend",
        "next",
        "days",
        "day",
        "hour",
        "hours",
        "minute",
        "minutes",
        "over",
        "like",
        "going",
        "gonna",
        "know",
        "give",
        "show",
        "there",
        "any",
        "lot",
        "bit",
        "aujourd",
        "hui",
        "aujourdhui",
        "demain",
        "maintenant",
        "soir",
        "matin",
        "semaine",
        "fin",
        "ici",
        "dehors",
        "bientot",
        "prochains",
        "prochaines",
        "jours",
        "heure",
        "heures",
        "va",
        "t",
        "il",
        "fera",
        "fait",
        "y",
        "donne",
        "moi",
        "dis",
        "sera",
        "beaucoup",
        "actuelle",
        "actuel",
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
        "lundi",
        "mardi",
        "mercredi",
        "jeudi",
        "vendredi",
        "samedi",
        "dimanche",
    ]
)
# "weather radio" is not the weather in Radio.
_NOT_A_PLACE = frozenset(
    ["radio", "station", "balloon", "map", "app", "channel", "bot", "satellite", "sensor"]
)
_CONTRACTION = re.compile(
    r"(?<![\w-])(l|d|c|j|n|s|qu|what|it|how|where|when|there|aujourd)['’]", re.IGNORECASE
)
_INVERSION = re.compile(r"-(?=(?:t-)?(?:il|elle|t|tu|on)\b)", re.IGNORECASE)
_WORD = re.compile(r"[^\W_]+(?:[-'’.][^\W_]+)*")


def _fold(text: str) -> str:
    """Lowercase without accents, same length, so positions match the original."""
    return "".join(unicodedata.normalize("NFKD", ch)[0].lower()[:1] or " " for ch in text)


def _is_filler(word: str) -> bool:
    return word.isdigit() or _fold(word) in _FILLER


def _place(text: str) -> str | None:
    """The place named in what is left of a question, "" for none, None when
    something else is left, so this is not a plain request."""
    words = _WORD.findall(text)
    for n, word in enumerate(words):
        if _fold(word) not in _PREPOSITIONS:
            continue
        place = words[n + 1 :]
        if place and _fold(place[0]) in _PREPOSITIONS:
            continue  # "a [forecast] for Paris"
        while place and _is_filler(place[-1]):
            place.pop()
        while place and _is_filler(place[0]) and place[0].islower():
            place.pop(0)
        if place and all(_is_filler(w) for w in words[:n]):
            known = not any(w[0].isdigit() or _fold(w) in _NOT_A_PLACE for w in place)
            return " ".join(place) if known and len(place) <= 4 else None
    return "" if all(_is_filler(w) for w in words) else None


def suggest_command(
    question: str, bots: list[dict], *, prefix: str = "", is_admin: bool = False
) -> str | None:
    """The reply pointing at the bot that answers ``question``, or None.

    ``bots`` is ``ctx.get_enabled_bots()``: only a command this node has, that
    the asker may use, is suggested."""
    available = {
        keyword
        for bot in bots
        if is_admin or not bot.get("admin_only")
        for keyword in bot.get("keywords") or []
    }
    text = _INVERSION.sub(" ", _CONTRACTION.sub(r"\1 ", question))
    folded = _fold(text)
    for topic in (_HELP, *_TOPICS):
        # The rain bot only sees two hours ahead.
        if topic is _RAIN and re.search(_LATER, folded):
            continue
        english = re.search(topic.english, folded)
        french = re.search(topic.french, folded)
        match = french or english
        command = next((c for c in topic.commands if c in available), None)
        if match is None or command is None:
            continue
        rest = text[: match.start()] + " " + text[match.end() :]
        if topic is _HELP:
            place = (
                ""
                if _place(rest.replace("available", "").replace("disponibles", "")) == ""
                else None
            )
        elif _ABOUT.search(folded) or _DEFINITION.fullmatch(_fold(rest)):
            place = None
        else:
            place = _place(rest)
            after = _WORD.findall(rest)
            if (
                place is None
                # Only here: "snow boots" and "rain barrel" are not places.
                and re.match(r"weather|forecast|meteo", match.group())
                and not text[: match.start()].strip()
                and len(after) == 1
                and _fold(after[0]) not in _NOT_A_PLACE
            ):
                place = after[0]  # "weather montreal"
        if place is None:
            return None
        send = f"{prefix}{command}"
        in_french = french is not None and (english is None or _looks_french(folded))
        if topic.takes_place:
            if place:
                send += f" {place}"
            else:
                send += f" (ou {send} <ville>)" if in_french else f" (or {send} <place>)"
        # Say what the command that is really there gives.
        named = _WEATHER if topic is _RAIN and command != "rain" else topic
        if in_french:
            return f"Pour {named.name_fr}, envoie : {send}"
        return f"For {named.name_en}, send: {send}"
    return None


def _looks_french(folded: str) -> bool:
    return bool(re.search(r"\b(?:quel(?:le)?s?|la|le|les|est|fait|fera|a|au|pour)\b", folded))
