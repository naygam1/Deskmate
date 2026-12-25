"""She no longer opens replies with "Still on Claude." filler."""

import pytest

from server.brain.brain import _without_filler, drop_filler


@pytest.mark.parametrize("raw,kept", [
    ("Still on Claude. What are you even working on?", "What are you even working on?"),
    ("Still here, just watching you. I'm alright, why ask?", "I'm alright, why ask?"),
    ("You're still glued to the screen. What's got you down?", "What's got you down?"),
    ("Still awake? Go to sleep, dummy.", "Still awake? Go to sleep, dummy."),       # a real question stays
    ("Still on.", "Still on."),                                                     # nothing else to say: keep
    ("I'm still here for you, okay?", "I'm still here for you, okay?"),             # not an opening filler
    ("H-huh? Thanks, I guess.", "H-huh? Thanks, I guess."),
])
def test_drop_filler(raw, kept):
    assert drop_filler(raw) == kept


def test_streamed_reply_drops_filler_across_chunks():
    chunks = ["Still o", "n Claude.", " Did you", " eat yet?"]
    assert "".join(_without_filler(iter(chunks))) == "Did you eat yet?"
    assert "".join(_without_filler(iter(["Hey", " you."]))) == "Hey you."


def test_filler_on_a_chunk_boundary_waits_for_the_rest():
    for raw in ("Still here.  How was lunch?", "Still here.  ", "Still here?  Hello."):
        for i in range(len(raw) + 1):
            assert "".join(_without_filler([raw[:i], raw[i:]])) == drop_filler(raw)
