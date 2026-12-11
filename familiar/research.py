"""The composer's research (w6): web search and the speaker dossiers, used only while a line to say aloud is written,
or (w8) the answer to a line Atin typed.

Both models read one conversation, so both are handed the tools once, by value, the way Hearth hands a sitting its
tools: one mid-conversation system message after the first user turn, holding a line that says what the tools are for
and a `tool_addition` per tool (beta `inline-tools-2026-09-15`). There is never a `tools` key, and the canon stays the
system prompt, verbatim. The deciding model is asked with `tool_choice` none, so it never calls one and stays fast;
the composer may; a short system note ending each deciding request says so, since the deciding model otherwise ends
its turn at the tool call it may not make. A thinking block is bound to the system prompt, the tools and every message
before it, and `tool_choice` is not part of that: the tool blocks the composer leaves in the conversation stay valid
for both.

The web search runs on Anthropic's side (its results come back in the composer's reply); a dossier read runs here,
from FAMILIAR_DOSSIERS: one Markdown file per person, `<slug>.md`, whose front matter names them.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

BETA = "inline-tools-2026-09-15"
SEARCH_TYPES = ("web_search_20260209", "web_search_20250305")
SEARCH_DEFAULT = SEARCH_TYPES[0]
OFF = ("off", "none", "")
SEARCH_USES = 1          # web searches in one composer call (the tool's `max_uses`): one takes about 7 s, two 15 s
MAX_STEPS = 4            # composer calls in one request: each but the last ends in a dossier read or a pause_turn
MIN_CALL_S = 2.0         # a composer call is not begun with less time than this before the deadline
DEADLINE = 20.0          # seconds from a request's start by which a composed reply must be ready, else nothing shows
DOSSIER_TOOL = "read_dossier"
DOSSIER_CAP = 40_000     # characters of a dossier handed back
NO_TOOL_CHOICE = {"type": "none"}
# Seen by the deciding model only, last in its request: without it Haiku, seeing tools it may not call, ended its turn
# where it would have called one, with no reply at all (4 of 4 bench trials that wanted research); with it, 6 of 6
# replied (a `say` when research would help).
DECIDE_NOTE = ("[familiar: this reply cannot call a tool. Reply now, as the frame says: NOTHING, a card from what you "
               "know, or a `say`; a `say` that needs a fact is researched before it is spoken.]")
# (w8) The same for a request that carries a typed line, which is never answered NOTHING.
# The deciding model hands a typed line that needs looking up to the composer with `research` (w8: without it, "Search
# the web: ..." was answered from what Haiku knew, and no search ran).
RESEARCH = "research"
DECIDE_TYPED_NOTE = ("[familiar: this reply cannot call a tool. Atin typed to you: reply now with your answer, from "
                     "what you know, as the frame says. When the answer needs a web search or a speaker's dossier (he "
                     "asks you to search or look something up, or for news, or for what you do not know), reply "
                     '{"kind": "research", "text": "<what to find, in a few words>"} instead: it is looked up and '
                     "answered for you. Only when he asks for a line to say aloud, reply with a `say`; one that needs "
                     "a fact is researched before it is spoken.]")


@dataclass(frozen=True)
class Dossier:
    slug: str
    name: str
    path: Path


@dataclass(frozen=True)
class Research:
    """What the composer may use in one session. Fixed when the session's engine is made: the tool definitions are
    part of every request's prefix, so they never change within a conversation."""

    search: str | None                      # the web search tool's type, or None
    dossiers: tuple[Dossier, ...] = ()
    deadline: float = DEADLINE
    search_uses: int = SEARCH_USES

    @property
    def on(self) -> bool:
        return bool(self.search or self.dossiers)

    def message(self) -> dict:
        """The system message that follows the first user turn: what the tools are for, then the tools."""
        means = []
        if self.search:
            means.append("search the web once" if self.search_uses == 1
                         else f"search the web (at most {self.search_uses} searches)")
        if self.dossiers:
            means.append("read a conference speaker's dossier (read_dossier)")
        text = ("[familiar: research for lines to say aloud and answers]\n"
                "While you write a line to say aloud (`say`) or the answer to a line Atin typed (`answer`), you may "
                f"first {' or '.join(means)}, when it needs a fact you do not have: who someone in the room is and "
                "what they did lately, or news that came up. Most need neither, and no other card uses them. These "
                "are the only tools: a card or a `say` is your reply, the one JSON line, never a tool call. When a "
                "tool cannot be called, reply as you otherwise would.")
        if self.search:
            text += ("\nA search query names only a public person, organisation or event and a topic: never words "
                     "said in the room, never anything about Atin, and nothing from a dossier that is not already "
                     "public. A line Atin typed is never a query as it stands.")
        blocks: list[dict] = [{"type": "text", "text": text}]
        for definition in self.definitions():
            blocks.append({"type": "tool_addition", "tool": {"type": "tool_definition", "definition": definition}})
        return {"role": "system", "content": blocks}

    def decide_note(self, typed: bool = False) -> dict:
        """The system message that ends every deciding request, (w8) with its own words when Atin typed. The
        conversation keeps it only before a reply of the deciding model's that it keeps; a composed reply follows the
        request without it."""
        return {"role": "system", "content": DECIDE_TYPED_NOTE if typed else DECIDE_NOTE}

    def definitions(self) -> list[dict]:
        out: list[dict] = []
        if self.search:
            out.append({"type": self.search, "name": "web_search", "max_uses": self.search_uses})
        if self.dossiers:
            people = "; ".join(f"{d.slug} ({d.name})" for d in self.dossiers)
            out.append({"name": DOSSIER_TOOL,
                        "description": ("Read the research dossier of one conference speaker: who they are, what they "
                                        "did lately, openers, and what to handle with care. Markdown, a few thousand "
                                        f"words. `slug` is one of: {people}."),
                        "input_schema": {"type": "object", "properties": {"slug": {"type": "string"}},
                                         "required": ["slug"]}})
        return out

    def run(self, block: dict) -> tuple[dict, dict]:
        """One client tool call from the composer: its `tool_result` block and the record of the use."""
        name, args = block.get("name"), block.get("input") or {}
        if name != DOSSIER_TOOL or not self.dossiers:
            return _result(block, f"no tool named {name!r}", True), {"tool": str(name), "error": "unknown tool"}
        slug = str(args.get("slug") or "").strip().lower()
        found = next((d for d in self.dossiers if d.slug == slug), None)
        if found is None:
            known = ", ".join(d.slug for d in self.dossiers)
            return (_result(block, f"no dossier for {slug!r}; slugs: {known}", True),
                    {"tool": DOSSIER_TOOL, "slug": slug, "found": False})
        try:
            text = found.path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return (_result(block, f"the dossier for {slug} cannot be read: {exc.strerror}", True),
                    {"tool": DOSSIER_TOOL, "slug": slug, "found": False})
        if len(text) > DOSSIER_CAP:
            text = text[:DOSSIER_CAP] + "\n... (cut)"
        return _result(block, text, False), {"tool": DOSSIER_TOOL, "slug": slug, "found": True}


