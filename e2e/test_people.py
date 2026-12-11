"""A name heard in the room brings that person's card, and only theirs (PROTOCOL.md, `person` cards, w2 to w12).

Speech arrives as scripted lines against a synthetic people file. Every script ends with a line that names no one: the
server handles lines in order, so once that line is heard every card the earlier lines bring has been sent.
"""
import pytest
from harness import Phone, Room, local_time, turns

CLOSING = "That is all for now."


def said(*texts: str) -> list[dict]:
    """The lines of a script, two seconds each, then the closing line."""
    return turns(*((2.0 * i + 0.2, 2.0 * i + 1.8, text) for i, text in enumerate([*texts, CLOSING])))


async def hear_script(phone: Phone, script: list[dict]) -> None:
    """Send the audio the script spans and wait for its closing line to come back."""
    await phone.hear(script[-1]["end"] + 1.0)
    await phone.heard(CLOSING)


def carded(phone: Phone) -> list[tuple]:
    """(slug, heard, heard_as) of each person card the phone was sent, in order."""
    return [(c["person"]["slug"], c["heard"], c["heard_as"]) for c in phone.all("card", kind="person")]


async def session_of(room: Room, script: list[dict]) -> list[dict]:
    """Run one casual session over the script and return the person cards its producer was sent."""
    async with room.phone() as phone:
        await phone.start()
        await hear_script(phone, script)
        await phone.stop()
        return phone.all("card", kind="person")


# --- who is carded, and when ---------------------------------------------------------------------------------------

HEARD = said("Later we will hear from Odile Marchetti about the orchard.")


@pytest.mark.room(listener="off", stt=HEARD, people=[
    {"slug": "odile-marchetti", "name": "Odile Marchetti", "one_line": "Restores old orchards.",
     "openers": ["Which apple would you save?"]},
    {"slug": "piers-haldane", "name": "Piers Haldane", "one_line": "Writes first drafts."}])
async def test_a_name_heard_in_the_room_brings_that_persons_card_without_the_model(room: Room):
    cards = await session_of(room, HEARD)
    assert len(cards) == 1
    card = cards[0]
    assert (card["person"]["slug"], card["person"]["name"], card["heard"], card["heard_as"]) == (
        "odile-marchetti", "Odile Marchetti", "mentioned", None)
    assert card["text"] == "Odile Marchetti. Restores old orchards."
    assert card["person"]["openers"] == ["Which apple would you save?"]
    assert local_time(card["emitted_at"])
    assert room.model.requests == [] and room.meta()["spend"]["requests"] == 0


INTRODUCTIONS = said(
    "Hello everyone, my name is Odile Marchetti.",       # introduced: shown
    "Piers Haldane wrote the first draft.",              # mentioned: shown
    "Hi, I'm Piers Haldane, glad to be here.",           # his first introduction: shown, though he was mentioned
    "I'm Odile Marchetti again.",                        # introduced twice: only a mention, and she has just had a card
    "Piers Haldane's notes are on the table.")           # mentioned again just after his card: not shown again


@pytest.mark.room(listener="off", stt=INTRODUCTIONS, people=[
    {"slug": "odile-marchetti", "name": "Odile Marchetti"}, {"slug": "piers-haldane", "name": "Piers Haldane"}])
