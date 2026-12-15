from backend.graphs.canvas_edit.tools import canvas_tools
from backend.graphs.consulting.tools import consultant_tools
from backend.graphs.main.tools import main_tools
from backend.graphs.process.tools import (
    get_process_semantic_context,
    get_process_workspace_brief,
    process_tools,
    retrieve_process_gap_context,
    retrieve_process_graph_context,
)
from backend.graphs.project.tools import (
    get_project_workspace_brief,
    project_tools,
    retrieve_cross_process_impact_context,
    retrieve_project_gap_context,
    retrieve_project_graph_context,
)
from backend.toolsets.bpmn import bpmn_review_tools
from backend.toolsets.memory import memory_tools
from backend.toolsets.process_sources import search_process_sources
from backend.toolsets.simulation_read import read_simulation
from backend.toolsets.simulation_experiment import EXPERIMENT_AGENT_CONTRACT, compare_scenario, run_experiment
from backend.toolsets.simulation_twin import TWIN_AGENT_CONTRACT, assess_twin
from backend.toolsets.web import web_research
from backend.toolsets.workspace import workspace_project_tools

tools_by_scope = {
    "main": main_tools,
    "consultant": consultant_tools,
    "project": project_tools,
    "process": process_tools,
    "canvas": canvas_tools,
}

# Gli specialisti a cui si delega (H1.3, `graphs/delegation.py`) leggono e basta:
# una scrittura in un altro scope si conferma nella chat di quello scope.
# L'Experiment Runner (S2) mette in coda simulazioni, ma solo di scenari salvati
# dal consulente, e non cambia scenari ne' parametri.
delegated_tools_by_scope = {
    "project": [
        get_project_workspace_brief,
        retrieve_project_graph_context,
        retrieve_project_gap_context,
        retrieve_cross_process_impact_context,
    ],
    "process": [
        get_process_workspace_brief,
        get_process_semantic_context,
        retrieve_process_graph_context,
        retrieve_process_gap_context,
        # Le parole delle fonti, anche senza grafo della conoscenza (P2).
        search_process_sources,
        read_simulation,
    ],
    # L'AS-IS Twin Agent (S1): lo scope di un processo, il mestiere del gemello.
    "twin": [
        get_process_workspace_brief,
        assess_twin,
        read_simulation,
    ],
    # L'Experiment Runner (S2): un'alternativa del workspace contro l'AS-IS, a seed accoppiati.
    "experiment": [
        get_process_workspace_brief,
        read_simulation,
        compare_scenario,
        run_experiment,
    ],
}
DELEGATED_CONTRACTS = {"twin": TWIN_AGENT_CONTRACT, "experiment": EXPERIMENT_AGENT_CONTRACT}

# A chi delega ogni agente di chat: il consulente a progetti e processi, il
# progetto ai suoi processi (lo scope controlla che siano suoi).
DELEGATION_TARGETS = {
    "consultant": ("project", "process", "twin", "experiment"),
    "project": ("process", "twin", "experiment"),
    "process": ("twin", "experiment"),
}

# Compatibility export for older code paths that still expect one flat tool list.
tools = [
    *workspace_project_tools,
    *bpmn_review_tools,
    *memory_tools,
    web_research,
]
