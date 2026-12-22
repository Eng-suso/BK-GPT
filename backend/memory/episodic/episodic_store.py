"""L'archivio degli episodi (interviste, note, decisioni) e del loro testo grezzo.

Ogni episodio appartiene a uno spazio di lavoro (`tenant_id`). Lo garantiscono
due livelli indipendenti: le query di questo modulo filtrano sul tenant della
richiesta, e le policy RLS della migration 0045 nascondono comunque le righe
altrui a chi dimenticasse il filtro. Per questo l'unico accesso al database e'
`episodic_connection`: senza il tenant che imposta li', non si vede nessuna riga.
"""

import hashlib
import json
import re
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import ForeignKey, Index, String, Text, func, select
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    relationship,
    sessionmaker,
)

from backend.local_store import local_engine
from backend.memory import scope as canonical_scope
from backend.memory.models import EpisodeMemory, episode_memory_to_mem0_content
from backend.memory.semantic.semantic_store import (
    add_mem0_memory_with_id,
    mirror_episodic_to_canonical,
    search_consultant_memory,
)
from backend.security import get_current_tenant_id


DATA_DIR = Path("data") / "episodic"
SOURCES_DIR = DATA_DIR / "sources"


class Base(DeclarativeBase):
    pass


class Episode(Base):
    __tablename__ = "episodes"
    __table_args__ = (
        Index("idx_episodes_type_project_date", "episode_type", "project", "occurred_at"),
        Index("ix_episodes_project_process", "project", "process_id"),
        Index("ix_episodes_tenant_id", "tenant_id"),
    )

    episode_id: Mapped[str] = mapped_column(String, primary_key=True)
    # Lo spazio di lavoro proprietario. NULL solo per gli episodi anteriori alla
    # migration 0045 di cui non si e' potuto dimostrare il proprietario: sono in
    # quarantena, nessun tenant li vede. Le fonti lo ereditano dall'episodio.
    tenant_id: Mapped[str | None] = mapped_column(String)
    episode_type: Mapped[str] = mapped_column(String, nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    occurred_at: Mapped[str | None] = mapped_column(String)
    participants: Mapped[str] = mapped_column(Text, nullable=False)
    project: Mapped[str | None] = mapped_column(String)
    # L'appartenenza al processo e' una colonna, non piu' solo il tag
    # "process:<id>": un filtro testuale su un id fa match anche sui prefissi
    # (proc-1 dentro proc-10) e su qualunque testo che citi quella stringa.
    process_id: Mapped[str | None] = mapped_column(String)
    summary: Mapped[str | None] = mapped_column(Text)
    insights: Mapped[str] = mapped_column(Text, nullable=False)
    tags: Mapped[str] = mapped_column(Text, nullable=False)
    source_id: Mapped[str | None] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, nullable=False, default="active")
    archived_at: Mapped[str | None] = mapped_column(String)
    archive_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)

    sources: Mapped[list["EpisodeSource"]] = relationship(
        back_populates="episode",
        cascade="all, delete-orphan",
    )


class EpisodeSource(Base):
    __tablename__ = "sources"

    source_id: Mapped[str] = mapped_column(String, primary_key=True)
    episode_id: Mapped[str] = mapped_column(
        ForeignKey("episodes.episode_id", ondelete="CASCADE"),
        nullable=False,
    )
    source_type: Mapped[str] = mapped_column(String, nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    # `path` = cache su disco (compat); `content` = testo grezzo autoritativo,
    # cosi' l'host non dipende da data/episodic/sources/ per l'ispezione.
    path: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str | None] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(String, nullable=False)
    content_hash: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[str] = mapped_column(String, nullable=False)

    episode: Mapped[Episode] = relationship(back_populates="sources")


def build_engine():
    SOURCES_DIR.mkdir(parents=True, exist_ok=True)
    return local_engine()