def _result(block: dict, text: str, error: bool) -> dict:
    out = {"type": "tool_result", "tool_use_id": block.get("id"), "content": text}
    return {**out, "is_error": True} if error else out


def client_calls(content: list[dict] | None) -> list[dict]:
    """The client tool calls in a reply (`tool_use` blocks), in order."""
    return [b for b in content or [] if b.get("type") == "tool_use"]


def searches(content: list[dict] | None, known: dict | None = None) -> list[dict]:
    """The web searches begun in a reply, as records: the query, and how many results came back (or the error code).
    `known` maps the ids of searches begun in earlier calls of the same reply to their records: a result that comes
    in this reply for one of them (after a pause_turn) is counted on that record, and this reply's searches are
    added to it."""
    known = {} if known is None else known
    out = []
    for b in content or []:
        if b.get("type") == "server_tool_use" and b.get("name") == "web_search":
            use = {"tool": "web_search", "query": str((b.get("input") or {}).get("query") or "")}
            known[b.get("id")] = use
            out.append(use)
    for b in content or []:
        if b.get("type") != "web_search_tool_result" or b.get("tool_use_id") not in known:
            continue
        got, use = b.get("content"), known[b.get("tool_use_id")]
        if isinstance(got, list):
            use["results"] = len(got)
        elif isinstance(got, dict):
            use["error"] = str(got.get("error_code") or "error")
    return out


