from backend.toolsets.simulation_read import read_simulation
from backend.toolsets.memory import (
    manage_consultant_memory,
    manage_consultant_playbook,
    manage_consulting_evidence,
    remember_consultant_fact,
    retrieve_consulting_context,
    retrieve_consulting_graph_context,
)
from backend.toolsets.frameworks import look_up_process_framework
from backend.toolsets.web import web_research
from backend.toolsets.workspace import get_workspace_overview


CONSULTING_TOOL_POLICY = """
Consulting agent tools.

The consulting agent owns general consultant memory, business context,
method, positioning, external research and top-level orchestration.
It must delegate Home, Clients, setup, Project, Process and Canvas operations
to the correct subgraph or macro agent instead of using broad generic tools.
""".strip()


consultant_memory_tools = [
    remember_consultant_fact,
    retrieve_consulting_context,
    retrieve_consulting_graph_context,
    # Il ciclo di vita completo: senza questo tool l'agente poteva solo *dire*
    # di aver dimenticato qualcosa. Cancellare e' una proposta + una conferma
    # legata al thread, mai un'affermazione.
    manage_consultant_memory,
    manage_consulting_evidence,
    manage_consultant_playbook,
]

# Quanti tool diretti ha il consulente: pochi, perche' scelga bene. 9 e non 8: il
# ciclo di vita della memoria e' entrato come UN facade (`manage_consultant_memory`);
# 10: la simulazione (S0) allo stesso modo (`read_simulation`). `delegate` (H1.3)
# si aggiunge in `build_agent` al posto di `prepare_delegation_payload`.
# 11: i framework di processo (APQC), chiesti da Sohayb il 24 dicembre 2026.
CONSULTANT_TOOL_BUDGET = 11

consultant_tools = [
    get_workspace_overview,
    *consultant_memory_tools,
    web_research,
    look_up_process_framework,
    # S0: la simulazione letta dalla chat, quattro viste in un solo tool.
    read_simulation,
]
