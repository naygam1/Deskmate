"""The Brain: ties character + memory + model together.

Single entry point `chat()` that the API layer calls. It owns no HTTP details
and knows nothing about FastAPI.
"""

from __future__ import annotations

import re
import time
from collections.abc import Iterator
from datetime import datetime

from .. import character, language
from ..memory.conversation import ConversationMemory
from .llm import LLMError, LLMProvider, LLMReply

_ACTION = re.compile(r"\*[^*\n]{0,200}\*")


def spoken_only(text: str) -> str:
    """Drop narrated actions such as *looks away*; keep what she says."""
    cleaned = " ".join(_ACTION.sub(" ", text).split())
    return cleaned or " ".join(text.replace("*", " ").split())


def _without_actions(chunks):
    """The same, while the reply is still arriving."""
    held, inside, said = "", False, False
    for chunk in chunks:
        out = ""
        for char in chunk:
            if inside:
                held += char
                if char == "*":
                    held, inside = "", False
                elif char == "\n" or len(held) > 200:  # a stray asterisk, not an action
                    out, held, inside = out + held[1:], "", False
            elif char == "*":
                held, inside = "*", True
            else:
                out += char
        if not said:
            out = out.lstrip()
        if out:
            said = True
            yield out
    if held[1:].strip():
        yield held[1:]


# "Still on Claude." / "You're still glued to the screen." Small models fall into opening
# every reply this way; questions ("Still awake?") are kept.
_FILLER = re.compile(r"^\s*(?:you'?re\s+|you\s+are\s+)?still\b[^.!?\n]{0,60}[.!]+\s+", re.I)


def drop_filler(text: str) -> str:
    """Cut a short "still ..." opening sentence when more of the reply follows."""
    cut = _FILLER.match(text)
    return text[cut.end():] if cut and text[cut.end():].strip() else text


def _without_filler(chunks):
    """The same, while the reply is still arriving: hold back until the first sentence ends."""
    held, done = "", False
    for chunk in chunks:
        if done:
            yield chunk
            continue
        held += chunk
        opening = _FILLER.match(held)
        if opening and not held[opening.end():]:
            continue  # the next chunk may contain the actual reply
        if re.search(r"[.!?]\s", held) or len(held) > 90:
            done = True
            yield drop_filler(held)
    if not done and held:
        yield drop_filler(held)


class Brain:
    def __init__(self, provider: LLMProvider, memory: ConversationMemory, max_message_chars: int = 4000) -> None:
        self.provider = provider
        self.memory = memory
        self.max_message_chars = max_message_chars
        self.schedule_context = None
        self.turn_count = 0

    def now(self) -> datetime:
        return datetime.now()

    def english(self, message: str) -> str:
        """What the user wants in Vietnamese as an English command, for what works without the model. Any other message as it is."""
        if not language.wish(message):
            return message
        try:
            return language.english(lambda rules, said: self.provider.complete(rules, [{"role": "user", "content": said}], temperature=0, max_tokens=160),
                                   message)
        except LLMError:
            return message

    def _context(self, message: str, extra_context: str | None = None) -> list[dict[str, str]]:
        """The conversation so far and this message, with notes about the calendar and memories after it."""
        context = [*self.memory.as_messages(), {"role": "user", "content": message}]
        note = self.schedule_context(message) if self.schedule_context else None
        return [*context, *({"role": "system", "content": text} for text in (note, extra_context) if text)]

    def _prompt_now(self) -> str:
        """The character, plus the facts that change: the time, the language, and what it can really do."""
        remind = "'nhắc mình ...'" if language.vietnamese() else "'remind me ...'"
        return (
            f"{character.current().prompt()}\n\n"
            f"It is now {self.now():%A %d %B %Y, %H:%M} where the user is.\n\n"
            "What you can really do in this chat: talk, and remember things the user asks you "
            "to remember. Reminders are saved only when the user says "
            f"{remind} with a time, and you are not the one who saves them, "
            "so never claim to have set one. You cannot open apps, play music or see "
            "the screen unless a [screen] note is given: things to do on this PC are for control mode, "
            "which the user switches on. Never say you did something unless a note says it was done.\n\n"
            f"{language.rule()} Your answers "
            "are read aloud, so keep them to one to three short sentences.\n\n"
            "Never make up a past: no dreams, exams, meals, places or earlier talks "
            "that are not in this conversation or a [memory] note, neither yours nor "
            "the user's. When you know little, react to what they just said or ask."
            f"{self._fresh_start()}"
        )

    def _fresh_start(self) -> str:
        """Small models lean on one opening. Name the recent ones to avoid."""
        openings = []
        for turn in self.memory.as_messages():
            if turn["role"] == "assistant":
                words = turn["content"].split()[:2]
                if words:
                    openings.append(" ".join(words))
        if not openings:
            return ""
        # Quoting her old openings primed the model to repeat them; just steer instead.
        return ("\n\nStart this reply with your own reaction to what they just said, "
                "not with what they are doing or where they are.")

    def chat(self, message: str, extra_context: str | None = None, *,
             user_context: str | None = None) -> LLMReply:
        """Send one user message and return the reply.

        Raises LLMError if the backend fails; the caller converts that into an
        HTTP response. History is only updated after a successful reply so a
        failure does not poison the conversation.
        """
        started = time.perf_counter()
        # Keep untrusted reference material at user priority and out of history.
        payload = self._context(message, extra_context)
        if user_context:
            turn = next(item for item in reversed(payload) if item["role"] == "user")
            turn["content"] += "\n" + user_context

        text = self.provider.complete(self._prompt_now(), payload)
        latency_ms = int((time.perf_counter() - started) * 1000)

        text = drop_filler(spoken_only(text or ""))
        if not text:
            raise LLMError("the model returned an empty reply")

        self.memory.add_exchange(message, text)
        self.turn_count += 1

        return LLMReply(
            text=text,
            model=self.provider.model,
            backend=self.provider.name,
            latency_ms=latency_ms,
        )

    def stream(self, message: str, extra_context: str | None = None) -> Iterator[str]:
        """The reply, chunk by chunk.

        Yields text as it arrives. History is appended only after a complete,
        non-empty reply, so a failure mid-stream does not poison the
        conversation.
        """
        payload = self._context(message, extra_context)
        parts: list[str] = []
        for chunk in _without_filler(_without_actions(self.provider.stream(self._prompt_now(), payload))):
            parts.append(chunk)
            yield chunk

        text = "".join(parts).strip()
        if not text:
            raise LLMError("the model returned an empty reply")

        self.memory.add_exchange(message, text)
        self.turn_count += 1

    def status(self) -> dict:
        return {
            "llm": {
                **self.provider.info(),
                "available": self.provider.is_available(),
            },
            "memory": {
                "messages": len(self.memory),
                "max_messages": self.memory.max_turns,
                "turns": self.turn_count,
            },
            "persona": {"name": character.me()},
        }

    def reset(self) -> None:
        self.memory.clear()
        self.turn_count = 0
