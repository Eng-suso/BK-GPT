"""Il freno d'emergenza: un tetto di spesa per tutta l'installazione, sulle 24 ore.

Il contatore per consulente lascia finire il lavoro gia' accettato; questo tetto
ferma anche quello che parte dopo, in background compreso: le code si fermano,
le chiamate nuove si rifiutano, la chat risponde 429.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from backend.llm import LlmTask, OperationKind, budget, operation, run, spend_cap
from backend.llm_config import MissingProviderKey
from backend.security import get_current_tenant_id
from backend.settings import settings
from backend.workspace_storage import WorkspaceLlmUsage, workspace_connection


@pytest.fixture(autouse=True)
def _fresh_cap():
    spend_cap.reset_cache()
    budget.reset_cache()
    yield
    spend_cap.reset_cache()
    budget.reset_cache()


@pytest.fixture
def cap_reached(monkeypatch):
    monkeypatch.setattr(settings, "usage_hard_cap_daily_usd", 5.0)
    monkeypatch.setattr(spend_cap, "usage_last_24h", lambda now=None: (Decimal("5.01"), 0))


def _row(when: datetime, cost: str | None, tokens: int = 0) -> None:
    with workspace_connection() as session:
        session.add(
            WorkspaceLlmUsage(
                id=uuid.uuid4().hex,
                tenant_id=get_current_tenant_id(),
                user_id="qualcuno",
                operation_kind="kg_ingest",
                operation_id=uuid.uuid4().hex,
                task="entity_resolution",
                model="gpt-test",
                input_tokens=tokens,
                output_tokens=0,
                reasoning_tokens=0,
                cached_input_tokens=0,
                outcome="ok",
                duration_ms=1,
                attempt=1,
                cost_estimate=cost,
                created_at=when.isoformat(),
            )
        )


class TestLaSpesaDelleUltime24Ore:
    def test_conta_le_righe_di_tutti_e_le_senza_prezzo_al_ripiego(self, monkeypatch):
        monkeypatch.setattr(settings, "usage_unpriced_usd_per_million_tokens", 10.0)
        now = datetime.now(UTC)
        before = spend_cap.spent_last_24h(now)
        _row(now - timedelta(hours=1), "0.30")
        _row(now - timedelta(hours=2), None, tokens=100_000)  # $1 al ripiego
        _row(now - timedelta(hours=30), "50.00")  # fuori dalla finestra
        assert spend_cap.spent_last_24h(now) - before == Decimal("1.30")


class TestIlFreno:
    def test_spento_non_ferma_niente(self, monkeypatch):
        monkeypatch.setattr(settings, "usage_hard_cap_daily_usd", 0.0)
        monkeypatch.setattr(spend_cap, "usage_last_24h", lambda now=None: (Decimal("1000"), 0))
        assert not spend_cap.tripped()
        spend_cap.check()

    def test_sotto_il_tetto_passa(self, monkeypatch):
        monkeypatch.setattr(settings, "usage_hard_cap_daily_usd", 5.0)
        monkeypatch.setattr(spend_cap, "usage_last_24h", lambda now=None: (Decimal("4.99"), 0))
        assert not spend_cap.tripped()

    def test_e_una_chiave_mancante_per_chi_sa_ripiegare(self, cap_reached):
        with pytest.raises(MissingProviderKey):
            spend_cap.check()

    def test_il_gateway_rifiuta_e_lo_scrive(self, cap_reached, monkeypatch):
        written: list[dict] = []
        monkeypatch.setattr("backend.llm.gateway.record", lambda **kw: written.append(kw))
        monkeypatch.setattr(settings, "openai_api_key", "sk-test-non-usata")
        with operation(OperationKind.PLAN_SYNTHESIS), pytest.raises(spend_cap.SpendCapReached):
            run(task=LlmTask.RETRIEVAL_RERANK, messages=[])
        assert written[-1]["outcome"] == "refused"
        assert written[-1]["error_kind"] == "SpendCapReached"

    def test_mem0_rifiuta_e_lo_scrive(self, cap_reached, monkeypatch):
        from backend.llm import mem0_meter

        written: list[dict] = []
        monkeypatch.setattr(mem0_meter, "record", lambda **kw: written.append(kw))
        called: list[bool] = []
        metered = mem0_meter._wrap(lambda **kw: called.append(True), LlmTask.MEMORY_EXTRACTION)
        with operation(OperationKind.PLAN_SYNTHESIS), pytest.raises(spend_cap.SpendCapReached):
            metered(model="gpt-test")
        assert called == []
        assert written[-1]["outcome"] == "refused"

    def test_il_consulente_riceve_il_429_anche_con_i_limiti_spenti(self, cap_reached, monkeypatch):
        monkeypatch.setattr(settings, "usage_limits_enabled", False)
        with pytest.raises(budget.UsageLimitReached) as caught:
            budget.check("consulente")
        assert caught.value.window == "installation"
        with pytest.raises(budget.UsageLimitReached):
            budget.check_audio("consulente")


class TestLeCodeSiFermano:
    def test_a_tetto_raggiunto_la_coda_non_prende_lavori_e_poi_riparte(self, monkeypatch):
        from backend.workers import supervisor

        monkeypatch.setattr(supervisor, "_CAP_PAUSE_SECONDS", 0.01)
        state = {"tripped": True, "drained": 0}
        monkeypatch.setattr(spend_cap, "tripped", lambda: state["tripped"])

        def drain() -> int:
            state["drained"] += 1
            return 0

        async def scenario() -> None:
            task = asyncio.create_task(
                supervisor._drain_loop("t", drain, lambda: {"pending": 0, "stuck": 0}, 0.01)
            )
            await asyncio.sleep(0.1)
            assert state["drained"] == 0  # in pausa: nessuna passata
            state["tripped"] = False
            deadline = asyncio.get_running_loop().time() + 5
            while state["drained"] == 0 and asyncio.get_running_loop().time() < deadline:
                await asyncio.sleep(0.01)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

        asyncio.run(scenario())
        assert state["drained"] > 0

    def test_un_worker_a_se_aspetta_invece_di_fallire(self, monkeypatch):
        calls = iter([True, True, False])
        monkeypatch.setattr(spend_cap, "tripped", lambda: next(calls))
        spend_cap.pause_while_tripped("t", poll_seconds=0)


class TestDallaReview:
    def test_mem0_restituisce_la_risposta_con_il_freno_spento(self, monkeypatch):
        """Il `return` era finito dopo un `raise`: ogni chiamata di Mem0 tornava None."""
        from backend.llm import mem0_meter

        monkeypatch.setattr(settings, "usage_hard_cap_daily_usd", 0.0)
        monkeypatch.setattr(mem0_meter, "record", lambda **kw: None)
        metered = mem0_meter._wrap(lambda **kw: "risposta", LlmTask.MEMORY_EXTRACTION)
        with operation(OperationKind.PLAN_SYNTHESIS):
            assert metered(model="gpt-test") == "risposta"

    def test_un_registro_che_non_risponde_non_ferma_le_code(self, monkeypatch):
        monkeypatch.setattr(settings, "usage_hard_cap_daily_usd", 5.0)

        def broken(now=None):
            raise RuntimeError("database giu'")

        monkeypatch.setattr(spend_cap, "usage_last_24h", broken)
        assert spend_cap.tripped() is False

    def test_un_registro_che_non_risponde_tiene_l_ultima_lettura(self, monkeypatch):
        monkeypatch.setattr(settings, "usage_hard_cap_daily_usd", 5.0)
        monkeypatch.setattr(spend_cap, "usage_last_24h", lambda now=None: (Decimal("9"), 0))
        assert spend_cap.tripped()
        monkeypatch.setattr(spend_cap, "_CACHE_SECONDS", -1.0)

        def broken(now=None):
            raise RuntimeError("database giu'")

        monkeypatch.setattr(spend_cap, "usage_last_24h", broken)
        assert spend_cap.tripped()

    def test_per_le_code_il_freno_e_credito_finito(self):
        """`exhausted`: non consuma tentativi e mette in pausa la coda."""
        from backend.workers import retry

        failure = retry.classify(spend_cap.SpendCapReached(spend_cap.MESSAGE), attempts=4)
        assert failure.kind == "exhausted"


def test_token_cap_trips_on_its_own(monkeypatch):
    monkeypatch.setattr(settings, "usage_hard_cap_daily_usd", 0.0)
    monkeypatch.setattr(settings, "usage_hard_cap_daily_tokens", 2_500_000)
    monkeypatch.setattr(spend_cap, "usage_last_24h", lambda now=None: (Decimal(0), 2_500_001))

    assert spend_cap.tripped()
    with pytest.raises(spend_cap.SpendCapReached):
        spend_cap.check()


def test_token_cap_below_the_limit_lets_calls_through(monkeypatch):
    monkeypatch.setattr(settings, "usage_hard_cap_daily_tokens", 2_500_000)
    monkeypatch.setattr(spend_cap, "usage_last_24h", lambda now=None: (Decimal(0), 2_499_999))

    assert not spend_cap.tripped()


def test_token_cap_off_by_default_never_reads_the_ledger(monkeypatch):
    def unexpected(now=None):
        raise AssertionError("con il tetto spento il registro non si legge")

    monkeypatch.setattr(settings, "usage_hard_cap_daily_usd", 0.0)
    monkeypatch.setattr(settings, "usage_hard_cap_daily_tokens", 0)
    monkeypatch.setattr(spend_cap, "usage_last_24h", unexpected)

    assert not spend_cap.tripped()


def test_tokens_last_24h_counts_input_and_output_of_the_window():
    now = datetime.now(UTC)
    before = spend_cap.tokens_last_24h(now)

    _row(now - timedelta(hours=1), "0.10", tokens=1_000)
    _row(now - timedelta(hours=30), "0.10", tokens=50_000)

    assert spend_cap.tokens_last_24h(now) - before == 1_000


def test_the_installation_cap_is_on_by_default():
    """Un avvio senza `.env` non deve poter spendere senza limite in background."""
    from backend.settings import Settings

    assert Settings.model_fields["usage_hard_cap_daily_tokens"].default > 0


# --- la quota per account (SEC-26) ---------------------------------------------


@pytest.fixture
def two_accounts(monkeypatch):
    """Un account ha usato 600 token delle ultime 24 ore, l'altro 100, su un tetto di 1000."""
    from backend.security import acting_as

    greedy, quiet = (f"acct-{uuid.uuid4()}" for _ in range(2))
    now = datetime.now(UTC)
    with acting_as(greedy):
        _row(now - timedelta(hours=1), None, tokens=600)
        _row(now - timedelta(hours=30), None, tokens=5_000)
    with acting_as(quiet):
        _row(now - timedelta(hours=1), None, tokens=100)
    monkeypatch.setattr(settings, "usage_hard_cap_daily_usd", 0)
    monkeypatch.setattr(settings, "usage_hard_cap_daily_tokens", 1_000)
    monkeypatch.setattr(settings, "usage_hard_cap_account_share", 0.5)
    return greedy, quiet