def used_tools(turns: list[dict]) -> bool:
    """Whether a reply's turns call a tool, the server's or a client one."""
    return any(isinstance(m.get("content"), list) and any(b.get("type") in ("tool_use", "server_tool_use")
                                                            for b in m["content"])
               for m in turns if m.get("role") == "assistant")


def load_dossiers(folder: Path) -> tuple[Dossier, ...]:
    """Every `<slug>.md` in `folder`, named by its front matter's `name:` (else the slug), in slug order."""
    out = []
    for path in sorted(folder.glob("*.md")):
        try:
            head = path.read_text(encoding="utf-8", errors="replace")[:2000]
        except OSError:
            continue
        m = re.search(r"^name:\s*(.+?)\s*$", head, re.MULTILINE)
        out.append(Dossier(slug=path.stem.lower(), name=m.group(1) if m else path.stem, path=path))
    return tuple(out)


SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,99}")
OPENING_PARAGRAPHS = 3   # (w7) of a dossier's first section, for the phone's full card
OPENING_CAP = 2400       # characters of them
OPENING_READ = 20_000    # characters of a dossier looked at for them
HEADING = re.compile(r" {0,3}(#{1,6})(?:[ \t]+(.*))?")
UNDERLINE = re.compile(r" {0,3}(?:=+|-+)[ \t]*")      # under a line, it makes that line a heading
# (W9) Any line that reads as a heading however it is indented or nested (a list item, a quote, no space after the
# marks), and any rule: the section stops at each, since what follows may be a part never meant for the phone.
MARKED = re.compile(r"[ \t]*(?:(?:[>*+-]|\d{1,9}[.)])[ \t]*)*#")
RULE = re.compile(r" {0,3}(?:(?:\*[ \t]*){3,}|(?:_[ \t]*){3,}|(?:-[ \t]*){3,})")
FENCE = re.compile(r"(?:---|\.\.\.)[ \t]*")           # the line that closes front matter
OPENING_ROOM = 80        # (W9) characters a further paragraph needs, else the opening ends before it
COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
# No pattern here repeats a part that could match the same text two ways: each takes time in line with its text.
LINK = re.compile(r"\[([^\[\]]{0,300})\]\(((?:[^()]|\([^()]{0,200}\)){0,1000})\)")   # (w12) its target, group 2
# (w12) A link whose text holds one level of brackets (`[[PDF] A paper](url)`): read with them taken out.
NESTED = re.compile(r"\[((?:[^\[\]\n]{0,100}\[[^\[\]\n]{0,100}\]){1,5}[^\[\]\n]{0,100})\]\((?=\s*<?(?:https?://|www\.))")
REFERENCE = re.compile(r"r?\d+[a-z]?")
CITATION = re.compile(r" ?(?:\[r?\d+[a-z]?(?:, ?r?\d+[a-z]?)*\]|\(Sources? [\d, ]+\))")
EMPHASIS = re.compile(r"\*{1,2}([^*]+)\*{1,2}")