engine = build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def episodic_connection():
    """Una transazione legata al tenant della richiesta: le policy RLS leggono quello.

    `set_config(..., true)` vale fino al commit, quindi il tenant non resta sulla
    connessione quando torna nel pool.
    """
    session = SessionLocal()

    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _is_mine():
    """La condizione di proprieta', in ogni query di questo modulo."""
    return Episode.tenant_id == get_current_tenant_id()


def _owned_episode(session: Session, episode_id: str) -> Episode | None:
    """L'episodio, se e' del tenant corrente. Quello di un altro "non esiste"."""
    return session.execute(
        select(Episode).where(Episode.episode_id == episode_id, _is_mine())
    ).scalar_one_or_none()


def normalize_list(value: str | list[str] | None) -> list[str]:
    if value is None:
        return []

    if isinstance(value, list):
        return [item.strip() for item in value if item.strip()]

    return [item.strip() for item in value.split(",") if item.strip()]


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.lower()).strip("-")
    return slug[:60] or "episode"


def _tenant_directory() -> Path:
    # Il tenant puo' contenere ":" (non valido in un percorso Windows): una sua
    # impronta separa le cartelle senza che due tenant possano coincidere.
    owner = hashlib.sha256(get_current_tenant_id().encode("utf-8")).hexdigest()[:16]
    return SOURCES_DIR / owner


def _own_file(path: str) -> Path | None:
    """Il file di una fonte, se sta nella cartella di questo spazio di lavoro (SEC-28).

    Il percorso arriva dal database: leggerlo o cancellarlo cosi' com'e' vorrebbe
    dire fidarsi di quella riga per qualunque file del server. `resolve` segue anche
    i collegamenti simbolici.
    """
    resolved = Path(path).resolve()
    return resolved if resolved.is_relative_to(_tenant_directory().resolve()) else None


def source_directory(episode_type: str) -> Path:
    directory = _tenant_directory() / f"{slugify(episode_type)}s"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _file_date(occurred_at: str | None) -> str:
    """Il giorno per il nome del file. `occurred_at` lo scrive l'agente: se non e' una data,
    vale oggi. Mai il testo cosi' com'e': con `../` uscirebbe dalla cartella (SEC-28)."""
    try:
        return date.fromisoformat((occurred_at or "").strip()[:10]).isoformat()
    except ValueError:
        return utc_now()[:10]


def save_raw_source(
    episode_id: str,
    episode_type: str,
    title: str,
    raw_content: str,
    occurred_at: str | None,
) -> dict:
    source_id = str(uuid4())
    filename = f"{_file_date(occurred_at)}_{slugify(title)}_{source_id[:8]}.md"
    path = source_directory(episode_type) / filename
    normalized_content = raw_content.strip()

    # cache su disco best-effort (comoda per ispezione manuale); il testo
    # autoritativo va comunque nel DB (`content`).
    try:
        path.write_text(normalized_content, encoding="utf-8")
    except OSError:
        pass

    return {
        "source_id": source_id,
        "episode_id": episode_id,
        "source_type": episode_type,
        "title": title,
        "path": str(path),
        "content": normalized_content,
        "origin": "chat",
        "content_hash": hashlib.sha256(
            normalized_content.encode("utf-8")
        ).hexdigest(),
        "created_at": utc_now(),
    }


def build_mem0_episode_content(episode: dict, source: dict) -> str:
    memory = EpisodeMemory(
        episode_type=episode["episode_type"],
        title=episode["title"],
        raw_content="indexed separately in local source custody",
        summary=episode.get("summary") or "",
        insights=json.loads(episode["insights"] or "[]"),
        participants=json.loads(episode["participants"] or "[]"),
        project=episode.get("project"),
        tags=json.loads(episode["tags"] or "[]"),
        occurred_at=episode.get("occurred_at"),
    )
    return episode_memory_to_mem0_content(
        memory=memory,
        episode_id=episode["episode_id"],
        source_id=source["source_id"],
        source_path=source["path"],
    )


