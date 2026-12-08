# Roadmap
- [x] Model protocol, single loop, tool binding, budget, checkpoints, offline demo.
- [x] Versioned package manifest, configuration fingerprint, local checkpoint writer lock, fresh-run profiler bridge, provider token aggregation, context/checkpoint/policy timing.
- [x] Local static DAG supervisor, bounded parallel workers, per-node checkpoints and dependency failure propagation.
- [x] Experimental OpenAI-compatible and Docker adapters (not live-tested).
- [ ] Full schema and per-action policy enforcement, immutable signed packages, model adapter identity verification, context compaction.
- [ ] Streaming, hard model/tool deadlines, recovery telemetry across attempts.
- [ ] Sandbox lifecycle and isolation tests, workspace durability, approval and secrets broker.
- [ ] Dynamic delegation, registry service, MCP and skills, durable event journal, distributed recovery.
