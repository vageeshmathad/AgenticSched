"""E-commerce microservice and service-chain architectural blueprint catalog."""

from app.schemas.common import (
    DataProvenance,
    MicroserviceBlueprint,
    ServiceChainBlueprint,
    ServiceChainStep,
    ServiceRegistryResponse,
)

MICROSERVICE_BLUEPRINTS: list[MicroserviceBlueprint] = [
    MicroserviceBlueprint(
        id="gateway",
        name="API Gateway",
        tier="gateway",
        criticality="critical",
        chains=["login", "browse", "cart", "checkout"],
        description="Ingress router, request classification, and deadline propagation.",
    ),
    MicroserviceBlueprint(
        id="authentication",
        name="Authentication Service",
        tier="core",
        criticality="high",
        chains=["login", "cart"],
        description="Token issuance and session verification.",
    ),
    MicroserviceBlueprint(
        id="user",
        name="User Service",
        tier="core",
        criticality="normal",
        chains=["login"],
        description="Customer profile and account lookup.",
    ),
    MicroserviceBlueprint(
        id="catalog",
        name="Catalog Service",
        tier="core",
        criticality="normal",
        chains=["browse"],
        description="Product listings, categories, and metadata.",
    ),
    MicroserviceBlueprint(
        id="search",
        name="Search Service",
        tier="core",
        criticality="normal",
        chains=["browse"],
        description="Indexed product query filtering and ranking.",
    ),
    MicroserviceBlueprint(
        id="recommendation",
        name="Recommendation Service",
        tier="core",
        criticality="normal",
        chains=["browse"],
        description="Personalized product recommendations.",
    ),
    MicroserviceBlueprint(
        id="cart",
        name="Cart Service",
        tier="critical",
        criticality="high",
        chains=["cart", "checkout"],
        description="Shopping basket state management.",
    ),
    MicroserviceBlueprint(
        id="inventory",
        name="Inventory Service",
        tier="critical",
        criticality="critical",
        chains=["checkout"],
        description="Stock reservation and concurrency verification.",
    ),
    MicroserviceBlueprint(
        id="pricing",
        name="Pricing Service",
        tier="critical",
        criticality="critical",
        chains=["checkout"],
        description="Dynamic subtotal, tax, and promotion calculation.",
    ),
    MicroserviceBlueprint(
        id="payment",
        name="Payment Service (Simulated)",
        tier="critical",
        criticality="critical",
        chains=["checkout"],
        description="Simulated payment authorization only (no real transactions).",
    ),
    MicroserviceBlueprint(
        id="shipping",
        name="Shipping Service",
        tier="critical",
        criticality="critical",
        chains=["checkout"],
        description="Carrier rate quotation and fulfillment scheduling.",
    ),
    MicroserviceBlueprint(
        id="order",
        name="Order Service",
        tier="critical",
        criticality="critical",
        chains=["checkout"],
        description="Order persistence and transactional state transition.",
    ),
    MicroserviceBlueprint(
        id="notification",
        name="Notification Service",
        tier="core",
        criticality="normal",
        chains=["checkout"],
        description="Order confirmation dispatch.",
    ),
    MicroserviceBlueprint(
        id="background-workers",
        name="Background Job Workers",
        tier="background",
        criticality="deferrable",
        chains=["background"],
        description=(
            "Recommendation retraining, reporting, inventory sync, and bulk notifications."
        ),
    ),
]