def save_structured_episode_memory(memory: EpisodeMemory) -> str:
    return save_episode_memory(
        episode_type=memory.episode_type,
        title=memory.title,
        raw_content=memory.raw_content,
        summary=memory.summary,
        insights=memory.insights,
        participants=memory.participants,
        project=memory.project,
        tags=memory.tags,
        occurred_at=memory.occurred_at,
    )


def save_episode_memory(
    episode_type: str,
    title: str,
    raw_content: str,
    summary: str = "",
    insights: str | list[str] | None = None,
    participants: str | list[str] | None = None,
    project: str | None = None,
    tags: str | list[str] | None = None,
    occurred_at: str | None = None,
    process_id: str | None = None,
) -> str:
    normalized_raw_content = raw_content.strip()

    if not normalized_raw_content:
        return "Non posso salvare l'episodio: raw_content mancante."

    # G3: `project` arriva da un argomento del tool (LLM). Dentro un agent run
    # vincolato deve combaciare con lo scope autorizzato del thread. No-op fuori.
    if project:
        from backend.agents.scope_guard import assert_project_in_scope

        assert_project_in_scope(project)

    episode_id = str(uuid4())
    now = utc_now()
    kind = episode_type.strip() or "note"
    heading = title.strip() or "Episodio senza titolo"
    gist = summary.strip()
    episode = {
        "episode_id": episode_id,
        "episode_type": kind,
        "title": heading,
        "occurred_at": occurred_at.strip() if occurred_at else None,
        "participants": json.dumps(normalize_list(participants), ensure_ascii=False),
        "project": project.strip() if project else None,
        "process_id": process_id.strip() if process_id else None,
        "summary": gist,
        "insights": json.dumps(normalize_list(insights), ensure_ascii=False),
        "tags": json.dumps(normalize_list(tags), ensure_ascii=False),
        "status": "active",
        "archived_at": None,
        "archive_reason": None,
        "created_at": now,
        "updated_at": now,
    }
    source = save_raw_source(
        episode_id=episode_id,
        episode_type=kind,
        title=heading,
        raw_content=normalized_raw_content,
        occurred_at=episode["occurred_at"],
    )
    episode["source_id"] = source["source_id"]

    with episodic_connection() as session:
        session.add(
            Episode(
                episode_id=episode["episode_id"],
                tenant_id=get_current_tenant_id(),
                episode_type=episode["episode_type"],
                title=episode["title"],
                occurred_at=episode["occurred_at"],
                participants=episode["participants"],
                project=episode["project"],
                process_id=episode["process_id"],
                summary=episode["summary"],
                insights=episode["insights"],
                tags=episode["tags"],
                source_id=episode["source_id"],
                status=episode["status"],
                archived_at=episode["archived_at"],
                archive_reason=episode["archive_reason"],
                created_at=episode["created_at"],
                updated_at=episode["updated_at"],
            )
        )
        session.add(
            EpisodeSource(
                source_id=source["source_id"],
                episode_id=source["episode_id"],
                source_type=source["source_type"],
                title=source["title"],
                path=source["path"],
                content=source.get("content"),
                origin=source["origin"],
                content_hash=source["content_hash"],
                created_at=source["created_at"],
            )
        )

    # Un episodio appartiene a un progetto -> a un cliente: memoria
    # client-scoped (INV-13). Best-effort: senza canonical resta consultant-level.
    client_id = canonical_project_id = None
    if episode["project"]:
        try:
            resolved = canonical_scope.resolve(episode["project"])
            client_id, canonical_project_id = resolved.client_id, resolved.project_id
        except Exception:  # noqa: BLE001
            client_id = canonical_project_id = None

    # Il progetto viaggia nei metadata Mem0: senza, un episodio di un incarico
    # tornava nel recall di qualunque altro incarico dello stesso cliente.
    mem0_result, mem0_id = add_mem0_memory_with_id(
        build_mem0_episode_content(episode, source),
        client_id=client_id,
        project_id=canonical_project_id,
        process_id=episode["process_id"],
    )
    mirror_episodic_to_canonical(
        episode_id=episode_id,
        episode_type=kind,
        title=heading,
        summary=gist or heading,
        mem0_id=mem0_id,
        client_id=client_id,
        project_id=canonical_project_id,
    )

    return (
        f"Episodio salvato: {episode['title']} "
        f"[episode_id: {episode_id}] [source_id: {source['source_id']}]. "
        f"{mem0_result}"
    )


