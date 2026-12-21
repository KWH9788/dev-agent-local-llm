"""Reduced WebTestPilot Element. See NOTICE.md for attribution and changes."""

from pydantic import BaseModel, ConfigDict, Field


class Element(BaseModel):
    """Read only candidate fields from an upstream DOM observation."""

    model_config = ConfigDict(strict=True, frozen=True, extra="ignore", allow_inf_nan=False)

    id: int = Field(ge=0)
    tag_name: str = Field(alias="tagName", min_length=1, max_length=64)
    text_content: str | None = Field(alias="textContent", max_length=2048)
    # Visible row or group heading supplied by the observer, never raw HTML.
    context: str | None = Field(default=None, max_length=256)
    visible: bool
    x: float
    y: float
    width: float = Field(ge=0)
    height: float = Field(ge=0)