SERVICE_CHAIN_BLUEPRINTS: list[ServiceChainBlueprint] = [
    ServiceChainBlueprint(
        id="login",
        name="Login Flow",
        priority_class="high",
        target_sla_ms=250,
        services=["gateway", "authentication", "user"],
        edges=[
            ServiceChainStep(from_service="gateway", to_service="authentication"),
            ServiceChainStep(from_service="authentication", to_service="user"),
        ],
        notes="Session establishment path.",
    ),
    ServiceChainBlueprint(
        id="browse",
        name="Browse & Discovery Flow",
        priority_class="normal",
        target_sla_ms=400,
        services=["gateway", "catalog", "search", "recommendation"],
        edges=[
            ServiceChainStep(from_service="gateway", to_service="catalog"),
            ServiceChainStep(from_service="catalog", to_service="search"),
            ServiceChainStep(from_service="search", to_service="recommendation"),
        ],
        notes="Read-heavy catalog discovery chain.",
    ),
    ServiceChainBlueprint(
        id="cart",
        name="Cart Operations Flow",
        priority_class="high",
        target_sla_ms=300,
        services=["gateway", "authentication", "cart"],
        edges=[
            ServiceChainStep(from_service="gateway", to_service="authentication"),
            ServiceChainStep(from_service="authentication", to_service="cart"),
        ],
        notes="Authenticated cart read/write chain.",
    ),
    ServiceChainBlueprint(
        id="checkout",
        name="Checkout Flow (Critical)",
        priority_class="critical",
        target_sla_ms=600,
        services=[
            "gateway",
            "cart",
            "inventory",
            "pricing",
            "payment",
            "shipping",
            "order",
            "notification",
        ],
        edges=[
            ServiceChainStep(from_service="gateway", to_service="cart"),
            ServiceChainStep(from_service="cart", to_service="inventory"),
            ServiceChainStep(from_service="inventory", to_service="pricing"),
            ServiceChainStep(
                from_service="pricing",
                to_service="payment",
                parallel_group="checkout-settlement",
            ),
            ServiceChainStep(
                from_service="pricing",
                to_service="shipping",
                parallel_group="checkout-settlement",
            ),
            ServiceChainStep(from_service="payment", to_service="order"),
            ServiceChainStep(from_service="shipping", to_service="order"),
            ServiceChainStep(from_service="order", to_service="notification"),
        ],
        notes="Highest priority chain; simulated payment and shipping execute in parallel.",
    ),
    ServiceChainBlueprint(
        id="background",
        name="Background Operations",
        priority_class="low",
        target_sla_ms=None,
        services=["background-workers"],
        edges=[],
        notes="Deferrable batch workloads subject to max deferral guardrail.",
    ),
]


def _pod_belongs_to_service(pod_name: str, service_id: str) -> bool:
    """Match standard Kubernetes Deployment pod name (<service>-<rs>-<hash>)."""
    if pod_name == service_id:
        return True
    if not pod_name.startswith(f"{service_id}-"):
        return False
    suffix = pod_name[len(service_id) + 1 :]
    # Distinguish e.g. 'order-<hash>' vs another service sharing a prefix
    parts = suffix.split("-")
    return len(parts) >= 2


def get_service_registry() -> ServiceRegistryResponse:
    """Return microservice registry enriched with live Kubernetes deployment state."""
    from app.services.cluster_service import probe_cluster

    cluster = probe_cluster()
    services_out: list[MicroserviceBlueprint] = []

    if cluster.reachable:
        ready_pods_by_svc: set[str] = set()
        for svc in MICROSERVICE_BLUEPRINTS:
            if any(
                pod.ready and pod.phase == "Running" and _pod_belongs_to_service(pod.name, svc.id)
                for pod in cluster.pods
            ):
                ready_pods_by_svc.add(svc.id)

        for svc in MICROSERVICE_BLUEPRINTS:
            services_out.append(svc.model_copy(update={"deployed": svc.id in ready_pods_by_svc}))

        deployed_count = len(ready_pods_by_svc)
        provenance = DataProvenance.ACTUAL if deployed_count > 0 else DataProvenance.BLUEPRINT
        note = (
            f"Live Kubernetes cluster '{cluster.context}' ({cluster.namespace}): "
            f"{deployed_count}/{len(MICROSERVICE_BLUEPRINTS)} services ready."
        )
    else:
        services_out = [svc.model_copy() for svc in MICROSERVICE_BLUEPRINTS]
        deployed_count = 0
        provenance = DataProvenance.BLUEPRINT
        note = (
            f"Cluster '{cluster.context}' unreachable; displaying architectural blueprint "
            f"(0/{len(MICROSERVICE_BLUEPRINTS)} deployed)."
        )

    return ServiceRegistryResponse(
        deployed_count=deployed_count,
        blueprint_count=len(services_out),
        services=services_out,
        chains=SERVICE_CHAIN_BLUEPRINTS,
        provenance=provenance,
        note=note,
    )
