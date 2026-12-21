"""Initial screen only. Never replay these coordinates in another browser."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .adapter import _unambiguous, select_element
from .element import Element


class ButtonSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Literal[1]
    generation_id: str
    files_sha256: dict[str, str]
    complete: bool
    elements: list[Element] = Field(max_length=100)


def select_observed_button(step: str, snapshot: dict, source: dict) -> Element | None:
    observation = ButtonSnapshot.model_validate(snapshot)
    if (observation.generation_id != str(source["id"])
            or not observation.files_sha256
            or observation.files_sha256 != source["files_sha256"]):
        raise ValueError("Button observation does not match generation")
    if not observation.complete:
        return None
    choice = select_element(step, observation.elements)
    # An offscreen or disabled sibling must not silently disambiguate a name.
    if choice is None or not _unambiguous(step, choice, observation.elements):
        return None
    return choice
