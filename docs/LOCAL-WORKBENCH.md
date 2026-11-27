# Local second-brain workbench (initial slice)

Run `node agent/workbench.mjs` from this checkout and open
`http://127.0.0.1:8842`. Set `SECONDBRAIN_WORKBENCH_PORT` to choose a port.
The process binds IPv4 loopback, serves GET requests only and rejects requests
with an Origin header or a non-local Host. It does not start automatically.

The view inventories skill metadata from installed local roots and plugin
cache roots, deduplicating identical real paths. Search is exact-token ranking;
it is a discovery aid, not a semantic relevance guarantee. Read the selected
skill before using it, and apply resource-placement and authorization rules.
The catalog is derived at request time; it does not install, execute or modify
skills. It currently requires a one-line name and description in YAML
frontmatter and does not index every possible skill format.

The vault panel checks whether the two configured vault roots exist and reads
the existing bridge SQLite snapshot metadata read-only. Snapshot age is not
proof of live vault coverage. The workbench does not refresh an index, scan
the vaults, connect to a relay, or write memory. All four agent statuses are
explicitly unverified here. The hosted ChatGPT relay and its local poller have
not been restored by this change.

`server/local-skills-mcp.mjs` offers `discover_skills` and
`skill_catalog_status` over local stdio, using the existing server package's
MCP SDK and Zod dependencies. It does not invoke the hosted relay. A client
must register it and reload its MCP configuration. Registration is not proof
that an agent will autonomously use the result.

Run bounded local checks:

```sh
node --test agent/test-workbench.mjs server/test-local-skills.mjs
node --test agent/test-agent-unit.mjs
```

Still required for the overall goal: accessible and fresh knowledge retrieval
across the two vaults under Orion placement, a traceable learning and promotion
workflow, real per-agent end-to-end read/write receipts including ChatGPT and
Claude, a truthful visual presentation of those receipts, and rendered UI
verification. No GitHub Actions or cloud deployment is required or authorized.
