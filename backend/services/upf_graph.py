# backend/services/upf_graph.py
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
from typing import Literal
from backend.models.upf_models import UPFGenerationState
from backend.services.upf_service import (
    upf_node_1_extract_and_plan,
    upf_node_2_generate_upf,
    upf_node_3_review_upf,
    upf_node_4_fix_upf,
    upf_node_finish,
    upf_async_tool_node
)

# ---------------- UPF Workflow Graph ----------------
workflow = StateGraph(UPFGenerationState)

workflow.add_node("upf_node_1_extract_and_plan", upf_node_1_extract_and_plan)
workflow.add_node("upf_node_2_generate_upf", upf_node_2_generate_upf)
workflow.add_node("upf_node_3_review_upf", upf_node_3_review_upf)
workflow.add_node("upf_node_4_fix_upf", upf_node_4_fix_upf)
workflow.add_node("upf_finish", upf_node_finish)
workflow.add_node("upf_tools", upf_async_tool_node)

workflow.set_entry_point("upf_node_1_extract_and_plan")
workflow.add_edge("upf_node_1_extract_and_plan", "upf_node_2_generate_upf")
workflow.add_edge("upf_node_2_generate_upf", "upf_node_3_review_upf")

def upf_route_after_review(state: UPFGenerationState) -> Literal["upf_node_4_fix_upf", "upf_finish"]:
    if state.get("needs_fix"):
        return "upf_node_4_fix_upf"
    return "upf_finish"

workflow.add_conditional_edges("upf_node_3_review_upf", upf_route_after_review)
workflow.add_edge("upf_node_4_fix_upf", END)
workflow.add_edge("upf_finish", END)

memory = MemorySaver()
upf_app_graph = workflow.compile(
    interrupt_before=["upf_node_2_generate_upf"],
    interrupt_after=["upf_node_3_review_upf"],
    checkpointer=memory
)