IMAGE = re.compile(r"!\[[^\[\]]{0,300}\]\((?:[^()]|\([^()]{0,200}\)){0,1000}\)")
ADDRESS = re.compile(r"<(?:https?|mailto):[^<>\s]{0,2000}>|\b(?:https?://|www\.)\S{0,2000}")
DEFINITION = re.compile(r" {0,3}\[\^?[^\[\]]{1,300}\]:")   # a link's or a footnote's definition: never shown
# (w12) A link or an address, in one pass from left to right, so the links a paragraph keeps stay in its order.
LINK_OR_ADDRESS = re.compile(f"{LINK.pattern}|{ADDRESS.pattern}")
WEB = ("http", "https")
HELD = "\ue000"         # (w12) stands for a kept link while the rest of its paragraph is made plain
ENDS = ".,;:!?*`\"'\u201d\u2019"   # (w12) what ends a sentence after a bare address: left outside its link
UNSAFE = re.compile(r"[\s\x00-\x1f\x7f]")
URL_MAX = 1000           # (w12) characters of a kept link's address (as written out), else the link is not kept
SHOWN_MAX = 80           # (w12) characters a bare address shows as, else cut with "…"

Piece = str | tuple[str, str]   # (w12) plain text, or a kept link as (its text, its address)


def web_address(url: str) -> bool:
    """(w12) Whether `url` is an http or https address with a host, with no space or control character in it."""
    if UNSAFE.search(url):
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme in WEB and bool(parts.hostname)


def unnest(text: str) -> str:
    """(w12) `text` with the brackets inside a link's text taken out, so `[[PDF] A paper](url)` reads as one link."""
    return NESTED.sub(lambda m: "[" + " ".join(m[1].replace("[", "").replace("]", "").split()) + "](", text)


def link_text(text: str) -> str:
    """(w12) `text` with each Markdown link `[name](url)` as its name, for whatever shows it as plain text: a card's
    `text`, the lens, the listening frame's roster."""
    return LINK.sub(lambda m: m[1], unnest(text))


def _shown(piece: Piece) -> str:
    return piece if isinstance(piece, str) else piece[0]


def _written(piece: Piece) -> str:
    return piece if isinstance(piece, str) else f"[{piece[0]}]({piece[1]})"


def _trim(address: str) -> tuple[str, str]:
    """(w12) A bare address and the marks after it that end a sentence: ENDS, and a `)` the address does not open."""
    opened, closed, end = address.count("("), address.count(")"), len(address)
    while end:
        mark = address[end - 1]
        if mark == ")" and closed > opened:
            closed -= 1
        elif mark not in ENDS:
            break
        end -= 1
    return address[:end], address[end:]


def _keep(url: str) -> str | None:
    """(w12) A link's address as the opening writes it, or None when the link is not kept: an http(s) address with a
    host, its parentheses written %28 and %29, at most URL_MAX characters. A kept link so always reads back as one
    `[text](url)`, its text 1 to 300 characters without brackets and its url without spaces or parentheses."""
    if not web_address(url):
        return None
    url = url.replace("(", "%28").replace(")", "%29")
    return url if len(url) <= URL_MAX else None


def _host_path(url: str) -> str:
    """(w12) How a bare address shows: its host and path, without the scheme, a trailing `/` or any bracket, at most
    SHOWN_MAX characters."""
    parts = urlsplit(url)
    shown = (parts.netloc.rpartition("@")[2] + parts.path).removesuffix("/").replace("[", "").replace("]", "")
    return shown if len(shown) <= SHOWN_MAX else shown[:SHOWN_MAX - 1] + "…"