def test_only_the_account_over_its_share_waits(two_accounts, monkeypatch):
    greedy, quiet = two_accounts
    over = spend_cap.accounts_over_share()
    assert greedy in over and quiet not in over

    spend_cap.reset_cache()
    monkeypatch.setattr(settings, "usage_hard_cap_account_share", 1.0)
    assert spend_cap.accounts_over_share() == frozenset()


def _shares(monkeypatch, totals: dict[str, tuple[int, str, str]]) -> frozenset[str]:
    """`{account: (token dei modelli, dollari dei modelli, dollari dell'audio)}`"""
    from backend.llm import ledger

    monkeypatch.setattr(settings, "usage_hard_cap_account_share", 0.5)
    monkeypatch.setattr(
        ledger,
        "per_tenant",
        lambda *_: {
            tenant: (ledger.Totale(input=tokens, costo_noto=Decimal(usd)), ledger.Totale(costo_noto=Decimal(audio)))
            for tenant, (tokens, usd, audio) in totals.items()
        },
    )
    spend_cap.reset_cache()
    return spend_cap.accounts_over_share()


def test_who_works_alone_uses_the_whole_cap(monkeypatch):
    monkeypatch.setattr(settings, "usage_hard_cap_daily_usd", 0)
    monkeypatch.setattr(settings, "usage_hard_cap_daily_tokens", 1_000)
    assert _shares(monkeypatch, {"a": (900, "0", "0")}) == frozenset()
    assert _shares(monkeypatch, {"a": (900, "0", "0"), "b": (1, "0", "0")}) == {"a"}