def _others(episode_id: str, *conditions) -> list[dict]:
    statement = (
        select(Episode, EpisodeSource)
        .join(EpisodeSource, EpisodeSource.source_id == Episode.source_id)
        .where(_is_mine(), Episode.episode_id != episode_id, *conditions)
    )
    with episodic_connection() as session:
        return [episode_to_dict(episode, source) for episode, source in session.execute(statement)]


def others_with_same_text(episode: dict) -> list[dict]:
    """Gli altri episodi con lo stesso testo: dicono se nel grafo serve ancora."""
    return _others(episode["episode_id"], EpisodeSource.content_hash == episode["content_hash"])


def others_with_same_name(episode: dict) -> list[dict]:
    """Gli altri episodi che condividono la voce Fonti: stesso titolo, progetto e processo."""
    return _others(
        episode["episode_id"],
        Episode.project == episode["project"],
        Episode.process_id == episode["process_id"],
        func.lower(EpisodeSource.title) == episode["source_title"].lower(),
    )


def local_episode_matches(
    query: str,
    episode_type: str | None = None,
    project: str | None = None,
    limit: int = 5,
    include_archived: bool = False,
    process_id: str | None = None,
) -> list[dict]:
    statement = (
        select(Episode, EpisodeSource)
        .join(EpisodeSource, EpisodeSource.source_id == Episode.source_id, isouter=True)
        .where(_is_mine())
        .order_by(func.coalesce(Episode.occurred_at, Episode.created_at).desc())
        .limit(max(limit * 10, 20))
    )

    if episode_type:
        statement = statement.where(Episode.episode_type == episode_type)

    if project:
        statement = statement.where(Episode.project == project)

    if process_id:
        statement = statement.where(_belongs_to_process(process_id))

    if not include_archived:
        statement = statement.where(Episode.status == "active")

    matches = []

    with episodic_connection() as session:
        rows = session.execute(statement).all()

    for episode, source in rows:
        match = episode_to_dict(episode, source)

        if episode_matches_query(match, query, read_source_text(source)):
            matches.append(match)

        if len(matches) >= limit:
            break

    return matches


def episode_to_dict(episode: Episode, source: EpisodeSource | None) -> dict:
    # NB: niente `content` qui — puo' essere un transcript intero. Il testo
    # grezzo si prende con `read_source_text(source)` solo quando serve.
    return {
        "episode_id": episode.episode_id,
        "episode_type": episode.episode_type,
        "title": episode.title,
        "occurred_at": episode.occurred_at,
        "participants": episode.participants,
        "project": episode.project,
        "process_id": episode.process_id,
        "summary": episode.summary,
        "insights": episode.insights,
        "tags": episode.tags,
        "status": episode.status,
        "archived_at": episode.archived_at,
        "archive_reason": episode.archive_reason,
        "source_id": source.source_id if source else episode.source_id,
        # Il titolo dato al salvataggio: `update_episode_metadata` non lo cambia.
        "source_title": source.title if source else "",
        "path": source.path if source else "",
        "content_hash": source.content_hash if source else "",
        "created_at": episode.created_at,
        "updated_at": episode.updated_at,
    }