def _pieces(text: str) -> list[Piece]:
    """One paragraph as plain text, (w12) and the web links it keeps, in order. A link whose text is only a citation's
    number goes; one whose target is an http(s) address with a host is kept (`_keep`), its text without emphasis (the
    address is the target's first word, angle brackets gone, so a title goes); any other link is its text. A bare or
    angled web address (W9: once left out) is kept as a link shown as its host and path (`www.` ones made https), with
    the marks that end a sentence after it outside; other addresses, images, citation marks and emphasis go. Each kept
    link is HELD while the rest is made plain, so nothing here ever changes an address."""
    kept: list[tuple[str, str]] = []

    def hold(shown: str, url: str) -> str:
        kept.append((shown, url))
        return HELD

    def address(m: re.Match[str]) -> str:
        if m[0].startswith("<"):
            url, after = m[0][1:-1], ""
        else:
            url, after = _trim(m[0])
            url = f"https://{url}" if url.startswith("www.") else url
        kept_url = _keep(url)
        return hold(_host_path(url), kept_url) + after if kept_url else after

    def piece(m: re.Match[str]) -> str:
        if not m[0].startswith("["):
            return address(m)
        if REFERENCE.fullmatch(m[1]):
            return ""
        target = m[2].split()
        url = _keep(target[0].removeprefix("<").removesuffix(">")) if target else None
        if url is None:
            return ADDRESS.sub(address, m[1])         # its text, read like any other
        shown = " ".join(EMPHASIS.sub(r"\1", m[1]).split())
        return hold(shown, url) if shown else ""

    text = IMAGE.sub("", " ".join(text.replace(HELD, "").split()))
    text = LINK_OR_ADDRESS.sub(piece, unnest(text))
    text = EMPHASIS.sub(r"\1", CITATION.sub("", text))
    text = re.sub(r" ([.,;:])", r"\1", " ".join(text.split()))
    out: list[Piece] = []
    for i, part in enumerate(text.split(HELD)):
        out += ([part] if part else []) + kept[i:i + 1]
    return out


def _cut(pieces: list[Piece], room: int) -> list[Piece]:
    """(w12) The pieces that show in `room` characters, "…" included: the cut falls in plain text at a word boundary,
    or before a link that would not fit, never inside one. Empty when nothing would show before the "…"."""
    out: list[Piece] = []
    budget = room - 1
    for piece in pieces:
        shown = _shown(piece)
        if len(shown) <= budget:
            out.append(piece)
            budget -= len(shown)
            continue
        if isinstance(piece, str):
            head = piece[:budget]
            if piece[budget:budget + 1] != " " and " " in head:
                head = head.rsplit(" ", 1)[0]              # drops the word the cut falls in
            elif piece[budget:budget + 1] != " " and out:
                head = ""                                  # the end of a word a link began
            out.append(head)
        break
    while out and isinstance(out[-1], str) and not out[-1].strip():
        out.pop()
    if not out:
        return []
    if isinstance(out[-1], str):
        out[-1] = out[-1].rstrip()
    return out + ["…"]


def _first_section(text: str) -> tuple[str, list[str]]:
    """The title of the first `## ` section and its paragraphs, up to the next heading of any level (underlined ones,
    and (W9) one in a list item or a quote), or a rule: whatever follows may be a part never meant for the phone.
    (W9) Only the dossier's own `# ` title may stand before it: when the first other heading is not a `## ` one with a
    title, there is no opening, never a later section."""
    title, paragraphs, block, above = None, [], [], ""
    for line in text.splitlines():
        heading = HEADING.fullmatch(line)
        if title is None:
            if heading and heading[1] == "#":
                above = ""
                continue
            if heading and heading[1] == "##" and (heading[2] or "").strip(" \t#"):
                title = heading[2].strip(" \t#")
                continue
            if MARKED.match(line) or (above.strip() and UNDERLINE.fullmatch(line) and "-" in line):
                return "", []
            above = line
            continue
        if UNDERLINE.fullmatch(line):
            block = []                          # what stood above it is the next heading
            break
        if MARKED.match(line) or RULE.fullmatch(line):
            break
        if DEFINITION.match(line):
            continue
        if line.strip():
            block.append(line)
        elif block:
            paragraphs.append(" ".join(block))
            block = []
    return title or "", paragraphs + ([" ".join(block)] if block else [])


