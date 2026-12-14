"""Comprehensive unit, concurrency, fairness, and negative guardrail tests for Phase 9."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app.scheduling.classifier import classify_request
from app.scheduling.experiments import compute_jains_fairness, run_seeded_policy_simulation
from app.scheduling.policies import QueuedEnvelope, WfqState, select_next_request
from app.scheduling.queue_manager import BoundedRequestQueueManager
from app.scheduling.tracer import execute_service_chain
from app.schemas.scheduling import SchedulingPolicyConfigOut


def _default_cfg(**overrides) -> SchedulingPolicyConfigOut:
    cfg = SchedulingPolicyConfigOut()
    for k, v in overrides.items():
        setattr(cfg, k, v)
    return cfg


def test_trusted_classification_and_spoofing_blocked() -> None:
    """Negative test 1: client cannot promote /api/v1/browse to checkout priority."""
    ctx = classify_request(
        route_path="/api/v1/browse",
        claimed_priority=100,
        claimed_class="checkout",
        header_claimed_priority="999",
        header_claimed_class="checkout",
    )
    assert ctx.request_class == "browse"
    assert ctx.priority == 40
    assert ctx.spoofing_detected is True


def test_unknown_route_falls_back_safely_to_browse() -> None:
    ctx = classify_request(route_path="/api/v1/hack", claimed_priority=100)
    assert ctx.request_class == "browse"
    assert ctx.priority == 40
    assert ctx.spoofing_detected is True


def test_all_five_scheduling_policies() -> None:
    cfg = _default_cfg()
    now = 1000.0
    reqs = [
        QueuedEnvelope("r-bg", 1, "background", 10, 100.0, 3000.0, 2500, 0.06),
        QueuedEnvelope("r-chk", 2, "checkout", 100, 200.0, 1500.0, 600, 0.08),
        QueuedEnvelope("r-cart", 3, "cart", 75, 250.0, 1200.0, 300, 0.04),
    ]

    chosen_fifo, _, _ = select_next_request(
        reqs, policy="fifo", config=cfg, now_ms=now, queue_fill_ratio=0.3, wfq_state=WfqState()
    )
    assert chosen_fifo is not None and chosen_fifo.request_id == "r-bg"

    chosen_sp, _, _ = select_next_request(
        reqs,
        policy="strict_priority",
        config=cfg,
        now_ms=now,
        queue_fill_ratio=0.3,
        wfq_state=WfqState(),
    )
    assert chosen_sp is not None and chosen_sp.request_id == "r-chk"

    chosen_edf, _, _ = select_next_request(
        reqs,
        policy="earliest_deadline_first",
        config=cfg,
        now_ms=now,
        queue_fill_ratio=0.3,
        wfq_state=WfqState(),
    )
    assert chosen_edf is not None and chosen_edf.request_id == "r-cart"

    wfq = WfqState()
    chosen_wfq, _, _ = select_next_request(
        reqs,
        policy="weighted_fair_queuing",
        config=cfg,
        now_ms=now,
        queue_fill_ratio=0.3,
        wfq_state=wfq,
    )
    assert chosen_wfq is not None and chosen_wfq.request_id == "r-chk"

    chosen_adp, _, _ = select_next_request(
        reqs,
        policy="adaptive_priority",
        config=cfg,
        now_ms=now,
        queue_fill_ratio=0.5,
        wfq_state=WfqState(),
    )
    assert chosen_adp is not None and chosen_adp.request_id == "r-chk"


def test_expired_request_never_dispatched() -> None:
    """Negative test 2: an expired request is never selected."""
    cfg = _default_cfg()
    expired = QueuedEnvelope("r-exp", 1, "checkout", 100, 100.0, 900.0, 600, 0.08)
    chosen, _, reason = select_next_request(
        [expired],
        policy="adaptive_priority",
        config=cfg,
        now_ms=1000.0,
        queue_fill_ratio=0.1,
        wfq_state=WfqState(),
    )
    assert chosen is None
    assert "No eligible" in reason


def test_queue_capacity_and_overload_deferral_and_retries() -> None:
    """Negative tests 3, 5, 6: capacity cap, recorded reason, overload deferral, retry cap."""
    qm = BoundedRequestQueueManager()
    cfg = _default_cfg(max_queue_capacity=2, overload_threshold_ratio=0.5, max_retries=1)
    now = time.time() * 1000.0

    # 1. Enqueue 1st item (50% capacity -> overload threshold reached)
    out1 = qm.enqueue(
        QueuedEnvelope("r1", 1, "browse", 40, now, now + 5000, 400, 0.04),
        config=cfg,
    )
    assert out1.admitted is True

    # 2. Background deferred under overload >= 0.5
    out_bg = qm.enqueue(
        QueuedEnvelope("r-bg", 2, "background", 10, now, now + 5000, 2500, 0.06),
        config=cfg,
    )
    assert out_bg.admitted is False
    assert out_bg.status == "deferred"
    assert "deferred" in out_bg.reason.lower()

    # 3. Checkout still admitted up to max_queue_capacity=2
    out2 = qm.enqueue(
        QueuedEnvelope("r2", 3, "checkout", 100, now, now + 5000, 600, 0.08),
        config=cfg,
    )
    assert out2.admitted is True

    # 4. Queue full -> rejected with recorded reason
    out3 = qm.enqueue(
        QueuedEnvelope("r3", 4, "checkout", 100, now, now + 5000, 600, 0.08),
        config=cfg,
    )
    assert out3.admitted is False
    assert out3.status == "rejected"
    assert "capacity" in out3.reason.lower()

    # 5. Retry limit exceeded
    out_retry = qm.enqueue(
        QueuedEnvelope("r4", 5, "cart", 75, now, now + 5000, 300, 0.04, retry_count=2),
        config=cfg,
    )
    assert out_retry.admitted is False
    assert out_retry.status == "rejected"
    assert "max_retries" in out_retry.reason


def test_concurrent_queue_access_and_idempotency() -> None:
    """Verify thread-safe concurrent enqueue/idempotency with zero duplicates."""
    qm = BoundedRequestQueueManager()
    cfg = _default_cfg(max_queue_capacity=100, overload_threshold_ratio=0.95)
    now = time.time() * 1000.0

    def _claim(idx: int) -> str | None:
        return qm.check_and_register_idempotency("shared-key", f"req-{idx}")

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_claim, range(16)))
    # Exactly 1 caller gets None (winner); 15 get the winner's request_id
    assert results.count(None) == 1

    def _push(idx: int) -> bool:
        out = qm.enqueue(
            QueuedEnvelope(f"c-{idx}", idx, "cart", 75, now, now + 5000, 300, 0.04),
            config=cfg,
        )
        return out.admitted

    with ThreadPoolExecutor(max_workers=8) as pool:
        admitted = list(pool.map(_push, range(30)))
    assert all(admitted)
    assert qm.snapshot(cfg).total_depth == 30


def test_checkout_dag_parallel_payment_and_shipping() -> None:
    """Negative test 4: checkout preserves parallel payment || shipping before order."""
    res = execute_service_chain(
        request_id="req-chk-dag",
        request_class="checkout",
        chain_id="checkout",
        execution_mode="simulated_chain",
    )
    assert res.success is True
    by_svc = {s.service: s for s in res.spans}
    assert set(by_svc.keys()) == {
        "gateway",
        "cart",
        "inventory",
        "pricing",
        "payment",
        "shipping",
        "order",
        "notification",
    }
    assert by_svc["payment"].parallel_group == "checkout-settlement"
    assert by_svc["shipping"].parallel_group == "checkout-settlement"
    stages = [s.stage for s in res.spans]
    assert stages.index("parallel_settlement") < stages.index("downstream")


def test_jains_fairness_and_seeded_comparison() -> None:
    assert compute_jains_fairness([1.0, 1.0, 1.0, 1.0]) == 1.0
    assert compute_jains_fairness([1.0, 0.0, 0.0, 0.0]) == 0.25

    cfg = _default_cfg()
    m_fifo = run_seeded_policy_simulation(
        experiment_id="exp-test",
        scenario="high_priority_burst",
        policy="fifo",
        config=cfg,
        request_count=120,
        concurrency=12,
        seed=42,
    )
    m_adp = run_seeded_policy_simulation(
        experiment_id="exp-test",
        scenario="high_priority_burst",
        policy="adaptive_priority",
        config=cfg,
        request_count=120,
        concurrency=12,
        seed=42,
    )
    assert m_adp.checkout_success_rate >= m_fifo.checkout_success_rate
    assert 0.0 <= m_adp.jains_fairness_index <= 1.0


def test_scheduling_api_end_to_end_and_guardrails(test_client: TestClient) -> None:
    """API tests for classification, spoofing guardrail, cancellation, experiments, and fairness."""
    status_resp = test_client.get("/api/v1/scheduling/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "active"

    # Spoofed browse request must remain browse/priority=40
    sub_resp = test_client.post(
        "/api/v1/scheduling/requests/submit",
        json={
            "route_path": "/api/v1/browse",
            "claimed_priority": 100,
            "claimed_class": "checkout",
            "execution_mode": "simulated_chain",
        },
        headers={"X-Priority": "100", "X-Request-Class": "checkout"},
    )
    assert sub_resp.status_code == 200
    body = sub_resp.json()
    assert body["request_class"] == "browse"
    assert body["priority"] == 40
    assert body["spoofing_detected"] is True
    assert body["status"] == "completed"

    # Checkout request with idempotency key
    chk_resp = test_client.post(
        "/api/v1/scheduling/requests/submit",
        json={
            "route_path": "/api/v1/checkout",
            "idempotency_key": "idem-chk-1",
            "execution_mode": "simulated_chain",
        },
    )
    assert chk_resp.status_code == 200
    chk = chk_resp.json()
    assert chk["request_class"] == "checkout"
    assert chk["priority"] == 100
    assert len(chk["trace"]) == 8

    # Duplicate idempotency key returns original record rather than duplicating execution
    dup_resp = test_client.post(
        "/api/v1/scheduling/requests/submit",
        json={
            "route_path": "/api/v1/checkout",
            "idempotency_key": "idem-chk-1",
            "execution_mode": "simulated_chain",
        },
    )
    assert dup_resp.status_code == 200
    assert dup_resp.json()["id"] == chk["id"]
    assert dup_resp.json()["duplicate_reused"] is True

    # Policy update + experiment comparison across 5 policies
    pol_resp = test_client.get("/api/v1/scheduling/policies")
    assert pol_resp.status_code == 200
    pol = pol_resp.json()
    pol["active_policy"] = "adaptive_priority"
    upd = test_client.put("/api/v1/scheduling/policies", json=pol)
    assert upd.status_code == 200

    exp_resp = test_client.post(
        "/api/v1/scheduling/experiments/run",
        json={
            "scenario": "flash_sale",
            "policies": [
                "fifo",
                "strict_priority",
                "weighted_fair_queuing",
                "earliest_deadline_first",
                "adaptive_priority",
            ],
            "request_count": 80,
            "concurrency": 10,
            "repetitions": 2,
            "seed": 42,
        },
    )
    assert exp_resp.status_code == 200
    exp = exp_resp.json()
    assert len(exp["metrics"]) == 5
    assert exp["provenance"] == "synthetic"

    cmp_resp = test_client.get("/api/v1/scheduling/experiments/compare")
    assert cmp_resp.status_code == 200
    assert len(cmp_resp.json()) >= 5

    fair_resp = test_client.get("/api/v1/scheduling/fairness")
    assert fair_resp.status_code == 200
    assert len(fair_resp.json()) >= 5


def test_dispatch_for_caller_preserves_peers_and_honest_queue_backend() -> None:
    """Audit test: dispatch_for_caller pops only caller's envelope and reports local queue."""
    qm = BoundedRequestQueueManager()
    cfg = _default_cfg(max_queue_capacity=10, overload_threshold_ratio=0.8)
    now = time.time() * 1000.0
    qm.enqueue(QueuedEnvelope("peer-1", 1, "checkout", 100, now, now + 5000, 600, 0.08), config=cfg)
    qm.enqueue(QueuedEnvelope("caller-2", 2, "browse", 40, now, now + 5000, 400, 0.04), config=cfg)

    env, expired, _, _ = qm.dispatch_for_caller("caller-2", config=cfg)
    assert env is not None and env.request_id == "caller-2"
    assert expired == []
    snap = qm.snapshot(cfg)
    # Peer-1 must still be in queue, never dropped!
    assert snap.total_depth == 1
    assert snap.queued_items[0]["request_id"] == "peer-1"
    assert snap.queue_backend in ("in_memory", "redis_idem_local_queue")