def test_the_audio_counts_in_the_share_of_the_dollars(monkeypatch):
    monkeypatch.setattr(settings, "usage_hard_cap_daily_usd", 15)
    monkeypatch.setattr(settings, "usage_hard_cap_daily_tokens", 0)
    assert _shares(monkeypatch, {"a": (0, "3", "9"), "b": (0, "1", "1")}) == {"a"}


def test_a_source_that_waits_for_the_share_says_so(two_accounts):
    from backend import workspace_database as wd
    from backend.security import acting_as
    from backend.workspace_database.sources import source_to_dict
    from backend.workspace_storage import WorkspaceSource

    greedy, quiet = two_accounts
    for tenant, paused in ((greedy, True), (quiet, False)):
        with acting_as(tenant):
            client_id = wd.create_client(name=f"Attesa {uuid.uuid4().hex[:8]}")["id"]
            row = WorkspaceSource(
                id=f"src-{tenant}", tenant_id=tenant, client_id=client_id, name="f.txt", type="file", meta="",
                status="approved", claims_status="pending",
            )
            assert source_to_dict(row)["claims_paused"] is paused


def test_the_queues_skip_that_account_and_keep_its_work(two_accounts):
    from backend import workspace_database as wd
    from backend.security import acting_as
    from backend.workspace_storage import WorkspaceSource

    greedy, quiet = two_accounts
    due = "2000-01-01T00:00:00+00:00"
    queues = {
        "claims": wd.due_source_claims,
        "reconcile": wd.due_source_reconcile,
        "graph": wd.due_source_graph,
    }
    for tenant in two_accounts:
        with acting_as(tenant):
            client_id = wd.create_client(name=f"Quota {uuid.uuid4().hex[:8]}")["id"]
        with acting_as(tenant), workspace_connection() as session:
            session.add(
                WorkspaceSource(
                    id=f"src-{tenant}", tenant_id=tenant, client_id=client_id, name="f.txt", type="file", meta="", status="approved",
                    **{f"{name}_status": "pending" for name in queues},
                    **{f"{name}_next_attempt_at": due for name in queues},
                )
            )
    for take in queues.values():
        assert take(5, only_tenant_id=greedy) == []
        assert [row["id"] for row in take(5, only_tenant_id=quiet)] == [f"src-{quiet}"]
    with acting_as(greedy), workspace_connection() as session:
        row = session.get(WorkspaceSource, f"src-{greedy}")
        assert (row.claims_status, row.claims_attempts) == ("pending", 0)


@pytest.mark.parametrize(
    ("module", "name"),
    [
        ("evidence", "due_source_claims"),
        ("evidence", "due_source_reconcile"),
        ("evidence", "due_source_graph"),
        ("source_tidy", "due_source_tidies"),
        ("plans", "due_plan_materializations"),
        ("conformance", "due_conformance_checks"),
    ],
)
def test_every_queue_that_calls_a_model_asks_for_the_share(module, name, monkeypatch):
    import importlib

    owner = importlib.import_module(f"backend.workspace_database.{module}")
    asked = []
    monkeypatch.setattr(owner, "accounts_over_share", lambda: asked.append(1) or frozenset())
    getattr(owner, name)(1, only_tenant_id=f"acct-{uuid.uuid4()}")
    assert asked