async def test_a_person_introduced_or_mentioned_is_carded_once_not_again_and_again(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await hear_script(phone, INTRODUCTIONS)
        await phone.stop()
        assert carded(phone) == [("odile-marchetti", "introduced", None), ("piers-haldane", "mentioned", None),
                                 ("piers-haldane", "introduced", None)]
    assert [(c["person"]["slug"], c["heard"]) for c in room.rows("cards")] == [
        ("odile-marchetti", "introduced"), ("piers-haldane", "mentioned"), ("piers-haldane", "introduced")]


ATTENDEES = said(
    "Today we heard from Corwin Kole about the harvest.",     # the attendee, not the speaker Corwin
    "Then Corwin answered the next question.",                # the speaker
    "I saw Benedikt near the stage.",                         # an attendee's first name alone: no one
    "Later I met Benedikt Shore at the door.")                # the attendee


def attendee(slug: str, name: str) -> dict:
    return {"slug": slug, "name": name, "kind": "attendee", "listed_as": "Guest",
            "site_profile": {"line": "Gardener", "url": f"https://tickets.example.org/people/{slug}"}}


@pytest.mark.room(listener="off", stt=ATTENDEES, people=[
    {"slug": "corwin", "name": "Corwin", "one_line": "Keeps the greenhouse."},
    attendee("corwin-kole", "Corwin Kole"), attendee("benedikt-shore", "Benedikt Shore")])
async def test_an_attendee_is_carded_only_by_their_exact_full_name(room: Room):
    cards = await session_of(room, ATTENDEES)
    assert [(c["person"]["slug"], c["heard"], c["heard_as"]) for c in cards] == [
        ("corwin-kole", "mentioned", None), ("corwin", "mentioned", None), ("benedikt-shore", "mentioned", None)]
    assert cards[0]["person"]["site_profile"]["line"] == "Gardener" and cards[0]["person"]["photo"] is None
    assert cards[0]["photo_url"] is None


UNCARDED = said(
    "I'm Thessaly Brandt and I wrote it.",           # her entry says she is never carded, introduced or mentioned
    "Thessaly Brandt was there.",
    "We asked Thessaly about it.",                   # her name still counts: the first name is shared, so no one
    "Bram Okoye was late.",                          # unspeakable and the only one of his name
    "Later we met Thessaly Orme in the hall.")


@pytest.mark.room(listener="off", stt=UNCARDED, people=[
    {"slug": "thessaly-brandt", "name": "Thessaly Brandt", "speakable": False},
    {"slug": "thessaly-orme", "name": "Thessaly Orme"},
    {"slug": "bram-okoye", "name": "Bram Okoye", "speakable": False}])
async def test_a_person_the_file_marks_unspeakable_is_never_carded(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await hear_script(phone, UNCARDED)
        await phone.stop()
        assert carded(phone) == [("thessaly-orme", "mentioned", None)]
    assert [c["person"]["slug"] for c in room.rows("cards")] == ["thessaly-orme"]


MISHEARD = said(
    "Yesterday Hollis Benmark gave a talk.",         # one letter off (p heard as b)
    "Then Ansell Roads spoke about bridges.",        # what the ear writes for Ansel Rhodes
    "So Hilario joined the panel.",                  # a one-word spelling of Ilario
    "I heard Marit Dunwoop mention it.")             # two letters off by sound: someone else, no card


@pytest.mark.room(listener="off", stt=MISHEARD, people=[
    {"slug": "hollis-penmark", "name": "Hollis Penmark"},
    {"slug": "ansel-rhodes", "name": "Ansel Rhodes", "sounds_like": ["Ansell Roads"]},
    {"slug": "ilario-stone", "name": "Ilario Stone", "sounds_like": ["Hilario"]},
    {"slug": "marit-dunwood", "name": "Marit Dunwood"}])
async def test_a_name_the_ear_gets_wrong_still_cards_the_person_and_says_what_was_heard(room: Room):
    cards = await session_of(room, MISHEARD)
    assert [(c["person"]["slug"], c["heard"], c["heard_as"]) for c in cards] == [
        ("hollis-penmark", "mentioned", "Hollis Benmark"), ("ansel-rhodes", "mentioned", "Ansell Roads"),
        ("ilario-stone", "mentioned", "Hilario")]
    assert [c["person"]["name"] for c in cards] == ["Hollis Penmark", "Ansel Rhodes", "Ilario Stone"]


# --- what the card carries -----------------------------------------------------------------------------------------

LINKED = said("We owe the tide tables to Wilhelmina Aldous.")


@pytest.mark.room(listener="off", stt=LINKED, people=[{
    "slug": "wilhelmina-aldous", "name": "Wilhelmina Aldous",
    "links": [
        {"kind": "GitHub", "url": "https://github.com/waldous", "label": "  Code   and notes "},
        {"kind": "mastodon", "url": "https://social.example/@waldous"},          # a kind the phone has no key for
        {"kind": "x", "url": "https://x.example/waldous", "label": "X"},
        {"kind": "site", "url": "https://github.com/waldous", "label": "the same address again"},
        {"kind": "site", "url": "http://waldous.example/"},
        {"kind": "site", "url": "ftp://files.example/waldous"},                  # not a web address
        {"kind": "site", "url": "javascript:alert(1)"},
        {"kind": "site", "label": "no address"},
        "https://bare.example/not-an-object"],
    "x_bio": {"handle": "@waldous", "bio": "Writes about tides.\nSecond line here.", "read": "2026-12-01"}}])
async def test_a_persons_links_reach_the_card_in_order_and_cleaned(room: Room):
    (card,) = await session_of(room, LINKED)
    assert card["person"]["links"] == [
        {"kind": "github", "url": "https://github.com/waldous", "label": "Code and notes"},
        {"kind": "other", "url": "https://social.example/@waldous"},
        {"kind": "x", "url": "https://x.example/waldous", "label": "X"},
        {"kind": "site", "url": "http://waldous.example/"}]
    assert card["person"]["x_bio"] == "Writes about tides.\n\nSecond line here."


FULL = said("Next up is Tamar Quint.")
TALK = {"date": "2026-12-05", "start": "12:10", "time": "12:10–12:40 PM", "stage": " Stage 1 ",
        "title": "Slow software", "description": "Why the best tools take their time.", "url": "https://example.org/schedule/12"}


@pytest.mark.room(listener="off", stt=FULL, photos={"photos/tamar.jpg": b"\xff\xd8tamar"},
                  env={"FAMILIAR_CLOCK": "2026-12-05T09:00:00-08:00"},   # (d1) before her talk: not on stage
                  people=[{
    "slug": "tamar-quint", "name": "Tamar Quint", "shown_as": "Dr. Tamar Quint",
    "one_line": "Runs [Lantern Lab](https://lantern.example) on slow software.", "look_for": "A yellow raincoat.",
    "openers": ["What would you stop building?", "Who tests your tools?"], "photos": [{"src": "photos/tamar.jpg"}],
    "listed_as": "Director, Lantern Lab", "track": "Tools", "handles": "@tamar (X)", "lately": "Wrote about patience.",
    "site_profile": {"line": "Founder", "about": "First paragraph.\n\nSecond paragraph.",
                     "links": ["https://example.org/tamar"], "url": "https://tickets.example.org/people/12"},
    "status": "unconfirmed", "status_note": "The organiser, Dec 1: \"waiting to hear back\".",
    "speaking": "Sat Dec 5, 12:10–12:40 PM, Stage 1", "talks": [TALK]}])
async def test_the_card_holds_everything_the_full_card_shows(room: Room):
    (card,) = await session_of(room, FULL)
    assert card["text"] == "Dr. Tamar Quint. Runs Lantern Lab on slow software."
    assert card["photo_url"] == "/people/tamar-quint/photo"
    assert card["person"] == {
        "slug": "tamar-quint", "name": "Dr. Tamar Quint",
        "one_line": "Runs [Lantern Lab](https://lantern.example) on slow software.",
        "look_for": "A yellow raincoat.", "openers": ["What would you stop building?", "Who tests your tools?"],
        "photo": "photos/tamar.jpg", "speaking": "Sat Dec 5, 12:10–12:40 PM, Stage 1",
        "talks": [{"starts_at": "2026-12-05T12:10:00-08:00", "ends_at": "2026-12-05T12:40:00-08:00",
                   "stage": "Stage 1", "title": "Slow software", "description": "Why the best tools take their time.",
                   "url": "https://example.org/schedule/12"}],
        "listed_as": "Director, Lantern Lab", "track": "Tools", "handles": "@tamar (X)",
        "lately": "Wrote about patience.",
        "site_profile": {"line": "Founder", "about": "First paragraph.\n\nSecond paragraph.",
                         "links": ["https://example.org/tamar"], "url": "https://tickets.example.org/people/12"},
        "status": "unconfirmed", "status_note": 'The organiser, Dec 1: "waiting to hear back".',
        "links": [], "x_bio": ""}


KEPT = said("Please welcome Odile Marchetti.")


@pytest.mark.room(listener="off", stt=KEPT, people=[{"slug": "odile-marchetti", "name": "Odile Marchetti",
                                                     "one_line": "Restores old orchards."}])
async def test_a_person_card_is_kept_and_reaches_a_viewer_that_attaches_later(room: Room):
    async with room.phone() as phone:
        await phone.start()
        await hear_script(phone, KEPT)
        (card,) = phone.all("card", kind="person")
        async with room.phone() as viewer:
            await viewer.watch()
            assert viewer.all("card") == [card]
        await phone.stop()
    assert room.rows("cards") == [card]
