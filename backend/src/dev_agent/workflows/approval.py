"""Derive the approval stage from persisted facts on each request."""

from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph

Stage = Literal["interview", "awaiting_approval", "implementation_ready"]


class ApprovalState(TypedDict):
    reviewable: bool
    approved: bool
    stage: Stage


def after_interview(state: ApprovalState) -> Literal["awaiting_approval", "__end__"]:
    return "awaiting_approval" if state["reviewable"] else END


def after_review(state: ApprovalState) -> Literal["implementation_ready", "__end__"]:
    return "implementation_ready" if state["approved"] else END


graph = StateGraph(ApprovalState)
graph.add_node("interview", lambda _: {"stage": "interview"})
graph.add_node("awaiting_approval", lambda _: {"stage": "awaiting_approval"})
graph.add_node("implementation_ready", lambda _: {"stage": "implementation_ready"})
graph.add_edge(START, "interview")
graph.add_conditional_edges("interview", after_interview)
graph.add_conditional_edges("awaiting_approval", after_review)
graph.add_edge("implementation_ready", END)
approval_workflow = graph.compile()


def stage(*, reviewable: bool, approved: bool) -> Stage:
    return approval_workflow.invoke({"reviewable": reviewable, "approved": approved})["stage"]
