from typing import Any, Literal
from pydantic import BaseModel, Field

class OperationRequest(BaseModel):
    version_id: str
    operation: Literal['remove_duplicates', 'fill_missing', 'remove_missing_rows', 'normalize_categories', 'convert_type', 'drop_empty_columns', 'remove_outliers', 'dismiss_issue']
    parameters: dict[str, Any] = Field(default_factory=dict)
    mode: Literal['preview', 'apply'] = 'preview'

class BatchFixRequest(BaseModel):
    version_id: str
    fixes: list[dict[str, Any]] = Field(default_factory=list)
    mode: Literal['preview', 'apply'] = 'preview'

class GotoRequest(BaseModel):
    version_id: str


class PageResponse(BaseModel):
    columns: list[str]
    rows: list[dict[str, Any]]
    total: int
    version_id: str
