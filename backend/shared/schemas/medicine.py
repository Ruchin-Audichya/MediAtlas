from pydantic import BaseModel, Field


class MedicineSearchResult(BaseModel):
    medicine_id: str
    medicine_name: str
    canonical_name: str
    active_ingredient: str
    category: str
    manufacturers: list[str]
    aliases: list[str]
    brands: list[str]
    symptoms: list[str]
    substitutes: list[str] = Field(default_factory=list)
    semantic_tags: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    match_reason: str


class MedicineResolveResponse(BaseModel):
    query: str
    normalized_query: str
    resolved_name: str | None
    confidence: float = Field(ge=0, le=1)
    matches: list[MedicineSearchResult]
