# Local multi-agent supervision

LocalSupervisor executes a trusted GraphPlan (static DAG) with a bounded thread pool and per-node Harness instances from trusted factories. Every NodeSpec binds a package digest and explicit dependency list. Cycles and missing nodes are rejected before execution. Independent nodes execute concurrently, dependent nodes receive predecessor results as untrusted data, and failures skip downstream nodes. Completion is not independent verification.

The graph digest and per-node checkpoints allow explicit resume of the same graph; completed nodes return persisted results, uncertain tool effects remain blocked. No distributed leases, dynamic LLM delegation, automatic retries, exactly-once guarantees, or hard interruption of blocking adapters. Factories and capability implementations must be trusted and fresh; local supervisor disallows the privileged action switch. Local files contain task/results, and are for approved synthetic data. No untrusted multi-tenant workload.

See tests/test_orchestrator.py for fan-out/join, failure isolation, concurrency and recovery examples.
