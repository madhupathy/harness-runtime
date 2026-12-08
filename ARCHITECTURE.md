# Reference runtime
Model provider -> bounded execution loop -> bound capability registry -> external policy check -> pre-action checkpoint -> tool -> post-action checkpoint -> next turn.
Only explicitly authorized tools are presented. A failed tool call leaves an inflight state that requires reconciliation. No automatic retry. Local checkpoints are atomic but not a distributed transaction or a durable workspace. The runtime depends on the profiler record schema; the profiler never depends on this runtime.
Target modules: packaging/versioning, orchestration and multi-agent, context engineering, skills/MCP, isolated execution, policy enforcement, durability and telemetry. Start with a single loop and grow only with evidence.