def _front_matter(text: str) -> tuple[str, str]:
    """(W9) The front matter and the rest: only when the first line is `---` and a `---` or `...` line closes it
    before any heading, so a rule or an unclosed block never hides the first section."""
    lines = text.split("\n")
    if lines[0].rstrip() != "---":
        return "", text
    for i, line in enumerate(lines[1:], 1):
        if FENCE.fullmatch(line):
            return "\n".join(lines[1:i]), "\n".join(lines[i + 1:])
        if MARKED.match(line):
            break
    return "", text


def dossier_opening(folder: Path, slug: str) -> dict | None:
    """(w7) The opening of one speaker's dossier, for the phone's full card: {slug, name, section, paragraphs}, the
    paragraphs of its first `## ` section (at most OPENING_PARAGRAPHS, OPENING_CAP characters in all) as plain text:
    no citation marks, no emphasis; (w12) web links kept as `[text](url)` (`_pieces`), each counted as its text, and a
    cut never inside one (`_cut`); the opening ends at a cut. None for a slug that names no file of the folder."""
    if not SLUG.fullmatch(slug):
        return None
    root = folder.expanduser().resolve()
    path = (root / f"{slug}.md").resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return None
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:     # (W9) a byte order mark is not text
            text = f.read(OPENING_READ)
    except OSError:
        return None
    head, text = _front_matter(text)
    m = re.search(r"^name:[ \t]*(\S.*)$", head, re.MULTILINE)
    name = m.group(1).strip() if m else slug
    section, blocks = _first_section(COMMENT.sub("", text))
    paragraphs: list[str] = []
    used = 0
    for pieces in filter(None, map(_pieces, blocks)):
        if paragraphs and OPENING_CAP - used < OPENING_ROOM:
            break                                   # (W9) never a stub of a paragraph after a long one
        shown = sum(len(_shown(p)) for p in pieces)
        cut = used + shown > OPENING_CAP
        if cut:
            pieces = _cut(pieces, OPENING_CAP - used)
            shown = sum(len(_shown(p)) for p in pieces)
        if pieces:
            paragraphs.append("".join(map(_written, pieces)))
            used += shown
        if cut or len(paragraphs) == OPENING_PARAGRAPHS or used >= OPENING_CAP:
            break                                   # (w12) nothing follows a cut paragraph
    return {"slug": slug, "name": name, "section": section, "paragraphs": paragraphs}


def config() -> Research:
    """The composer's research from the environment (makes no network call):
    FAMILIAR_COMPOSE_SEARCH: the web search tool's type (default web_search_20260209), or `off`;
    FAMILIAR_DOSSIERS: the folder of speaker dossiers (unset: no dossier tool);
    FAMILIAR_COMPOSE_DEADLINE: seconds from a request's start by which a composed reply must be ready (default 20)."""
    search = (os.environ.get("FAMILIAR_COMPOSE_SEARCH") or SEARCH_DEFAULT).strip()
    if search.lower() in OFF:
        search = None
    elif search not in SEARCH_TYPES:
        raise ValueError(f"FAMILIAR_COMPOSE_SEARCH must be one of {', '.join(SEARCH_TYPES)} or off: {search!r}")
    folder = (os.environ.get("FAMILIAR_DOSSIERS") or "").strip()
    dossiers: tuple[Dossier, ...] = ()
    if folder:
        path = Path(folder).expanduser()
        if not path.is_dir():
            raise ValueError(f"FAMILIAR_DOSSIERS is not a folder: {path}")
        dossiers = load_dossiers(path)
    raw = os.environ.get("FAMILIAR_COMPOSE_DEADLINE") or str(DEADLINE)
    try:
        deadline = float(raw)
    except ValueError:
        raise ValueError(f"FAMILIAR_COMPOSE_DEADLINE must be a number of seconds: {raw!r}") from None
    if not 0 < deadline <= 600:
        raise ValueError(f"FAMILIAR_COMPOSE_DEADLINE must be above 0 and at most 600: {raw!r}")
    return Research(search=search, dossiers=dossiers, deadline=deadline)