def read_source_text(source: "EpisodeSource | dict | None") -> str:
    """Testo grezzo dell'episodio: prima dal DB (`content`), poi cache su disco."""
    if source is None:
        return ""
    content = source.get("content") if isinstance(source, dict) else source.content
    if content:
        return content
    path = source.get("path") if isinstance(source, dict) else source.path
    if not path:
        return ""
    try:
        own = _own_file(path)
        return own.read_text(encoding="utf-8") if own else ""
    except OSError:
        return ""


def episode_matches_query(match: dict, query: str, source_text: str = "") -> bool:
    terms = [term.strip().lower() for term in query.split() if term.strip()]

    if not terms:
        return True

    haystack = " ".join(
        [
            match.get("title") or "",
            match.get("episode_type") or "",
            match.get("project") or "",
            match.get("summary") or "",
            match.get("insights") or "",
            match.get("tags") or "",
            match.get("participants") or "",
            source_text,
        ]
    ).lower()

    return all(term in haystack for term in terms)


def format_local_episode_matches(matches: list[dict]) -> str:
    if not matches:
        return "REGISTRO EPISODICO LOCALE: nessun episodio rilevante trovato."

    formatted = []

    for match in matches:
        insights = json.loads(match["insights"] or "[]")
        tags = json.loads(match["tags"] or "[]")
        participants = json.loads(match["participants"] or "[]")
        formatted.append(
            " | ".join(
                [
                    f"[episode_id: {match['episode_id']}]",
                    f"[source_id: {match['source_id']}]",
                    f"type: {match['episode_type']}",
                    f"title: {match['title']}",
                    f"date: {match['occurred_at'] or 'unknown'}",
                    f"participants: {', '.join(participants) or 'unknown'}",
                    f"project: {match['project'] or 'none'}",
                    f"status: {match.get('status') or 'active'}",
                    f"tags: {', '.join(tags) or 'none'}",
                    f"summary: {match['summary'] or 'none'}",
                    f"insights: {'; '.join(insights) or 'none'}",
                    f"source_path: {match['path']}",
                ]
            )
        )

    return "REGISTRO EPISODICO LOCALE RECUPERATO.\n" + "\n".join(formatted)


def search_episode_memory(
    query: str,
    episode_type: str | None = None,
    project: str | None = None,
    limit: int = 5,
    include_archived: bool = False,
    process_id: str | None = None,
) -> str:
    category = f"episodic:{episode_type}" if episode_type else "episodic"
    client_id = canonical_project_id = None
    if project:
        client_id = canonical_scope.resolve_client_id(project)
        try:
            canonical_project_id = canonical_scope.resolve(project).project_id
        except Exception:  # noqa: BLE001 — recall degrada a scope cliente
            canonical_project_id = None
    mem0_result = search_consultant_memory(
        query=query,
        category=category,
        client_id=client_id,
        project_id=canonical_project_id,
    )
    local_result = format_local_episode_matches(
        local_episode_matches(
            query=query,
            episode_type=episode_type,
            project=project,
            limit=limit,
            include_archived=include_archived,
            process_id=process_id,
        )
    )

    return (
        "MEMORIA EPISODICA RECUPERATA.\n"
        "Usa questi episodi come evidenza contestuale, mantenendo data, fonte e "
        "source_id quando servono. Non confonderli con preferenze stabili o "
        "profilo canonico.\n\n"
        f"{mem0_result}\n\n{local_result}"
    )


def save_interview_memory(
    title: str,
    raw_content: str,
    summary: str = "",
    insights: str | list[str] | None = None,
    participants: str | list[str] | None = None,
    project: str | None = None,
    tags: str | list[str] | None = None,
    occurred_at: str | None = None,
) -> str:
    return save_episode_memory(
        episode_type="interview",
        title=title,
        raw_content=raw_content,
        summary=summary,
        insights=insights,
        participants=participants,
        project=project,
        tags=tags,
        occurred_at=occurred_at,
    )


