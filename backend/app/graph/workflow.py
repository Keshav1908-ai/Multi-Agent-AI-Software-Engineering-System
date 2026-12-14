"""Workflow graph definition.

    START -> planner -> developer -> (tester || reviewer) -> decide
    decide -> developer   (tests failed or review rejected, iterations remain)
    decide -> finalize    (approved, iteration limit reached, or fatal error)
    finalize -> END

The Tester and Reviewer run in parallel and the ``decide`` node waits for both
(a LangGraph join), so approval always requires passing tests *and* an approved
review. Agent failures route straight to ``finalize``.
"""

from __future__ import annotations

import platform

from langgraph.graph import END, START, StateGraph

from app.agents.developer import DeveloperAgent
from app.agents.planner import PlannerAgent
from app.agents.reviewer import ReviewerAgent
from app.agents.tester import TesterAgent
from app.config.settings import Settings
from app.execution.sandbox import Sandbox
from app.graph.nodes import Agents, WorkflowNodes
from app.graph.state import WorkflowState
from app.llm.factory import ProviderRegistry


def create_agents(settings: Settings, providers: ProviderRegistry, sandbox: Sandbox) -> Agents:
    common = dict(
        packages=settings.sandbox_available_packages,
        python_version=".".join(platform.python_version_tuple()[:2]),
        output_retries=settings.agent_output_retries,
    )
    return Agents(
        planner=PlannerAgent(providers, **common),
        developer=DeveloperAgent(providers, **common),
        tester=TesterAgent(providers, sandbox, **common),
        reviewer=ReviewerAgent(providers, output_retries=settings.agent_output_retries),
    )


def build_workflow(agents: Agents):
    nodes = WorkflowNodes(agents)
    graph = StateGraph(WorkflowState)

    graph.add_node("planner", nodes.planner)
    graph.add_node("developer", nodes.developer)
    graph.add_node("tester", nodes.tester)
    graph.add_node("reviewer", nodes.reviewer)
    graph.add_node("decide", nodes.decide)
    graph.add_node("finalize", nodes.finalize)

    graph.add_edge(START, "planner")
    graph.add_conditional_edges("planner", nodes.route_after_planner, ["developer", "finalize"])
    graph.add_conditional_edges(
        "developer", nodes.route_after_developer, ["tester", "reviewer", "finalize"]
    )
    graph.add_edge(["tester", "reviewer"], "decide")
    graph.add_conditional_edges("decide", nodes.route_after_decision, ["developer", "finalize"])
    graph.add_edge("finalize", END)
    return graph.compile()


def recursion_limit(max_iterations: int) -> int:
    # planner + finalize + (developer, tester, reviewer, decide) per iteration, plus slack.
    return 10 + 5 * (max_iterations + 1)
