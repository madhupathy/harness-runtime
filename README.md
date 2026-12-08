# Harness Runtime

Experimental single-process reference agent harness. It demonstrates model abstraction, scoped capabilities, execution budgets, checkpointing and an isolated Bash prototype. It is not production ready.

Clone harness-profiler alongside this repository, then install with `python -m pip install -e ../harness-profiler -e .`. Run `harness-runtime` for a scripted offline demo. No provider credentials needed.

Do not connect production tools or expose the Docker prototype to untrusted tenants. See SECURITY.md and ARCHITECTURE.md.
