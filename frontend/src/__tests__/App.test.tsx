import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '@/App'
import { ThemeProvider } from '@/components/ThemeProvider'
import { NAVIGATION_ITEMS } from '@/config/navigation'

const mockResponses: Record<string, unknown> = {
  '/api/v1/health': {
    status: 'ok',
    service: 'AgenticSched',
    version: '0.1.0',
    environment: 'test',
    timestamp: '2026-12-14T00:00:00Z',
    uptime_seconds: 12.4,
    provenance: 'actual',
  },
  '/api/v1/system/status': {
    app_name: 'AgenticSched',
    version: '0.1.0',
    environment: 'test',
    current_phase: 1,
    uptime_seconds: 12.4,
    database_connected: true,
    kubernetes_reachable: false,
    prometheus_reachable: false,
    llm_provider: 'rule_fallback',
    llm_key_configured: false,
    host_metrics: {
      cpu_percent: 18.2,
      memory_percent: 42.5,
      memory_used_mb: 14000,
      memory_total_mb: 32768,
      cpu_count_logical: 12,
      provenance: 'actual',
    },
    phases: [
      { phase: 0, name: 'Repository Audit', status: 'completed', summary: 'Done' },
      { phase: 1, name: 'Foundation', status: 'in_progress', summary: 'Active' },
    ],
    recent_events: [
      {
        id: 1,
        event_type: 'backend_startup',
        source: 'control_plane',
        severity: 'info',
        message: 'AgenticSched started',
        created_at: '2026-12-14T00:00:00Z',
      },
    ],
    provenance: 'actual',
  },
  '/api/v1/cluster/overview': {
    reachable: false,
    context: 'kind-kind',
    namespace: 'ecommerce',
    cluster_status: 'unreachable',
    message: 'Kubernetes cluster unreachable',
    node_count: 0,
    pod_count: 0,
    nodes: [],
    pods: [],
    checked_at: '2026-12-14T00:00:00Z',
    provenance: 'unavailable',
  },
  '/api/v1/services/registry': {
    deployed_count: 0,
    blueprint_count: 14,
    services: [
      {
        id: 'gateway',
        name: 'API Gateway',
        tier: 'gateway',
        criticality: 'critical',
        chains: ['login', 'checkout'],
        deployed: false,
        target_phase: 2,
        description: 'Ingress gateway',
      },
    ],
    chains: [
      {
        id: 'checkout',
        name: 'Checkout Flow (Critical)',
        priority_class: 'critical',
        target_sla_ms: 600,
        services: ['gateway', 'cart', 'order'],
        edges: [{ from_service: 'gateway', to_service: 'cart', parallel_group: null }],
        notes: 'Highest priority chain',
      },
    ],
    provenance: 'blueprint',
    note: 'Phase 1 blueprint',
  },
  '/api/v1/settings': {
    monitoring_interval_sec: 5,
    agent_mode: 'approval_required',
    llm_provider: 'rule_fallback',
    checkout_sla_ms: 600,
    max_background_deferral_sec: 300,
    rescheduling_cooldown_sec: 30,
    migration_budget_per_cycle: 2,
    theme_preference: 'dark',
    optimizer_weights: {
      sla: 0.35,
      interference: 0.25,
      balance: 0.15,
      cost: 0.15,
      migration: 0.1,
    },
  },
  '/api/v1/workloads/overview': {
    active_run: null,
    history: [
      {
        id: 'wl-demo1234',
        scenario: 'steady',
        status: 'completed',
        target_url: 'http://127.0.0.1:8080',
        concurrent_users: 6,
        spawn_rate: 3,
        duration_sec: 15,
        seed: 42,
        background_jobs: ['cpu_intensive'],
        background_intensity: 1,
        active_users: 0,
        request_count: 120,
        error_count: 0,
        failure_rate: 0,
        throughput_rps: 8.2,
        avg_latency_ms: 19.4,
        p95_latency_ms: 38.0,
        per_class: {
          checkout: {
            requests: 20,
            failures: 0,
            avg_latency_ms: 35.2,
            p95_latency_ms: 52.0,
            rps: 1.4,
          },
        },
        error_message: null,
        started_at: '2026-12-14T00:00:00Z',
        ended_at: '2026-12-14T00:00:15Z',
        provenance: 'synthetic',
      },
    ],
    scenarios: [
      {
        name: 'steady',
        title: 'Steady E-Commerce Traffic',
        description: 'Constant user load.',
        task_weights: { login: 10, browse: 30, checkout: 12 },
        default_background_jobs: ['cpu_intensive'],
      },
    ],
    limits: {
      max_concurrent_users: 50,
      max_spawn_rate: 20,
      max_duration_sec: 600,
    },
    provenance: 'synthetic',
  },
  '/api/v1/monitoring/overview': {
    window: '5m',
    provenance: 'actual',
    freshness: {
      prometheus_reachable: true,
      prometheus_url: 'http://localhost:9090',
      targets_up: 31,
      targets_down: 0,
      targets_total: 31,
      latest_scrape_age_sec: 3.2,
      fresh: true,
      collected_at: '2026-12-14T00:00:00Z',
      warnings: [],
    },
    cluster_summary: {
      window: '5m',
      total_requests: 250,
      throughput_rps: 5.4,
      mean_latency_ms: 42.1,
      p95_latency_ms: 95.3,
      error_count: 0,
      error_rate: 0,
      provenance: 'actual',
    },
    cluster_cpu_percent: 18.5,
    cluster_memory_percent: 31.2,
    cluster_network_rx_bps: 42000,
    cluster_network_tx_bps: 38000,
    nodes: [
      {
        node: 'agenticsched-worker',
        role: 'worker',
        ready: true,
        cpu_percent: 18.5,
        memory_percent: 31.2,
        memory_used_mb: 5000,
        memory_total_mb: 16000,
        network_rx_bps: 12000,
        network_tx_bps: 10000,
        disk_read_bps: 500,
        disk_write_bps: 1200,
      },
    ],
    pods: [
      {
        pod: 'gateway-abc-123',
        service: 'gateway',
        node: 'agenticsched-worker',
        phase: 'Running',
        ready: true,
        restarts: 0,
        cpu_cores: 0.012,
        memory_mb: 44.2,
        network_rx_bps: 2000,
        network_tx_bps: 2100,
        fs_read_bps: 0,
        fs_write_bps: 0,
      },
    ],
    services: [],
    chains: [
      {
        chain: 'checkout',
        priority_class: 'critical',
        sla_target_ms: 600,
        request_count: 45,
        rps: 1.1,
        mean_latency_ms: 65.0,
        p95_latency_ms: 118.0,
        sla_breached: false,
      },
    ],
    service_edges: [
      {
        source_service: 'gateway',
        target_service: 'cart',
        request_count: 45,
        rps: 1.1,
        error_count: 0,
      },
    ],
    targets: [
      {
        job: 'node-exporter',
        instance: '172.18.0.8:9100',
        health: 'up',
        last_scrape: '2026-12-14T00:00:00Z',
        last_error: null,
        scrape_interval: '10s',
      },
    ],
    history: [
      {
        timestamp: '2026-12-14T00:00:00Z',
        cpu_percent: 18.5,
        memory_percent: 31.2,
        rps: 5.4,
        mean_latency_ms: 42.1,
        p95_latency_ms: 95.3,
        error_rate: 0,
      },
    ],
    alerts: [],
    limitations: ['Infrastructure telemetry from Prometheus.'],
  },
  '/api/v1/interference/overview': {
    provenance: 'actual',
    matrix: {
      rows: ['checkout', 'browse'],
      cols: ['cpu_intensive', 'memory_intensive'],
      cells: [
        {
          target_service: 'checkout',
          interferer: 'cpu_intensive',
          offline_s_ab: 0.24,
          online_s_ab: 0.26,
          effective_s_ab: 0.26,
          sample_count: 18,
          std_dev: 12.1,
          confidence: 'medium',
          provenance: 'actual',
          updated_at: '2026-12-14T00:00:00Z',
        },
      ],
      provenance: 'actual',
    },
    experiments: [
      {
        id: 'exp-demo1',
        name: 'Checkout Contention Sweep',
        status: 'completed',
        target_node: 'agenticsched-worker',
        targets: ['checkout'],
        interferers: ['cpu_intensive'],
        repetitions: 2,
        concurrency: 4,
        measure_sec: 3,
        intensity: 2,
        pairs_completed: 1,
        pairs_total: 1,
        error_message: null,
        started_at: '2026-12-14T00:00:00Z',
        ended_at: '2026-12-14T00:00:10Z',
      },
    ],
    recent_measurements: [],
    ewma_history: [],
    resource_model: {
      sensitivities: [
        {
          service: 'checkout',
          cpu_sensitivity: 0.65,
          memory_sensitivity: 0.45,
          io_sensitivity: 0.35,
          network_sensitivity: 0.55,
          provenance: 'actual',
        },
      ],
      node_contention: [
        {
          node: 'agenticsched-worker',
          services_placed: ['checkout', 'cart'],
          cpu_utilization_pct: 18.0,
          memory_utilization_pct: 31.0,
          predicted_interference_score: 0.14,
          provenance: 'actual',
        },
      ],
      service_estimates: [],
      mae: 0.08,
      rmse: 0.09,
      provenance: 'actual',
    },
    perf_resource_fits: [],
    limitations: ['Unmeasured pairs remain unavailable.'],
  },
  '/api/v1/forecasting/overview': {
    status: 'active',
    data_provenance: 'synthetic',
    actual_monitoring_points_available: 18,
    freshness_age_sec: 4.2,
    latest_runs: [
      {
        id: 'fc-demo1234',
        request_class: 'checkout',
        data_source: 'synthetic:flash_sale',
        scenario: 'flash_sale',
        data_provenance: 'synthetic',
        horizon_steps: 12,
        step_seconds: 30,
        seed: 42,
        total_points: 150,
        train_points: 90,
        val_points: 30,
        test_points: 30,
        missing_points_filled: 0,
        best_model: 'holt_winters',
        status: 'completed',
        note: 'Controlled synthetic trace',
        created_at: '2026-12-14T00:00:00Z',
        evaluations: [
          {
            run_id: 'fc-demo1234',
            request_class: 'checkout',
            model_name: 'holt_winters',
            status: 'evaluated',
            rmse: 0.3124,
            mae: 0.241,
            mape_percent: 6.45,
            mape_zero_skipped: 0,
            params: { alpha: 0.4, beta: 0.1 },
            reason: null,
            evaluated_at: '2026-12-14T00:00:00Z',
          },
        ],
      },
    ],
    evaluations: [],
    history: [],
    notes: [],
  },
  '/api/v1/forecasting/series/checkout': {
    run: {
      id: 'fc-demo1234',
      request_class: 'checkout',
      data_source: 'synthetic:flash_sale',
      scenario: 'flash_sale',
      data_provenance: 'synthetic',
      horizon_steps: 12,
      step_seconds: 30,
      seed: 42,
      total_points: 150,
      train_points: 90,
      val_points: 30,
      test_points: 30,
      missing_points_filled: 0,
      best_model: 'holt_winters',
      status: 'completed',
      note: null,
      created_at: '2026-12-14T00:00:00Z',
      evaluations: [],
    },
    model_name: 'holt_winters',
    evaluation: null,
    points: [
      {
        step_index: 1,
        timestamp: '2026-12-14T00:00:00Z',
        split: 'test',
        actual_rps: 4.1,
        predicted_rps: 4.0,
        lower_95: null,
        upper_95: null,
      },
    ],
  },
  '/api/v1/optimization/overview': {
    readiness: {
      ready: true,
      kubernetes_reachable: true,
      prometheus_reachable: true,
      worker_nodes_available: 3,
      services_count: 14,
      interference_measured_cells: 14,
      interference_total_cells: 24,
      forecast_classes_ready: 5,
      perf_resource_suitable_count: 1,
      pymoo_available: true,
      scipy_milp_available: true,
      ortools_available: false,
      ortools_note: 'HiGHS MILP active',
      data_provenance: 'actual',
      warnings: [],
    },
    latest_run: {
      id: 'opt-demo9999',
      scenario: 'flash_sale',
      algorithm: 'compare_all',
      data_source: 'actual_cluster',
      data_provenance: 'actual',
      status: 'completed',
      feasible: true,
      seed: 42,
      population_size: 32,
      generations: 25,
      runtime_ms: 412.5,
      pareto_count: 1,
      weights_used: { sla: 0.35, interference: 0.25, balance: 0.15, cost: 0.15, migration: 0.1 },
      headroom_fraction: 0.1,
      migration_budget: null,
      demand_rps: { checkout: 12.0 },
      selected_recommendation: {
        solution_key: 'nsga2-p1',
        source_algorithm: 'nsga2',
        is_selected: true,
        is_pareto: true,
        feasible: true,
        constraint_violations: [],
        objectives: { j_sla: 0.082, j_intf: 0.145, j_bal: 0.012, j_cost: 0.095, j_mig: 3.0 },
        weighted_compromise_score: 0.11,
        checkout_latency_ms: 194.2,
        sla_violation_rate: 0.0,
        chain_latencies_ms: { checkout: 194.2 },
        total_replicas: 18,
        total_migrations: 2,
        interference_coverage_pct: 58.3,
        unmeasured_pairs_count: 10,
        node_allocations: [],
        service_allocations: [],
        selection_rationale: 'Pareto compromise across SLA and interference.',
      },
      pareto_solutions: [
        {
          solution_key: 'nsga2-p1',
          source_algorithm: 'nsga2',
          is_selected: true,
          is_pareto: true,
          feasible: true,
          constraint_violations: [],
          objectives: { j_sla: 0.082, j_intf: 0.145, j_bal: 0.012, j_cost: 0.095, j_mig: 3.0 },
          weighted_compromise_score: 0.11,
          checkout_latency_ms: 194.2,
          sla_violation_rate: 0.0,
          chain_latencies_ms: { checkout: 194.2 },
          total_replicas: 18,
          total_migrations: 2,
          interference_coverage_pct: 58.3,
          unmeasured_pairs_count: 10,
          node_allocations: [],
          service_allocations: [],
          selection_rationale: 'Pareto compromise across SLA and interference.',
        },
      ],
      baseline_comparisons: [
        {
          algorithm: 'nsga2',
          feasible_rate: 1.0,
          runs_count: 1,
          runtime_ms_mean: 350.0,
          runtime_ms_std: 0.0,
          j_sla_mean: 0.082,
          j_sla_std: 0.0,
          j_intf_mean: 0.145,
          j_bal_mean: 0.012,
          j_cost_mean: 0.095,
          j_mig_mean: 3.0,
          checkout_latency_ms_mean: 194.2,
          sla_violation_rate_mean: 0.0,
          total_replicas_mean: 18.0,
          total_migrations_mean: 2.0,
          notes: null,
        },
      ],
      infeasibility_reasons: [],
      warnings: [],
      assumptions: [],
      proposal_only: true,
      created_at: '2026-12-14T00:00:00Z',
    },
    history: [],
    nodes_preview: [],
    meta: { proposal_only: true },
  },
  '/api/v1/agent/overview': {
    supervisor: {
      status: 'active',
      agent_mode: 'approval_required',
      decision_mode: 'deterministic_fallback',
      llm_provider: 'rule_fallback',
      llm_key_configured: false,
      llm_operational: false,
      fallback_active: true,
      autonomous_execution_enabled: false,
      latest_decision_id: 'dec-demo1',
      latest_situation: 'flash_sale_spike',
      pending_recommendations_count: 1,
      latest_confidence: 'moderate_evidence',
      message: 'Active in deterministic fallback mode',
    },
    current_assessment: {
      situation_type: 'flash_sale_spike',
      severity: 'warning',
      confidence_level: 'moderate_evidence',
      affected_services: ['gateway', 'checkout'],
      relevant_classes: ['checkout', 'cart'],
      detected_risks: ['Flash-sale burst requires checkout protection'],
      evidence_reasons: ['Kubernetes cluster connected'],
      data_provenance: 'actual',
      freshness_sec: 1.5,
      observations: [],
    },
    latest_decision: {
      id: 'dec-demo1',
      idempotency_key: null,
      trigger: 'manual_operator',
      scenario: 'flash_sale',
      decision_mode: 'deterministic_fallback',
      llm_provider: 'rule_fallback',
      llm_model: null,
      status: 'completed',
      situation_type: 'flash_sale_spike',
      severity: 'warning',
      confidence_level: 'moderate_evidence',
      affected_services: ['gateway', 'checkout'],
      relevant_classes: ['checkout'],
      workflow_steps: [
        {
          step: 'observation_and_assessment',
          status: 'completed',
          detail: 'Flash-sale spike assessed safely',
        },
      ],
      candidate_comparisons: [],
      warnings: [],
      summary: 'Deterministic fallback decision ready',
      explanation: 'Protect checkout capacity under flash sale.',
      started_at: '2026-12-14T00:00:00Z',
      completed_at: '2026-12-14T00:00:04Z',
      observations: [],
      tool_calls: [
        {
          step_order: 1,
          tool_name: 'get_cluster_status',
          input_payload: {},
          output_payload: { reachable: true },
          status: 'ok',
          duration_ms: 8.4,
          error_message: null,
          called_at: '2026-12-14T00:00:01Z',
        },
      ],
      recommendation: {
        id: 'rec-demo1',
        decision_id: 'dec-demo1',
        status: 'awaiting_review',
        action_type: 'protect_checkout',
        optimization_run_id: 'opt-demo9999',
        solution_key: 'nsga2-p1',
        feasible: true,
        validation_passed: true,
        confidence_level: 'moderate_evidence',
        checkout_latency_ms: 194.2,
        sla_violation_rate: 0.0,
        total_replicas: 18,
        total_migrations: 2,
        expected_delta: { service_changes: [] },
        validation_results: [
          { check_name: 'optimization_feasibility', passed: true, detail: 'Feasible' },
        ],
        uncertainty_notes: [],
        rationale: 'Selected feasible checkout protection placement.',
        proposal_only: true,
        expires_at: '2026-12-14T01:00:00Z',
        created_at: '2026-12-14T00:00:04Z',
        reviews: [],
      },
      duplicate_reused: false,
    },
    recommendations: [],
    decision_history: [],
    policies: [],
    activity_timeline: [],
  },
  '/api/v1/scheduling/overview': {
    status: 'active',
    active_policy: {
      active_policy: 'adaptive_priority',
      max_queue_capacity: 64,
      overload_threshold_ratio: 0.75,
      max_wait_ms: 1200,
      max_retries: 2,
      starvation_threshold_ms: 900,
      aging_boost_per_sec: 25,
      protect_checkout: true,
      background_defer_on_overload: true,
      wfq_weights: { checkout: 10, cart: 6, login: 5, search: 4, browse: 4, background: 1 },
    },
    queue: {
      queue_backend: 'rlock_memory',
      redis_connected: false,
      total_depth: 0,
      max_capacity: 64,
      overload_active: false,
      per_class_depth: {},
      queued_items: [],
    },
    provenance: 'simulated',
    total_requests_processed: 4,
    mean_queue_wait_ms: 6.2,
    p95_latency_ms: 42.5,
    admission_rejection_rate: 0.0,
    checkout_sla_compliance_rate: 1.0,
    per_class_metrics: [
      {
        request_class: 'checkout',
        priority: 100,
        submitted: 2,
        completed: 2,
        rejected: 0,
        deferred: 0,
        expired: 0,
        throughput_rps: 25.0,
        mean_wait_ms: 3.1,
        mean_latency_ms: 41.0,
        p95_latency_ms: 42.5,
        failure_rate: 0.0,
      },
    ],
    recent_requests: [
      {
        id: 'req-demo1',
        idempotency_key: null,
        route_path: '/api/v1/checkout',
        request_class: 'checkout',
        chain_id: 'checkout',
        policy_used: 'adaptive_priority',
        priority: 100,
        spoofing_detected: false,
        queue_name: 'q-critical',
        retry_count: 0,
        estimated_cpu_cost: 0.08,
        status: 'completed',
        rejection_reason: null,
        queue_wait_ms: 3.1,
        service_exec_ms: 39.4,
        end_to_end_ms: 42.5,
        target_sla_ms: 600,
        sla_met: true,
        provenance: 'simulated',
        trace: [
          {
            stage: 'parallel_settlement',
            service: 'payment',
            parallel_group: 'checkout-settlement',
            duration_ms: 12.0,
            status: 'ok',
          },
        ],
        arrived_at: '2026-12-14T00:00:00Z',
        deadline_at: '2026-12-14T00:00:01Z',
        completed_at: '2026-12-14T00:00:00Z',
        duplicate_reused: false,
      },
    ],
    recent_decisions: [],
    experiments: [],
    latest_comparison: [
      {
        experiment_id: 'exp-sched-1',
        scenario: 'flash_sale',
        policy: 'adaptive_priority',
        mean_latency_ms: 48.2,
        p95_latency_ms: 91.4,
        p99_latency_ms: 112.0,
        mean_queue_wait_ms: 9.5,
        throughput_rps: 18.4,
        failure_rate: 0.0,
        timeout_rate: 0.0,
        admission_rejection_rate: 0.02,
        checkout_success_rate: 0.985,
        checkout_sla_violation_rate: 0.015,
        priority_satisfaction: 0.99,
        background_completion_rate: 0.85,
        starvation_incidents: 0,
        jains_fairness_index: 0.9412,
        scheduling_overhead_ms: 0.042,
        per_class: {},
        std_summary: {},
      },
    ],
    notes: [],
  },
  '/api/v1/execution/overview': {
    readiness: {
      kubernetes_reachable: true,
      controller_status: 'ready',
      provenance: 'actual',
      pending_approvals: 1,
      active_executions: 0,
      succeeded_executions: 1,
      failed_executions: 0,
      rolled_back_executions: 0,
      policy: {
        allowed_namespaces: ['ecommerce'],
        allowed_deployments: ['recommendation', 'gateway'],
        min_replicas: 1,
        max_replicas: 5,
        max_replica_increase_per_op: 2,
        max_replica_decrease_per_op: 2,
        protected_min_checkout_replicas: 1,
        max_concurrent_executions: 1,
        execution_timeout_sec: 30,
        rollout_timeout_sec: 45,
        cooldown_sec: 15,
        headroom_fraction: 0.15,
        rollback_latency_threshold_ms: 600,
        plan_ttl_sec: 600,
      },
      notes: [],
    },
    plans: [],
    runs: [],
    rollbacks: [],
    audits: [],
  },
  '/api/v1/orchestration/overview': {
    status: 'active',
    policy: {
      control_mode: 'observe_only',
      periodic_interval_sec: 60,
      cooldown_sec: 30,
      min_observation_sec: 10,
      hysteresis_cpu_delta_pct: 8,
      hysteresis_latency_delta_ms: 40,
      min_improvement_ratio: 0.05,
      max_actions_per_hour: 6,
      rollback_cooldown_sec: 60,
      max_concurrent_cycles: 1,
    },
    provenance: 'synthetic',
    active_cycles: 0,
    completed_cycles: 1,
    interrupted_recovered: 0,
    latest_cycle: null,
    cycles: [],
    experiments: [],
    latest_comparison: [
      {
        experiment_id: 'oexp-demo1',
        scenario: 'flash_sale',
        strategy: 'full_adaptive_orchestration',
        sample_count: 3,
        checkout_success_mean: 0.991,
        checkout_success_std: 0.004,
        p95_latency_mean_ms: 142.5,
        p95_latency_std_ms: 8.2,
        p99_latency_mean_ms: 185.0,
        sla_violation_rate_mean: 0.009,
        throughput_rps_mean: 24.5,
        jains_fairness_mean: 0.9612,
        starvation_incidents_mean: 0.0,
        resource_efficiency_score: 0.91,
        interference_score: 0.04,
        scaling_actions_count: 1.0,
        execution_overhead_ms: 185.0,
        stability_score: 0.96,
        rollback_count: 0.0,
      },
    ],
    notes: [],
  },
}