def search_interview_memory(
    query: str,
    project: str | None = None,
    limit: int = 5,
    include_archived: bool = False,
) -> str:
    return search_episode_memory(
        query=query,
        episode_type="interview",
        project=project,
        limit=limit,
        include_archived=include_archived,
    )


def _episode_statement(episode_id: str | None = None, source_id: str | None = None):
    statement = select(Episode, EpisodeSource).join(
        EpisodeSource,
        EpisodeSource.source_id == Episode.source_id,
        isouter=True,
    ).where(_is_mine())
    if episode_id:
        return statement.where(Episode.episode_id == episode_id)
    if source_id:
        return statement.where(EpisodeSource.source_id == source_id)
    return statement.where(Episode.episode_id == "")


def get_episode_memory(
    episode_id: str | None = None,
    source_id: str | None = None,
    include_source_text: bool = False,
) -> dict | None:
    with episodic_connection() as session:
        row = session.execute(_episode_statement(episode_id, source_id)).first()

    if not row:
        return None

    episode, source = row
    result = episode_to_dict(episode, source)
    if include_source_text:
        result["source_text"] = read_source_text(source)
    return result


def list_episode_memory(
    *,
    project: str | None = None,
    process_id: str | None = None,
    episode_type: str | None = None,
    query: str = "",
    status: str = "active",
    limit: int = 20,
) -> list[dict]:
    """Gli episodi di un progetto (e, se richiesto, di un suo processo).

    `process_id` e' una condizione SQL, non un termine di ricerca: l'elenco
    delle interviste di un processo non puo' dipendere da come e' scritta la
    query. Il filtro testuale `query` resta un di piu' sopra allo scope.
    """
    statement = (
        select(Episode, EpisodeSource)
        .join(EpisodeSource, EpisodeSource.source_id == Episode.source_id, isouter=True)
        .where(_is_mine())
        .order_by(func.coalesce(Episode.occurred_at, Episode.created_at).desc())
    )
    if project:
        statement = statement.where(Episode.project == project)
    if process_id:
        statement = statement.where(_belongs_to_process(process_id))
    if episode_type:
        statement = statement.where(Episode.episode_type == episode_type)
    if status != "any":
        statement = statement.where(Episode.status == status)
    if not query:
        # Senza filtro testuale il LIMIT lo fa il database. Con il filtro no:
        # tagliare prima di filtrare faceva sparire le evidenze piu' vecchie
        # del processo, ed e' il motivo per cui la stessa chat rispondeva prima
        # "c'e' solo il Perimetro" e un attimo dopo elencava tre interviste.
        statement = statement.limit(max(min(limit, 100), 1))

    with episodic_connection() as session:
        rows = session.execute(statement).all()

    matches = []
    for episode, source in rows:
        item = episode_to_dict(episode, source)
        if query and not episode_matches_query(item, query):
            continue
        matches.append(item)
        if len(matches) >= limit:
            break
    return matches


def _belongs_to_process(process_id: str):
    """Condizione di appartenenza al processo, colonna o tag storico.

    Gli episodi salvati prima della migration 0007 hanno solo il tag; il
    confronto sul tag e' esatto sull'elemento JSON, non una `LIKE` sul prefisso.
    """
    normalized = str(process_id).strip()
    return (Episode.process_id == normalized) | (
        (Episode.process_id.is_(None))
        & (Episode.tags.like(f'%"process:{normalized}"%'))
    )


