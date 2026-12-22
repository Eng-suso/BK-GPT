import json
import logging
from contextlib import contextmanager
from datetime import datetime, timezone

from sqlalchemy import ColumnElement, ForeignKey, String, Text, and_, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from backend.agent_checkpoint import (
    agent_checkpoint_thread_id,
    conversation_keys,
    delete_checkpoints,
)
from backend.local_store import across_tenants, local_engine
from backend.search_text import like_patterns, search_terms, snippet
from backend.security import get_current_tenant_id
from backend.services.thread_lock import lock_until_commit

logger = logging.getLogger(__name__)


class ChatSessionNotAvailable(ValueError):
    """La conversazione esiste, ma in un altro spazio di lavoro: per chi chiede non c'e'."""


class ChatSessionBusy(RuntimeError):
    """Un agente sta rispondendo nella conversazione: ora non si puo' cancellare."""


class Base(DeclarativeBase):
    pass


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    thread_id: Mapped[str] = mapped_column(String, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String, nullable=False, default="local", index=True)
    title: Mapped[str] = mapped_column(String, nullable=False)
    model_name: Mapped[str | None] = mapped_column(String)
    scope_type: Mapped[str | None] = mapped_column(String, index=True)
    project_id: Mapped[str | None] = mapped_column(String, index=True)
    process_id: Mapped[str | None] = mapped_column(String, index=True)
    bpmn_model_id: Mapped[str | None] = mapped_column(String, index=True)
    scope_key: Mapped[str | None] = mapped_column(String, index=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)

    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="ChatMessage.id",
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String, nullable=False, default="local", index=True)
    thread_id: Mapped[str] = mapped_column(
        ForeignKey("chat_sessions.thread_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[str] = mapped_column(String, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    # Cosa e' partito con il messaggio: tipo, id, etichetta. Il contenuto resta
    # nella fonte; qui quanto basta per mostrarlo nella conversazione.
    attachments_json: Mapped[str | None] = mapped_column(Text)

    session: Mapped[ChatSession] = relationship(back_populates="messages")


def build_engine():
    return local_engine()


engine = build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def chat_connection():
    session = SessionLocal()

    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def normalize_scope_fields(
    scope_type: str | None = None,
    project_id: str | None = None,
    process_id: str | None = None,
    bpmn_model_id: str | None = None,
    scope_key: str | None = None,
) -> dict:
    normalized_scope_type = scope_type or "consultant"
    normalized_scope_key = scope_key or "consultant"

    return {
        "scope_type": normalized_scope_type,
        "project_id": project_id,
        "process_id": process_id,
        "bpmn_model_id": bpmn_model_id,
        "scope_key": normalized_scope_key,
    }


def create_chat_session(
    thread_id: str,
    model_name: str | None,
    title: str = "Nuova chat",
    scope_type: str | None = None,
    project_id: str | None = None,
    process_id: str | None = None,
    bpmn_model_id: str | None = None,
    scope_key: str | None = None,
) -> dict:
    now = utc_now()
    tenant_id = get_current_tenant_id()
    scope_fields = normalize_scope_fields(
        scope_type=scope_type,
        project_id=project_id,
        process_id=process_id,
        bpmn_model_id=bpmn_model_id,
        scope_key=scope_key,
    )

    with chat_connection() as session:
        # L'id lo sceglie il browser: puo' essere gia' di un altro, e il database lo nasconde.
        with across_tenants(session):
            owner = session.scalar(
                select(ChatSession.tenant_id).where(ChatSession.thread_id == thread_id)
            )
        if owner is not None and owner != tenant_id:
            raise ChatSessionNotAvailable("Sessione non disponibile per il tenant corrente.")

        if owner is None:
            session.add(
                ChatSession(
                    thread_id=thread_id,
                    tenant_id=tenant_id,
                    title=title,
                    model_name=model_name,
                    **scope_fields,
                    created_at=now,
                    updated_at=now,
                )
            )

    return get_chat_session(thread_id) or {
        "thread_id": thread_id,
        "title": title,
        "model_name": model_name,
        **scope_fields,
        "created_at": now,
        "updated_at": now,
        "messages": [],
    }


def agent_conversation_keys(thread_id: str) -> list[str]:
    """Le chiavi con cui l'agente conosce una conversazione del tenant corrente.

    Raises:
        ChatSessionNotAvailable: La conversazione non c'e', o e' di un altro.
    """
    with chat_connection() as session:
        chat_session = session.get(ChatSession, thread_id)
        if chat_session is None or chat_session.tenant_id != get_current_tenant_id():
            raise ChatSessionNotAvailable("Sessione non disponibile per il tenant corrente.")
        own_key = agent_checkpoint_thread_id(thread_id, chat_session.scope_key)
        return sorted({own_key, *conversation_keys(session, thread_id)})


def list_chat_sessions(limit: int = 50, scope_key: str | None = None) -> list[dict]:
    tenant_id = get_current_tenant_id()
    statement = (
        select(
            ChatSession.thread_id,
            ChatSession.tenant_id,
            ChatSession.title,
            ChatSession.model_name,
            ChatSession.scope_type,
            ChatSession.project_id,
            ChatSession.process_id,
            ChatSession.bpmn_model_id,
            ChatSession.scope_key,
            ChatSession.created_at,
            ChatSession.updated_at,
            func.count(ChatMessage.id).label("message_count"),
        )
        .outerjoin(ChatMessage, ChatMessage.thread_id == ChatSession.thread_id)
        .group_by(ChatSession.thread_id)
        .order_by(ChatSession.updated_at.desc())
        .limit(limit)
    )
    statement = statement.where(ChatSession.tenant_id == tenant_id)

    if scope_key:
        statement = statement.where(ChatSession.scope_key == scope_key)

    with chat_connection() as session:
        rows = session.execute(statement).mappings().all()

    return [dict(row) for row in rows]


def search_chat_sessions(
    query: str,
    *,
    scope_key: str | None = None,
    limit: int = 30,
    message_scan_limit: int = 400,
) -> list[dict]:
    """Cerca fra le conversazioni del tenant, per titolo e per testo scambiato.

    Tutte le parole devono comparire nello stesso messaggio (o nello stesso
    titolo): cercare "ordine fornitore" deve trovare "l'ordine al fornitore",
    che una sottostringa secca non troverebbe, senza pero' restituire ogni
    conversazione che nomina un ordine qualunque.

    Args:
        query: Il testo cercato, non affidabile; vuoto significa nessun risultato.
        scope_key: Limita la ricerca alla superficie da cui e' partita (il
            processo aperto, il progetto, il consulente). ``None`` cerca ovunque.
        limit: Quante conversazioni restituire al massimo.
        message_scan_limit: Quanti messaggi corrispondenti leggere prima di
            fermarsi. Il conteggio delle occorrenze si ferma li' con loro: e' un
            "quanto ne parla", non un totale contrattuale.

    Returns:
        Le conversazioni trovate, dalla piu' recente, ognuna col riassunto di
        lista piu' `snippet`, `snippet_role` e `match_count`.
    """
    terms = search_terms(query)
    if not terms:
        return []

    tenant_id = get_current_tenant_id()
    patterns = like_patterns(terms)

    def _scoped(statement):
        statement = statement.where(ChatSession.tenant_id == tenant_id)
        return statement.where(ChatSession.scope_key == scope_key) if scope_key else statement

    with chat_connection() as session:
        message_statement = _scoped(
            select(ChatMessage.thread_id, ChatMessage.role, ChatMessage.content)
            .join(ChatSession, ChatSession.thread_id == ChatMessage.thread_id)
            .where(ChatMessage.tenant_id == tenant_id)
            .where(
                and_(
                    *(
                        func.lower(ChatMessage.content).like(pattern, escape="\\")
                        for pattern in patterns
                    )
                )
            )
            .order_by(ChatSession.updated_at.desc(), ChatMessage.id.asc())
            .limit(message_scan_limit)
        )

        hits: dict[str, dict] = {}
        for thread_id, role, content in session.execute(message_statement).all():
            hit = hits.setdefault(
                thread_id, {"match_count": 0, "snippet": "", "snippet_role": None}
            )
            hit["match_count"] += 1
            if not hit["snippet"]:
                hit["snippet"] = snippet(content, terms)
                hit["snippet_role"] = role

        # Una conversazione il cui titolo corrisponde e' un risultato anche se il
        # testo non ripete quelle parole: e' il caso di chi ha rinominato la chat
        # per ritrovarla.
        title_statement = _scoped(
            select(ChatSession.thread_id).where(
                and_(
                    *(
                        func.lower(ChatSession.title).like(pattern, escape="\\")
                        for pattern in patterns
                    )
                )
            )
        )
        for (thread_id,) in session.execute(title_statement).all():
            hits.setdefault(thread_id, {"match_count": 0, "snippet": "", "snippet_role": None})

        if not hits:
            return []

        summary_statement = (
            select(
                ChatSession.thread_id,
                ChatSession.tenant_id,
                ChatSession.title,
                ChatSession.model_name,
                ChatSession.scope_type,
                ChatSession.project_id,
                ChatSession.process_id,
                ChatSession.bpmn_model_id,
                ChatSession.scope_key,
                ChatSession.created_at,
                ChatSession.updated_at,
                func.count(ChatMessage.id).label("message_count"),
            )
            .outerjoin(ChatMessage, ChatMessage.thread_id == ChatSession.thread_id)
            .where(ChatSession.thread_id.in_(list(hits)))
            .where(ChatSession.tenant_id == tenant_id)
            .group_by(ChatSession.thread_id)
            .order_by(ChatSession.updated_at.desc())
            .limit(limit)
        )
        rows = session.execute(summary_statement).mappings().all()

    return [{**dict(row), **hits[row["thread_id"]]} for row in rows]


def get_chat_session(thread_id: str) -> dict | None:
    tenant_id = get_current_tenant_id()
    with chat_connection() as db_session:
        chat_session = db_session.get(ChatSession, thread_id)

        if chat_session is None or chat_session.tenant_id != tenant_id:
            return None

        messages = db_session.execute(
            select(ChatMessage)
            .where(ChatMessage.thread_id == thread_id)
            .where(ChatMessage.tenant_id == tenant_id)
            .order_by(ChatMessage.id.asc())
        ).scalars().all()

        return {
            "thread_id": chat_session.thread_id,
            "tenant_id": chat_session.tenant_id,
            "title": chat_session.title,
            "model_name": chat_session.model_name,
            "scope_type": chat_session.scope_type or "consultant",
            "project_id": chat_session.project_id,
            "process_id": chat_session.process_id,
            "bpmn_model_id": chat_session.bpmn_model_id,
            "scope_key": chat_session.scope_key or "consultant",
            "created_at": chat_session.created_at,
            "updated_at": chat_session.updated_at,
            "messages": [message_to_dict(message) for message in messages],
        }


def append_chat_message(
    thread_id: str,
    role: str,
    content: str,
    model_name: str | None = None,
    scope_type: str | None = None,
    project_id: str | None = None,
    process_id: str | None = None,
    bpmn_model_id: str | None = None,
    scope_key: str | None = None,
    attachments: list[dict] | None = None,
) -> None:
    now = utc_now()
    tenant_id = get_current_tenant_id()
    normalized_content = content.strip()
    scope_fields = normalize_scope_fields(
        scope_type=scope_type,
        project_id=project_id,
        process_id=process_id,
        bpmn_model_id=bpmn_model_id,
        scope_key=scope_key,
    )

    if not normalized_content:
        return

    with chat_connection() as session:
        chat_session = session.get(ChatSession, thread_id)

        if chat_session is not None and chat_session.tenant_id != tenant_id:
            raise ChatSessionNotAvailable("Sessione non disponibile per il tenant corrente.")

        if chat_session is None and role == "assistant":
            # Cancellata mentre l'agente finiva: la risposta non la fa rinascere.
            logger.info("risposta non salvata: la conversazione %s non c'e' piu'", thread_id)
            return

        if chat_session is None:
            chat_session = ChatSession(
                thread_id=thread_id,
                tenant_id=tenant_id,
                title=title_from_message(normalized_content),
                model_name=model_name,
                **scope_fields,
                created_at=now,
                updated_at=now,
            )
            session.add(chat_session)

        session.add(
            ChatMessage(
                thread_id=thread_id,
                tenant_id=tenant_id,
                role=role,
                content=normalized_content,
                created_at=now,
                attachments_json=_attachments_json(attachments),
            )
        )

        if role == "user":
            if chat_session.title == "Nuova chat":
                chat_session.title = title_from_message(normalized_content)

            if chat_session.model_name is None:
                chat_session.model_name = model_name

            chat_session.updated_at = now
        else:
            chat_session.updated_at = now


def _attachments_json(attachments: list[dict] | None) -> str | None:
    shown = [
        {"kind": str(item.get("kind")), "id": str(item.get("id")), "label": str(item.get("label", ""))}
        for item in attachments or []
        if item.get("kind") and item.get("id")
    ]
    return json.dumps(shown, ensure_ascii=False) if shown else None


def message_to_dict(message: ChatMessage) -> dict:
    try:
        attachments = json.loads(message.attachments_json or "[]")
    except ValueError:
        attachments = []
    return {
        "id": message.id,
        "role": message.role,
        "content": message.content,
        "created_at": message.created_at,
        "attachments": attachments if isinstance(attachments, list) else [],
    }


def title_from_message(message: str) -> str:
    compact = " ".join(message.split())

    if not compact:
        return "Nuova chat"

    return compact[:34] + "..." if len(compact) > 34 else compact


def _delete_sessions(*conditions: ColumnElement[bool]) -> None:
    """Toglie le conversazioni del tenant corrente con la memoria dell'agente.

    Raises:
        ChatSessionBusy: Un agente sta ancora rispondendo in una di loro. Non si
            cancella niente: il turno riscriverebbe quello che si toglie.
    """
    with chat_connection() as session:
        for chat_session in session.execute(
            select(ChatSession)
            .where(ChatSession.tenant_id == get_current_tenant_id(), *conditions)
            .order_by(ChatSession.thread_id)
        ).scalars():
            # Un turno prende il lock del proprio scope, che puo' non essere quello salvato.
            keys = conversation_keys(session, chat_session.thread_id)
            own_key = agent_checkpoint_thread_id(chat_session.thread_id, chat_session.scope_key)
            if not all(lock_until_commit(session, key) for key in {own_key, *keys}):
                raise ChatSessionBusy(
                    f"L'agente sta ancora rispondendo nella conversazione \"{chat_session.title}\": "
                    "attendi la fine della risposta e riprova."
                )
            delete_checkpoints(session, keys)
            session.delete(chat_session)


def delete_chat_session(thread_id: str) -> None:
    _delete_sessions(ChatSession.thread_id == thread_id)


def delete_all_chat_sessions() -> None:
    _delete_sessions()


def delete_chat_sessions_by_scope(scope_key: str) -> None:
    _delete_sessions(ChatSession.scope_key == scope_key)


def delete_chat_sessions_of_process(process_id: str) -> None:
    _delete_sessions(ChatSession.process_id == process_id)


def delete_chat_sessions_of_projects(project_ids: list[str]) -> None:
    """Le chat dei progetti, comprese quelle dei loro processi e dei loro canvas."""
    _delete_sessions(ChatSession.project_id.in_(project_ids))


def delete_chat_sessions_of_workspace() -> None:
    """Le chat di ogni progetto. Restano quelle generali del consulente."""
    _delete_sessions(ChatSession.project_id.is_not(None))