function renderAt(path: string) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={qc}>
      <ThemeProvider>
        <MemoryRouter initialEntries={[path]}>
          <AppRoutes />
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  )
}

describe('AgenticSched Phase 1 Frontend', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        const match = Object.keys(mockResponses).find((k) => url.split('?')[0].endsWith(k))
        if (match) {
          return new Response(JSON.stringify(mockResponses[match]), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          })
        }
        return new Response(
          JSON.stringify({
            module: 'workloads',
            title: 'Workload Generator',
            target_phase: 3,
            status: 'pending_phase',
            data_provenance: 'unavailable',
            message: 'Pending Phase 3',
            planned_capabilities: ['Scenario traffic'],
            items: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        )
      }),
    )
  })

  it('registers all 15 navigation sections in the sidebar', () => {
    renderAt('/')
    expect(NAVIGATION_ITEMS).toHaveLength(15)
    for (const item of NAVIGATION_ITEMS) {
      expect(screen.getAllByText(item.label).length).toBeGreaterThan(0)
    }
  })

  it('renders Overview with real status and honest unavailable cluster telemetry', async () => {
    renderAt('/')
    await waitFor(() => {
      expect(screen.getByText('Platform Overview')).toBeInTheDocument()
    })
    expect(screen.getByText('Healthy')).toBeInTheDocument()
    expect(screen.getByText('Connected')).toBeInTheDocument()
    expect(screen.getByText('Unreachable')).toBeInTheDocument()
  })

  it('renders live telemetry and Platform Subsystems readiness on Overview', async () => {
    renderAt('/')
    await waitFor(() => {
      expect(screen.getByText('Platform Subsystems')).toBeInTheDocument()
    })
    expect(screen.getByText('5.40 RPS')).toBeInTheDocument()
    expect(screen.getByText('118.0 ms')).toBeInTheDocument()
    expect(screen.getByText('31 / 31 UP')).toBeInTheDocument()
    expect(screen.getByText('E-Commerce Service Mesh')).toBeInTheDocument()
    expect(screen.getByText('Not Deployed')).toBeInTheDocument()
  })

  it('shows unavailable telemetry honestly when Prometheus is offline', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const cleanUrl = String(input).split('?')[0]
        if (cleanUrl.endsWith('/api/v1/monitoring/overview')) {
          return new Response(
            JSON.stringify({
              ...(mockResponses['/api/v1/monitoring/overview'] as Record<string, unknown>),
              provenance: 'unavailable',
              freshness: {
                prometheus_reachable: false,
                prometheus_url: 'http://127.0.0.1:9090',
                targets_up: 0,
                targets_down: 0,
                targets_total: 0,
                latest_scrape_age_sec: null,
                fresh: false,
                collected_at: '2026-12-14T00:00:00Z',
                warnings: ['Prometheus offline'],
              },
              cluster_summary: {
                window: '5m',
                total_requests: 0,
                throughput_rps: null,
                mean_latency_ms: null,
                p95_latency_ms: null,
                error_count: 0,
                error_rate: null,
                provenance: 'unavailable',
              },
              chains: [],
            }),
            { status: 200, headers: { 'Content-Type': 'application/json' } },
          )
        }
        const match = Object.keys(mockResponses).find((k) => cleanUrl.endsWith(k))
        return new Response(JSON.stringify(match ? mockResponses[match] : {}), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      }),
    )

    renderAt('/')
    await waitFor(() => {
      expect(screen.getByText('Platform Subsystems')).toBeInTheDocument()
    })
    expect(screen.getAllByText('— Unavailable').length).toBe(4)
  })

  it('renders error state gracefully when backend fails', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response('Server error', { status: 500 })),
    )
    renderAt('/')
    await waitFor(() => {
      expect(screen.getByText('Backend control plane unreachable')).toBeInTheDocument()
    })
  })

  it('navigates to Settings and validates weight sum client-side', async () => {
    const user = userEvent.setup()
    renderAt('/settings')
    await waitFor(() => {
      expect(screen.getByText('Platform Settings')).toBeInTheDocument()
    })

    const slaInput = screen.getByLabelText(/w1 — SLA Violation/i)
    await user.clear(slaInput)
    await user.type(slaInput, '0.9')
    await user.click(screen.getByRole('button', { name: /Save Platform Settings/i }))

    expect(screen.getByText(/Objective weights must sum to 1\.00/i)).toBeInTheDocument()
  })

  it('renders Workload Management UI and validates user cap client-side', async () => {
    const user = userEvent.setup()
    renderAt('/workloads')
    await waitFor(() => {
      expect(screen.getByText('Workload Management')).toBeInTheDocument()
    })
    expect(screen.getByText('wl-demo1234')).toBeInTheDocument()

    const usersInput = screen.getByLabelText(/Concurrent Users/i)
    await user.clear(usersInput)
    await user.type(usersInput, '99')
    await user.click(screen.getByRole('button', { name: /Start Workload/i }))

    expect(screen.getByText(/Concurrent users must be between 1 and 50/i)).toBeInTheDocument()
  })

  it('renders Live Monitoring telemetry and Prometheus target summary', async () => {
    renderAt('/monitoring')
    await waitFor(() => {
      expect(screen.getByText('Live Monitoring & Observability')).toBeInTheDocument()
    })
    expect(screen.getByText('Prometheus UP')).toBeInTheDocument()
    expect(screen.getByText('Targets: 31/31 UP')).toBeInTheDocument()
    expect(screen.getByText('gateway-abc-123')).toBeInTheDocument()
  })

  it('renders Interference Analysis heatmap and experiment history', async () => {
    renderAt('/interference')
    await waitFor(() => {
      expect(
        screen.getByRole('heading', { level: 1, name: 'Interference Analysis' }),
      ).toBeInTheDocument()
    })
    expect(screen.getAllByText('26.0%').length).toBe(2)
    expect(screen.getByText('Checkout Contention Sweep')).toBeInTheDocument()
  })

  it('renders Load Forecasting engine comparison and series chart', async () => {
    renderAt('/forecasting')
    await waitFor(() => {
      expect(
        screen.getByRole('heading', { level: 1, name: 'Load Forecasting Engine' }),
      ).toBeInTheDocument()
    })
    expect(screen.getAllByText('holt_winters').length).toBe(2)
    expect(screen.getByText('0.3124')).toBeInTheDocument()
    expect(screen.getByText('6.45%')).toBeInTheDocument()
  })

  it('renders Mathematical Optimization Engine Pareto workspace and rationale', async () => {
    renderAt('/optimization')
    await waitFor(() => {
      expect(
        screen.getByRole('heading', { level: 1, name: 'Mathematical Optimization Engine' }),
      ).toBeInTheDocument()
    })
    expect(screen.getByText('194.2 ms')).toBeInTheDocument()
    expect(screen.getByText('Constraints Satisfied')).toBeInTheDocument()
    expect(screen.getByText(/Pareto compromise across SLA and interference/i)).toBeInTheDocument()
  })

  it('renders Agentic AI Supervisor assessment, fallback badge, and review workflow', async () => {
    renderAt('/agentic-ai')
    await waitFor(() => {
      expect(
        screen.getByRole('heading', { level: 1, name: 'Agentic AI Supervisor' }),
      ).toBeInTheDocument()
    })
    expect(screen.getByText('Deterministic Fallback Active')).toBeInTheDocument()
    expect(screen.getByText('get_cluster_status')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Approve Proposal/i })).toBeInTheDocument()
  })

  it('renders Request Scheduling Engine queue, trace, and fairness benchmark', async () => {
    renderAt('/scheduling')
    await waitFor(() => {
      expect(screen.getByText('0 / 64')).toBeInTheDocument()
    })
    expect(
      screen.getByRole('heading', { level: 1, name: 'Request-Level Scheduling Engine' }),
    ).toBeInTheDocument()
    expect(screen.getByText('0.9412')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Run 5-Policy Benchmark/i })).toBeInTheDocument()
  })

  it('renders Execution Control Center overview and plan controls', async () => {
    renderAt('/execution')
    await waitFor(() => {
      expect(screen.getByText('Controller ready')).toBeInTheDocument()
    })
    expect(
      screen.getByRole('heading', { level: 1, name: 'Execution Control Center' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Create Execution Plan/i })).toBeInTheDocument()
  })

  it('renders Adaptive Orchestration & Evaluation center', async () => {
    renderAt('/experiments')
    await waitFor(() => {
      expect(screen.getByText('0.9612')).toBeInTheDocument()
    })
    expect(
      screen.getByRole('heading', { level: 1, name: 'Adaptive Orchestration & Evaluation' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Run 4-Strategy Benchmark/i })).toBeInTheDocument()
  })

  it.each(NAVIGATION_ITEMS.map((item) => [item.label, item.path]))(
    'renders route %s (%s) without runtime errors',
    async (_label, path) => {
      renderAt(path)
      await waitFor(() => {
        expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument()
      })
    },
  )
})
