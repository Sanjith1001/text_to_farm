from pydantic import BaseModel, Field


class AgentInvokeRequest(BaseModel):
    session_id: str
    raw_input: str = Field(min_length=1, max_length=2000)
    llm_provider: str | None = None
    drafts: list[dict] | None = None   # current form state from the UI, one per pond (incl. manual edits)
    draft: dict | None = None          # older clients: a single pond

    def all_drafts(self) -> list[dict]:
        return list(self.drafts) if self.drafts is not None else ([self.draft] if self.draft else [])


class SaveRequest(BaseModel):
    session_id: str
    drafts: list[dict] | None = None   # every pond on the card (Save all: all or nothing)
    draft: dict | None = None          # older clients: a single pond
    index: int | None = None           # set = save only this pond; the others stay on the card

    def all_drafts(self) -> list[dict]:
        return list(self.drafts) if self.drafts is not None else ([self.draft] if self.draft else [])


class SessionRequest(BaseModel):
    session_id: str


class ReadingUpdate(BaseModel):
    """Manual edit from Readings History."""
    value: float
    pond: str = Field(min_length=1, max_length=40)
    # Choice fields; sent together by the History editor. "" or null clears an optional one.
    time_slot: str | None = None
    depth: str | None = None
