from pydantic import BaseModel
from typing import Literal, Optional, TypedDict, List, Annotated
import operator
from uuid import UUID

class UPFGenerationState(TypedDict):
    messages: Annotated[List, operator.add]
    image_source: str
    extracted_text: str
    summary: str
    rag_context: str
    generated_upf: str
    issues: str
    needs_fix: bool
    current_stage: str
    model_name: str
    selected_version: str
    fix_choice: str
    timings: dict
    run_status: str  # Supports "version_select", "fix_decide", "issues_found", "finished", "restarted", "fixing"
    progress_log: Annotated[List[str], operator.add]
    thread_id: str
    conversation_id: UUID
    query: str

class StartRequest(BaseModel):
    image_source: str
    model_name: Optional[str] = None
    conversation_id: UUID
    query: Optional[str] = None

class ResumeRequest(BaseModel):
    thread_id: str
    selected_version: Optional[str] = None
    fix_choice: Optional[Literal["fix", "skip"]] = None
    conversation_id: UUID

class GraphResponse(BaseModel):
    thread_id: str
    run_status: Literal["version_select", "fix_decide", "issues_found", "finished", "restarted", "fixing"]
    extracted_text: Optional[str] = None
    summary: Optional[str] = None
    generated_upf: Optional[str] = None
    issues: Optional[str] = None
    timings: Optional[dict] = None
    progress_log: Optional[List[str]] = None
    current_stage: Optional[str] = None