"""Other bots as tools for the tinyllm bot's model.

"ask weather in Montreal" has a real answer: the wx bot's. This finds the bots
whose words are in the question (:func:`find_tools`), offers them to the model as
numbered tools (:func:`tools_prompt`), and turns its pick into the command to send
(:func:`tool_reply`). The model decides, so "how does weather work?" finds the wx
bot too, and is answered instead.

The work is split by what a 0.5B model can do, measured on Qwen3 0.6B: it is good
at telling "wants live data" from "wants an explanation", and bad at copying a
command ("Send: Weather in Montreal?"). So it only names a number, and the code
writes the command, place included.

Nothing here knows any bot. What a bot answers to comes from its own commands and,
for other wordings and languages, from ``topics`` in its ``BOT_META``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from app.bots.bots_utils.tinyllm.llm_docs import _STOPWORDS
from app.bots.bots_utils.tinyllm.llm_docs import _fold as _stem

# Each one is more for the model to read and to confuse; the best matches win.
MAX_TOOLS = 3
_DESCRIPTION_CHARS = 90


@dataclass(frozen=True)
class Tool:
    bot: str
    # Exactly what to send, without the command prefix: "wx Montreal".
    command: str
    description: str


def _plain(text: str) -> str:
    """Lowercase without accents, same length, so positions match the original."""
    return "".join(unicodedata.normalize("NFKD", ch)[0].lower()[:1] or " " for ch in text)


def _words(text: str) -> list[str]:
    """Words as they are compared: no accents, plurals and -ing/-ed folded."""
    return [_stem(word) for word in re.findall(r"[a-z0-9]+", _plain(text))]


def _has(phrase: str, question: list[str]) -> bool:
    return f" {' '.join(_words(phrase))} " in f" {' '.join(question)} "


def _best_match(bot: dict[str, Any], question: list[str]) -> tuple[int, str] | None:
    """(size of the matched wording, command to use) for one bot, or None."""
    topics = bot.get("topics")
    if topics is False:
        return None
    keywords = [k for k in bot.get("keywords") or [] if len(k) > 2 and k not in _STOPWORDS]
    found = [(len(k), k) for k in keywords if _has(k, question)]
    if isinstance(topics, dict):
        for command, phrases in topics.items():
            # Only a command the bot still answers to, so a stale entry is harmless.
            if command in (bot.get("keywords") or []):
                found += [(len(p), command) for p in phrases if _has(p, question)]
    return max(found, key=lambda match: match[0], default=None)


def find_tools(
    question: str, bots: list[dict[str, Any]], *, own_name: str = "", is_admin: bool = False
) -> list[Tool]:
    """The bots with a command or topic word in ``question``, best match first.

    ``bots`` is ``ctx.get_enabled_bots()``: enabled and not private."""
    words = _words(question)
    usable = [
        bot for bot in bots if bot["name"] != own_name and (is_admin or not bot.get("admin_only"))
    ]
    commands = {k for bot in usable for k in bot.get("keywords") or []}
    found: list[tuple[int, Tool]] = []
    for bot in usable:
        match = _best_match(bot, words)
        # A bot that does another one's job is only offered in its absence.
        if match is None or bot.get("backup_for") in commands:
            continue
        size, command = match
        place = place_in(question, bot, words) if bot.get("takes_place") is not False else ""
        description = " ".join(str(bot.get("description") or bot["name"]).split())
        found.append(
            (
                size,
                Tool(bot["name"], f"{command} {place}".strip(), description[:_DESCRIPTION_CHARS]),
            )
        )
    found.sort(key=lambda item: -item[0])
    return [tool for _, tool in found[:MAX_TOOLS]]


# -- the place in a question --------------------------------------------------

_PREPOSITIONS = frozenset(["in", "at", "for", "near", "around", "to", "a", "au", "aux", "en"])
_PREPOSITIONS |= {"pour", "vers", "sur"}
# Words around a place that are not part of it.
_NOT_PLACE_WORDS = _STOPWORDS | frozenset(
    [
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
        "last",
        "days",
        "day",
        "hour",
        "hours",
        "minute",
        "minutes",
        "moment",
        "time",
        "area",
        "right",
        "like",
        "be",
        "going",
        "any",
        "have",
        "aujourd",
        "hui",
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
        "jour",
        "heure",
        "heures",
        "moi",
        "moment",
        "region",
        "chez",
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
    ]  # noqa: SIM905
)
_WORD = re.compile(r"[^\W_]+(?:[-'’.][^\W_]+)*")
_CONTRACTION = re.compile(
    r"(?<![\w-])(?:l|d|c|j|n|s|qu)['’]|(?<=\w)['’](?:s|t|re|m)\b", re.IGNORECASE
)
_PLACE_WORDS = 4


def place_in(question: str, bot: dict[str, Any], question_words: list[str]) -> str:
    """The place named in ``question`` as it was typed, or ""."""
    words = _WORD.findall(_CONTRACTION.sub(" ", question))
    plain = [_plain(word) for word in words]
    candidates = []
    for n, word in enumerate(plain):
        if word in _PREPOSITIONS:
            candidates.append(_trimmed(words[n + 1 :]))
    # "weather montreal": the bot's word first, the rest is the place.
    match = _best_match(bot, _words(words[0])) if words else None
    if match and not candidates and len(words) <= _PLACE_WORDS:
        candidates.append(_trimmed(words[1:]))
    candidates = [c for c in candidates if c and len(c) <= _PLACE_WORDS]
    # A capital settles it ("Rivière au Renard"); otherwise the shortest reading,
    # which has no other preposition in it ("my trip to paris").
    named = [c for c in candidates if c[0][0].isupper()]
    best = named[0] if named else min(candidates, key=len, default=[])
    # "the forecast for rain" names the topic again, not a place.
    if best and _best_match(bot, _words(" ".join(best))):
        return ""
    return " ".join(best)


def _trimmed(words: list[str]) -> list[str]:
    def drop(word: str) -> bool:
        return word[0].isdigit() or _plain(word) in _NOT_PLACE_WORDS

    while words and drop(words[-1]):
        words = words[:-1]
    # "La Tuque" keeps its article: only lowercase ones go.
    while words and drop(words[0]) and not words[0][0].isupper():
        words = words[1:]
    return words


# -- talking to the model -----------------------------------------------------


def tools_prompt(tools: list[Tool], *, thinking: bool = False) -> str:
    """What the system prompt says about ``tools``; "" for none.

    Two wordings, because measured on real models each is clearly better on its
    side: the terse rules when the model reasons first, the plain "Send 1" when
    it answers straight away.
    """
    if not tools:
        return ""
    if not thinking:
        lines = [f"{n}. {tool.description}" for n, tool in enumerate(tools, 1)]
        return (
            "\n\nOther bots here can look up live data that you do not have:\n"
            + "\n".join(lines)
            + '\nIf the question asks for that live data, reply only with "Send" and the '
            "number, for example: Send 1. If it asks how or why something works, or for "
            "advice, answer it yourself."
        )
    lines = [
        f"Tool {n}: {tool.command.split()[0]} - {tool.description}"
        for n, tool in enumerate(tools, 1)
    ]
    names = " or ".join(f"Tool {n}" for n in range(1, len(tools) + 1))
    return (
        "\n\nTools with live data that you do not have:\n" + "\n".join(lines) + "\n"
        f"If the question needs live data (now, today, next, a place), reply only: {names}. "
        "For a general question (how, why, what is, advice), ignore the tools and answer it."
    )


_PICK = re.compile(r"\b(?:tools?|send)\W{0,3}(\d+)\b", re.IGNORECASE)
# A model that says it cannot know the weather has decided it is live data; it
# only failed to say which tool.
_NO_DATA = re.compile(
    r"\b(?:don.?t|do not|cannot|can.?t|unable)\b.{0,40}\b(?:access|real.?time|live|current)\b"
    r"|\bnot available\b.{0,80}\b(?:tools?|live data)\b"
    r"|\bpas\b.{0,30}\b(?:acces|temps reel|en direct)\b"
)


def picked_tools(answer: str, tools: list[Tool]) -> list[Tool]:
    """The tools the model's ``answer`` asks for; empty when it answered itself."""
    if not tools:
        return []
    picks = [int(n) for n in dict.fromkeys(_PICK.findall(answer))]
    if picks:
        return [tools[n - 1] for n in picks if 1 <= n <= len(tools)] or tools[:1]
    said = _plain(answer).strip(" .!?`'\"")
    # Small models sometimes copy the command itself ("wx Montreal.").
    named = [
        tool for tool in tools if said in (_plain(tool.command), _plain(tool.command).split()[0])
    ]
    if named:
        return named
    return list(tools) if _NO_DATA.search(_plain(answer)) else []


