"""The Brain lives on app.state, built once at startup and reused for every request."""

from fastapi import Request

from ..brain.brain import Brain


def get_brain(request: Request) -> Brain:
    return request.app.state.brain