def test_live_gateway_failure_classification_and_estimated_trace(monkeypatch) -> None:
    """Audit test: separate business_validation, timeout, infra failures & estimated trace."""
    import httpx

    from app.scheduling import tracer

    class _FakeResp:
        def __init__(self, code: int, body: dict | None = None, text: str = "") -> None:
            self.status_code = code
            self._body = body or {}
            self.text = text

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                req = httpx.Request("POST", "http://127.0.0.1:8080/api/checkout")
                raise httpx.HTTPStatusError("err", request=req, response=self)

        def json(self) -> dict:
            return self._body

    class _FakeClient:
        def __init__(self, mode: str) -> None:
            self.mode = mode

        def post(self, *args, **kwargs):
            if self.mode == "biz":
                return _FakeResp(400, text="Cart is empty")
            if self.mode == "timeout":
                raise httpx.ReadTimeout("timed out")
            return _FakeResp(
                200,
                body={
                    "trace": [
                        {"step": "gateway", "pod": "gw-1"},
                        {"step": "payment_parallel", "pod": "pay-1"},
                    ]
                },
            )

    monkeypatch.setattr(tracer, "_LIVE_HTTP_CLIENT", _FakeClient("biz"))
    r_biz = execute_service_chain(
        request_id="r1",
        request_class="checkout",
        chain_id="checkout",
        execution_mode="live_gateway",
    )
    assert r_biz.success is False
    assert r_biz.failure_category == "business_validation"

    monkeypatch.setattr(tracer, "_LIVE_HTTP_CLIENT", _FakeClient("timeout"))
    r_to = execute_service_chain(
        request_id="r2",
        request_class="checkout",
        chain_id="checkout",
        execution_mode="live_gateway",
    )
    assert r_to.success is False
    assert r_to.failure_category == "timeout"

    monkeypatch.setattr(tracer, "_LIVE_HTTP_CLIENT", _FakeClient("ok"))
    r_ok = execute_service_chain(
        request_id="r3",
        request_class="checkout",
        chain_id="checkout",
        execution_mode="live_gateway",
    )
    assert r_ok.success is True
    assert r_ok.spans[0].stage == "live_gateway_estimated_split"