_FRENCH = frozenset(
    [
        "le",
        "la",
        "les",
        "un",
        "une",
        "des",
        "du",
        "de",
        "est",
        "sont",
        "quel",
        "quelle",
        "quels",
        "quelles",
        "il",
        "elle",
        "va",
        "fait",
        "fera",
        "y",
        "pour",
        "dans",
        "demain",
        "aujourd",
        "meteo",
        "au",
        "aux",
        "donne",
        "combien",
        "prochaine",
        "prochain",
    ]  # noqa: SIM905
)


def _is_french(question: str) -> bool:
    words = re.findall(r"[a-z]+", _plain(question))
    return any(w in _FRENCH for w in words) and not {"the", "is", "what", "in"} & set(words)


def tool_reply(question: str, picked: list[Tool], prefix: str = "") -> str:
    """The reply that sends the asker to the picked bots."""
    commands = [f"{prefix}{tool.command}" for tool in picked]
    one = len(picked) == 1
    if _is_french(question):
        who = f"Le bot {picked[0].bot} a la réponse" if one else "D'autres bots ont la réponse"
        return f"{who}, envoie : {' ou '.join(commands)}"
    who = f"The {picked[0].bot} bot has that" if one else "Other bots have that"
    return f"{who}, send: {' or '.join(commands)}"