def update_episode_metadata(
    episode_id: str,
    *,
    title: str | None = None,
    summary: str | None = None,
    insights: list[str] | str | None = None,
    participants: list[str] | str | None = None,
    project: str | None = None,
    tags: list[str] | str | None = None,
    occurred_at: str | None = None,
    process_id: str | None = None,
) -> dict:
    normalized_episode_id = episode_id.strip()
    if not normalized_episode_id:
        return {"status": "error", "message": "episode_id mancante."}

    with episodic_connection() as session:
        episode = _owned_episode(session, normalized_episode_id)
        if episode is None:
            return {"status": "not_found", "message": f"Episodio non trovato: {normalized_episode_id}"}

        if title is not None:
            episode.title = title.strip() or episode.title
        if summary is not None:
            episode.summary = summary.strip()
        if insights is not None:
            episode.insights = json.dumps(normalize_list(insights), ensure_ascii=False)
        if participants is not None:
            episode.participants = json.dumps(normalize_list(participants), ensure_ascii=False)
        if project is not None:
            episode.project = project.strip() or None
        if process_id is not None:
            episode.process_id = process_id.strip() or None
        if tags is not None:
            episode.tags = json.dumps(normalize_list(tags), ensure_ascii=False)
        if occurred_at is not None:
            episode.occurred_at = occurred_at.strip() or None
        episode.updated_at = utc_now()

    return {
        "status": "updated",
        "episode_id": normalized_episode_id,
        "message": f"Metadati episodio aggiornati: {normalized_episode_id}",
    }


def archive_episode_memory(episode_id: str, reason: str = "") -> dict:
    normalized_episode_id = episode_id.strip()
    if not normalized_episode_id:
        return {"status": "error", "message": "episode_id mancante."}

    now = utc_now()
    with episodic_connection() as session:
        episode = _owned_episode(session, normalized_episode_id)
        if episode is None:
            return {"status": "not_found", "message": f"Episodio non trovato: {normalized_episode_id}"}
        episode.status = "archived"
        episode.archived_at = now
        episode.archive_reason = reason.strip()
        episode.updated_at = now

    return {
        "status": "archived",
        "episode_id": normalized_episode_id,
        "archived_at": now,
        "message": f"Episodio archiviato: {normalized_episode_id}",
    }


def restore_episode_memory(episode_id: str) -> dict:
    normalized_episode_id = episode_id.strip()
    if not normalized_episode_id:
        return {"status": "error", "message": "episode_id mancante."}

    now = utc_now()
    with episodic_connection() as session:
        episode = _owned_episode(session, normalized_episode_id)
        if episode is None:
            return {"status": "not_found", "message": f"Episodio non trovato: {normalized_episode_id}"}
        episode.status = "active"
        episode.archived_at = None
        episode.archive_reason = None
        episode.updated_at = now

    return {
        "status": "restored",
        "episode_id": normalized_episode_id,
        "message": f"Episodio ripristinato: {normalized_episode_id}",
    }


def delete_episode_memory(episode_id: str) -> dict:
    """Elimina un episodio, le sue fonti e i file grezzi. Non si torna indietro.

    Nessun tool dell'agente la chiama: chi conferma e' una persona
    (`backend.memory.person_confirmed`) o la cancellazione del suo contenitore.
    """
    normalized_episode_id = episode_id.strip()
    if not normalized_episode_id:
        return {"status": "error", "message": "episode_id mancante."}

    source_paths = []
    with episodic_connection() as session:
        episode = _owned_episode(session, normalized_episode_id)
        if episode is None:
            return {"status": "not_found", "message": f"Episodio non trovato: {normalized_episode_id}"}
        source_paths = [source.path for source in episode.sources if source.path]
        session.delete(episode)

    deleted_paths = []
    skipped_paths = []
    for source_path in source_paths:
        try:
            resolved = _own_file(source_path)
            if resolved is None:
                skipped_paths.append(source_path)
                continue
            if resolved.exists():
                resolved.unlink()
                deleted_paths.append(str(resolved))
        except OSError:
            skipped_paths.append(source_path)

    return {
        "status": "deleted",
        "episode_id": normalized_episode_id,
        "deleted_raw_source_paths": deleted_paths,
        "skipped_raw_source_paths": skipped_paths,
        "message": f"Episodio eliminato: {normalized_episode_id}",
    }
