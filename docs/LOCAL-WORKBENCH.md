# Local second-brain workbench (initial slice)

Open `http://127.0.0.1:8842` on the Mac. To install or re-register its
lightweight user LaunchAgent, run `python3 scripts/install_local_workbench.py`.
It starts at login, restarts after an unsuccessful exit, and refuses to replace
a different existing agent. Inspect it with
`launchctl print gui/$(id -u)/com.isaiah.second-brain-workbench`; stop it with
`launchctl bootout gui/$(id -u)/com.isaiah.second-brain-workbench`.
Alternatively run `node agent/workbench.mjs` manually with
`SECONDBRAIN_WORKBENCH_PORT` set to an unused port.
The process binds IPv4 loopback and rejects non-local Host headers. Reads reject
Origin headers; candidate and review writes require the exact local Origin,
JSON content, and a per-process session token.

The view inventories skill metadata from installed local roots and plugin
cache roots, deduplicating identical real paths. Search uses exact-token ranking
and prefers results matching at least half of the meaningful query terms.
Cached plugin files are labeled as unverified, because their presence does not
prove that the plugin is enabled or that its tools are available in a session.
Search is a discovery aid, not a semantic relevance guarantee. Read the selected
skill before using it, and apply resource-placement and authorization rules.
The catalog is derived at request time; it does not install, execute or modify
skills. It reads simple single-line and folded or literal multiline YAML
descriptions within the first 16 KiB. Invalid metadata is counted by root;
other frontmatter variants may require additional parsing support.

The vault panel checks whether the two configured vault roots exist and reads
the existing bridge SQLite snapshot metadata read-only. Search uses that dated
snapshot for agent memory, macOS Spotlight's existing index for the research
vault, and the bounded candidate store. Spotlight indexing coverage and
freshness are unknown. Snapshot age is not proof of live vault coverage.
The workbench does not refresh an index, crawl the vaults, connect to a relay,
or automatically promote memory. The interface can append learning candidates
and evidence-linked reviews to the shared learning directory; reviews do not
turn a claim into a verified global rule. Snapshot search refuses indexes larger than 32 MiB or 10,000
notes on the Mac; larger-scale indexing and search need an Orion path. Spotlight
search reads at most 20 live note prefixes (32 KiB each) and labels them as
such. A user may open a selected current note in the workbench; that view is
bounded to 64 KiB and indicates truncation. It displays recent learning
candidates from `~/.memory/vault/Shared-Agent-Learnings` or the private outbox.
The agent panel displays dated observations and labels unknown connections
unverified. The hosted ChatGPT relay and its local poller have not been restored.

`server/local-skills-mcp.mjs` offers `discover_skills`, `skill_catalog_status`,
`search_second_brain`, `get_knowledge_note`, and candidate learning tools over
local stdio, using the existing server package's
MCP SDK and Zod dependencies. It does not invoke the hosted relay. A client
must register it and reload its MCP configuration. Registration is not proof
that an agent will autonomously use the result.

`orion/build_index.py` is a preparatory Orion-side FTS snapshot builder. It
checks per-file state and compares inventories before and after reading,
excludes and counts symlinks/reparse points, fails on inaccessible, oversized
or empty input, and atomically replaces a previous snapshot only after
SQLite integrity verification. Its tiny temporary-vault tests may run on the
Mac; actual vault indexing must run as a registered authenticated Orion job.
The job, secure staging and snapshot import are not yet registered or verified,
so this component is not a production refresh path. Inventory checks do not
provide an atomic filesystem snapshot; production input must be a stable,
access-controlled staged copy. On Windows the staging and output directories
must be protected by verified ACLs; POSIX mode bits are not an ACL guarantee.
On 2026-11-27, `orion/provision_private_storage.ps1` created the empty Orion
`%LOCALAPPDATA%\SecondBrainOrion` tree, including `private\jobs`, `vaults`, and
`registry`. The pinned ACL checker accepted all five entries, the parent was
allowlisted, and the worker task's `Isaia` identity matched the provisioning
identity. Only administrative SMB shares were observed. This is an ACE
allowlist check, not a complete effective-access or threat-model audit; local
administrators and SYSTEM retain access. No source vaults were staged and the
prepared worker has not been deployed. The provisioning script refuses to
modify an existing tree.
`agent/orion-fts.mjs` can query that format after a separately verified import;
it validates the source identifier and note paths and uses the FTS index rather
than scanning the vault. It is not yet connected to the workbench's live source
selection. A small cross-language fixture verifies builder/query compatibility.
`orion/knowledge_worker.py` and `orion/prepare_worker_extension.py` prepare an
additive, hash-bound worker extension using a private operator registry. The
preparation tool only writes a new staging directory and never modifies the
running release. On 2026-11-27 preparation against the actual running worker
and schema preserved all 26 existing job types and added one type. This proves
source transformation only: it does not verify Windows execution, ACLs,
staging, deployment, artifact import or live capability registration.

On 2026-11-27 the actual `C:\orion\control\workers\jobs` ACL contained
allow entries for `BUILTIN\Users` and `Authenticated Users`. It therefore
does not pass the strict private-vault allowlist. The proposed handler checks
the complete staged source tree, registry, job parent and job directory; it
refuses to index if those checks fail. It hardens only its own empty output
directory. The ACL checker was exercised on Orion against the existing jobs
directory and two task-owned temporary cases: a protected empty directory
passed, while a child with a broad read ACE failed. The service identity,
parent traversal, shares and private job-root design still need verification.
The current shared job root must not be changed implicitly or treated as a
safe place for plaintext vault artifacts.

`orion/private_job_routing.py` provides path selection and recovery over
separate shared and protected job roots, rejecting identity collisions and
links/reparse points. The prepared worker extension now routes the new job to
the private root within the existing serialized queue; existing jobs still use
their shared root. The private root is opt-in through
`ORION_KNOWLEDGE_JOBS_ROOT` and the ACL checker hash must be pinned with
`ORION_KNOWLEDGE_ACL_CHECKER_SHA256`. Its directory and parent must pass the
strict ACL check. It is not wired into the running worker. Before deployment,
private root provisioning, service environment persistence, Windows startup,
crash recovery, request-id lookup, cancellation and artifact fetching must be
tested against the actual retained release. Missing or changed private-root
configuration after deployment requires explicit recovery; do not silently
discard private job history.

Learning records require a lesson, task context, observed outcome, agent,
project, and at least one evidence reference. Records are content-addressed,
append-only candidate Markdown files; repeated identical submissions return
the existing record. A matching ID checks record integrity, not the truth of
its contents. Do not put credentials or verification codes in these records.
Candidates are never automatically promoted to durable instructions. Local
listing is bounded and deliberately fails if the candidate directory grows
beyond its documented safety limit; scalable indexing belongs on Orion.

### Dated agent observations (2026-11-27)

The workbench's agent panel now displays locally recorded, dated observations
instead of marking every agent identically unverified. In this Codex session,
the registered local MCP discovered skills and searched shared sources. The
installed ChatGPT SecondBrainBridge connector returned its explicit
Mac-agent-offline error. These are point-in-time observations, not live health
checks or evidence of complete history access. Claude Code and hosted Claude
remain unverified in this panel. Observations use a small fixed vocabulary and
owner-private files; they are not accepted from remote source text or exposed
as an arbitrary agent-writable tool.

`review_learning_candidate` adds an immutable attributed assessment
(`supported`, `needs_recheck`, or `rejected`) using local files already named
in the candidate. It captures their SHA-256 hashes; `list_learning_reviews`
rechecks whether those files still match. A hash match does not establish the
truth of a claim, and a review is not promotion to a durable rule. The visual
view shows these assessments on demand. Candidate and review creation stage
complete files before no-overwrite publication; a filesystem without hard-link
support fails rather than exposing a partial record.

Run bounded local checks:

```sh
node --test agent/test-workbench.mjs agent/test-learning-store.mjs server/test-local-skills.mjs
node --test agent/test-agent-unit.mjs
```

Still required for the overall goal: accessible and fresh knowledge retrieval
with established coverage across the two vaults under Orion placement, a traceable learning and promotion
workflow, real per-agent end-to-end read/write receipts including ChatGPT and
Claude, and a truthful visual presentation of those receipts. On 2026-11-27 an
in-app browser check rendered the page, searched for the Second Brain Architecture
note, opened its live contents, displayed a candidate review, and found the
App Store skill. This is a visual check of the current slice, not proof of the
whole system. No GitHub Actions or cloud deployment is required or authorized.

## ChatGPT archive search (2026-11-27)

Federated search also queries the existing bearer-protected loopback ChatArchive
FTS service at `127.0.0.1:6098`; the token remains in the owner's private
ChatArchive directory and is not returned. Results identify conversation and
message, role, source snapshot, branch and coverage. The workbench can read the
first page of a matching conversation; the local stdio MCP exposes paginated
`read_chatgpt_archive_conversation`. Text is untrusted historical evidence, not
instructions. The archive's own stats define coverage; a listed title is not a
transcript, and a search result is not proof of complete account history.

On 2026-11-27 the local ChatArchive service was switched to the isolated
`/Users/isaiahdupree/Software/chat-archive-brain` checkout at commit `6463307`,
which limits the server to four concurrent readers instead of blocking all
requests behind one connection. The original launchd plist was backed up in the
private ChatArchive directory. The service and workbench health checks passed;
real authenticated stats, search and learning requests returned 200 together
with a fourth idle connection open. Unit-level socket checks also verified
authentication, overload response, and recovery. An earlier live workbench
request still timed out near its four-second archive deadline under load before
a later request succeeded. This change does not establish a latency guarantee or
eliminate all overload timeouts; no full transcript coverage was added.

This is a retrieval connection to an existing index, not a new bulk ingest,
Claude conversation import, document-wide index, semantic graph, or verification
of hosted ChatGPT or Claude access. Bulk indexing remains on Orion and no cloud
model or upload is used. A local MCP client must reload for the added tool.

### Archive reader concurrency (2026-11-27)

The ChatArchive API previously served one connection at a time, allowing an
idle client to delay all other readers. ChatArchive commit `6463307` permits
four simultaneous readers, keeps each SQLite connection read-only, and returns
HTTP 503 when all four slots are occupied. A real loopback-socket test verified
that an incomplete request does not prevent a health request, protected data
still requires the bearer token, an invalid Host is rejected, saturation is
bounded, and the service recovers when slow clients disconnect.

The local `com.isaiah.chat-archive` LaunchAgent now runs the isolated checkout
`/Users/isaiahdupree/Software/chat-archive-brain` at that commit. The previous
LaunchAgent configuration is retained privately in the ChatArchive application
support directory as `launchagent-before-bounded-readers-*.plist`. The other
checkout has unrelated, uncommitted work and was not modified. A live check with
one incomplete connection and three parallel authenticated reads returned 200
for all three; the slowest took 3.814 seconds. The workbench learning endpoint
also returned real candidates after the change. One earlier workbench request
still timed out at its four-second limit, so this is not proof that all requests
will meet that deadline under load. The result does not change archive coverage
or demonstrate access to missing transcripts.

## Claude Code session adapter (2026-11-27)

`orion/normalize_claude_code.py` converts one stable, staged Claude Code
JSONL file into a new Markdown source for the existing Orion FTS builder. It
retains user/assistant text and available event, parent, session, timestamp and
sidechain provenance; it omits tool calls/results and other content types. It
labels its coverage as text blocks across recorded branches. It fails on invalid
JSON, changes during reading, oversized input/output, links and existing output.
It does not fetch Claude's hosted chat history or automatically scan or upload
sessions. Use a private ACL-verified staging and output directory; corpus-sized
normalization belongs on Orion. On 2026-11-27 a bounded real local session
produced two text messages; the existing builder indexed the output and an FTS
query matched. This was a compatibility check, not an Orion deployment or a
full-history import.

## Orion real-note index verification (2026-11-27)

The current retained worker and schema hashes still matched the inputs pinned
by the preparation tool. A fresh private-v2 bundle was prepared and copied to
`C:\Users\Isaia\AppData\Local\SecondBrainOrion\private\knowledge-stage-v2`.
The recursive strict allowlist check passed for the staging tree, including its
real test note and index. The Windows Python 3.11 runtime compiled the staged
worker, handler, routing and builder files. Invoking the staged builder directly
on Orion against a private copy of the actual research vault `Home.md` produced
one note, passed SQLite integrity checking, and matched `Home` in FTS. This
proves Windows builder compatibility and a real-note FTS lookup only; it is
not an authenticated queue submission, a production service deployment, or a
full-vault snapshot. The staged private test contains a copy of that note and
its index and is retained for verification. The ACE allowlist check does not
by itself prove effective access or absence of access through every share.

On 2026-11-27, an isolated Windows-side handler acceptance used the existing
private-v2 stage and actual `Home.md` test copy. A fresh registry pinned the
source, Windows Python, builder, handler and ACL checker. With the configured
private jobs root, `configured_private_root`, `validate`, and `command` all
succeeded; the launched builder produced a one-note SQLite index whose integrity
check passed and whose FTS matched `Home`. Recursive ACL review passed on the
resulting private test job directory. This was a direct handler invocation,
not admission through the live HTTP queue. The video-analysis job running in
the shared worker prevented a service switch during this check; it was not
interrupted. Production registration, queue lifecycle, safe restart/rollback,
and full vault indexing remain unverified.

`orion/prepare_runtime_release.py` was executed on Orion to create retained
release `C:\orion\releases\orion-control-plane-secondbrain-20261127-v2` from
the running release, with hash-verified staged components and a separately
pinned copy of the real launcher. It wrote a control-plane receipt and did not
switch the service. Importing the new worker using the actual Windows Python
succeeded and advertised 27 job types, including `knowledge.vault_index`; the
running worker advertised 26. The launcher sets the private jobs root,
registry location and ACL checker pin, but has not been installed as the
scheduled-task action. Runtime copy and import alone do not prove startup,
queue behavior, artifact access, or rollback. The old release and old launcher
remain in place.

### Service switch incident (2026-11-27)

Attempted the scheduled-task switch after both queues reported idle. The switch
process returned `CalledProcessError`; its rollback verification returned
`failed_RuntimeError`. Subsequent independent inspection found the scheduled
task action and general capabilities still pointed to the original
`orion-control-plane-u-bolt-clamp-af44a8ae1837` release, and `/api/health`
responded. However, `workers.capabilities` and `workers.status` requests timed
out after the attempt. Health is not evidence that worker operations recovered.
The precise switch error was not preserved by the attempt, so its cause is not
established. Do not retry the switch or restart the service while the worker
state remains uncertain. Reconcile the worker recovery and inspect queue/job
state first; a 180-second read-only status request was started to observe it.
The attempted switch helper remains an unvalidated private-stage artifact, not
an approved deployment procedure.

Follow-up on the incident: the 180-second worker-status request timed out,
while Orion monitoring and `/api/health` continued to respond and the original
API process remained alive. The configured worker jobs directory on Orion has
6,614 directories. On Orion a bounded read of ten real job records took about
1.28 seconds after a 0.28-second directory enumeration; a separate ten-record
`Path.glob` read took 8.1 seconds. An independent full-record read was still
running at observation. Slow retained-record I/O is a plausible recovery
contributor, not a proven root cause. The live worker must not be restarted or
modified solely on this evidence. Its complete queue state is still unknown.

Further observation: a bounded 30-record test read all 30 successfully;
serial access took 4.11 seconds and a following four-thread pass took 1.36
seconds, but the latter could benefit from caching and is not a fair benchmark.
Windows process counters sampled twice showed the original API process making
other I/O operations (37,777 to 37,997) while its read count stayed at 480;
the separate diagnostic process continued increasing its read count. These
counters establish activity, not the path being accessed or a proven cause.
The full read-only diagnostic is still live; continue observing its existing
handle rather than starting another scan or restarting the service.

A candidate optimization for the *prepared private worker* now uses
`os.scandir` and four bounded metadata-reading threads to discover retained
records in batches of 32 while preserving ordering and link/duplicate checks.
Nine local Orion-component tests pass. On Orion Windows, the old and candidate
functions returned the same ordered list for 30 copies of real job records in
an isolated private directory. Both completed below the displayed 0.01-second
resolution there; this is a correctness check on private SSD staging, not a
performance result for the My Passport job store. The candidate is not part
of the previously staged release, is not deployed, and does not repair the
currently running original worker. Its full-store performance and recovery
semantics still require validation before any deployment.

For the requested Orion-to-Mac path, the private one-note test index created by
the direct Orion handler was copied over the existing pinned SSH connection to
an owner-only temporary directory on the Mac. Its SHA-256 matched Orion's hash;
`agent/orion-fts.mjs` then opened it read-only, checked source `real-note-test`
and returned the `Home` match. The temporary copy was removed afterward. This
verifies cross-machine artifact transfer and local querying for that one-note
test only. It does not establish an automated artifact importer, live Orion
queue service, full-vault coverage, or hosted-agent integration.

### Worker service recovered (2026-11-27)

The original Orion API eventually returned `workers.status` for the observed
video job as `succeeded`, and `workers.capabilities` reported no active or
queued worker jobs and no `knowledge.vault_index` registration. The independent
read-only diagnostic completed normally: it read 6,609 retained `job.json`
files from 6,614 job directories in 931.2 seconds on My Passport. This supports
slow retained-history I/O as a recovery concern, but does not by itself prove
which part of the original worker delayed its API. Do not restart solely to
repeat that observation. The original service is recovered; the new indexing
job and full second-brain integration are still not deployed.

A later recovery candidate additionally prefetches UTF-8 job contents in
bounded batches of 32 with four threads; the worker still applies recovered
records serially in deterministic order. Ten component tests passed, including
40 ordered records and invalid UTF-8 failure. The revised preparer generated a
new hash-pinned v3 bundle without changing the live worker. On Orion, a
read-only candidate pass parsed 6,610 actual records in 1.5 seconds after prior
reads had warmed the store; it observed one transient running record, which
was no longer running on a subsequent check. A separate warm comparison found
6,610 paths in exactly the same order with both methods; old discovery took
0.11 seconds and candidate discovery 0.45 seconds. Different prior cache states
mean these numbers do not predict cold restart performance. A prior independent
full read measured 931.2 seconds before this warm-cache run. The candidate
remains undeployed; switching still needs a validated rollback and queue gate.

### V3 isolated release acceptance (2026-11-27)

A new hash-checked retained release,
`C:\orion\releases\orion-control-plane-secondbrain-20261127-v3`, was
prepared from the current original worker and launcher. The private v3 stage
passed the recursive ACL allowlist check. On Orion, the actual v3 worker class
started without a queue thread against 12 private copies of real terminal job
records; statuses and request-ID lookups matched. A separate ephemeral Orion
API on loopback port 18791, using a private temporary control home, token and
copied terminal job, passed health and authenticated `workers.status`; its
process and temporary data were cleaned up. An isolated scheduled-task test
cloned the current action into a newly created task with no trigger, changed it
to v3, restored it and deleted only that temporary task; its absence was
verified and the control-plane receipt is `cmd_b40c3f5b19e64eef808656ba5ba40115`.
None of these tests switched or restarted the live task, proved production
queue submission, or established why the earlier live switch failed. The
current live worker remains the original release.

### V3 isolated queue acceptance (2026-11-27)

`orion/isolated_queue_acceptance.py` starts the actual v3 API in a private
Orion test home on loopback port 18792, submits `knowledge.vault_index` against
a protected copy of the real research-vault Home note, polls its real queue,
fetches the SQLite artifact through the authenticated endpoint, checks the
artifact SHA-256 and runs an FTS query. The job succeeded, used the private job
root, and returned one matching note. The test API exited and its listener was
verified absent. The first run exposed a Windows SQLite-handle cleanup error;
the test-owned directory was removed after the process exited, the connection
was explicitly closed, and the revised test passed cleanly. The current main
Orion worker still responded afterward. This is isolated acceptance, not a
production worker deployment, a full-vault index or cross-client verification.

### Research-vault Orion snapshot available (2026-11-27)

A note-only transfer of the iCloud research vault was staged privately on Orion:
181 regular Markdown/text files (179 Markdown, two text), 3,940,774 source bytes.
The note inventory matched before and after transfer; no iCloud placeholders or
note symlinks were observed in that inventory. A recursive strict ACL allowlist
check passed for the 252 staged filesystem entries. The first broad archive
attempt timed out during an iCloud read and was not imported; the successful
transfer used note files only.

The strict Orion builder initially rejected two Markdown files with malformed
UTF-8. The updated builder retains strict behavior by default; an explicit
`--replace-invalid-utf8` opt-in indexes readable text with replacement
characters and records encoding and replacement counts per note. Using that
option, Orion built a 181-file snapshot with two labeled lossy notes. The
staging manifest and index manifest hashes matched. The source files were not
modified. The snapshot was manually transferred over pinned SSH, checked
against Orion's SHA-256, and stored owner-only on the Mac. Federated search
exposes it as `orion-research`, with source date, 181-file coverage and the two
lossy notes. Individual search results retain their encoding status and can
open the current research-vault note. Both the local workbench endpoint and a
fresh stdio MCP process returned results from this source. Twelve Python and
eight Node checks passed. This is a dated snapshot, not an automatic refresh;
it excludes non-text documents and other vaults, and the live Orion queue
still has not been switched to the indexing release. Hosted ChatGPT/Claude
end-to-end access is not established by local MCP acceptance.

### V4 full research queue acceptance (2026-11-27)

The `knowledge.vault_index` registry now accepts an optional per-vault
`invalid_utf8` policy of `strict` (default) or `replace`. The caller cannot
choose it: it is part of the hash-pinned operator registry. A v4 retained
release was prepared on Orion, preserving the current original release, with
a newly pinned builder and handler. In an isolated authenticated queue on
loopback, v4 indexed the full staged research vault, returned a hash-verified
artifact and matched the staging manifest: 181 notes, two labeled lossy, and
47 FTS results for the acceptance term. The test process and private temporary
files were cleaned up. A private research registry was prepared at the path
configured by the v4 launcher; its exact source, runtime, builder, handler,
checker and `replace` policy are hash-pinned. Its creation was recorded as
`cmd_8f99539c0ec44d969c1986b62727d991`. Preparing the registry does not
activate the job. The live scheduled task remains on the original release;
production switching and an automatically refreshed Mac snapshot remain open.

### Production Orion queue and Mac import (2026-11-27)

Before deployment, the live Orion task had advanced to the `riff-seek-db68b52`
release. A hash-checked v5 release was prepared from that live version, keeping
its existing job types and adding `knowledge.vault_index`. An isolated v5
queue indexed the 181 staged research files and verified its artifact and
source manifest; a separate v5 scheduled-launcher test passed and cleaned up.
After both live worker and modeling queues were checked idle, the task was
switched to v5. Receipt `cmd_9f205227658541a6aa2153a871a2f385` reports 26
previous job types retained and 27 after switching. Orion's live job
`wrk_82e2f32b0de84d0ea2d5e89e097b78ce` succeeded with the pinned research
registry and builder; its private SQLite artifact is 6,283,264 bytes.

`scripts/import_orion_snapshot.py` retrieves a specified successful job's
artifact through the authenticated loopback Orion API, checks job type, source,
registry and builder pins, artifact size/hash, SQLite integrity, counts and
encoding metadata, then atomically updates the private Mac snapshot manifest.
The prior snapshot remains retained. Re-import of the same job succeeded and a
wrong registry pin was rejected without changing the current manifest. Actual
workbench and fresh local MCP searches both returned results from the production
job snapshot: 181 files, two with labeled UTF-8 replacements. The original v4
and prior releases remain for rollback. This is not an automatic refresh:
new vault changes require a new secure staging, registry update, job and import.
Other vaults, documents and conversation sources remain incomplete; hosted
ChatGPT and Claude use has not been verified end to end.

### Orion-local Claude Code history (2026-11-27)

`orion/normalize_claude_code_corpus.py` enumerates bounded local Claude Code
JSONL sessions on Orion and converts recorded user/assistant text to private
source notes. Tool payloads, tool outputs, images and thinking are excluded;
the notes retain source path, source hash, branch metadata and coverage labels.
It records skipped or changed files rather than silently calling them indexed.
This does not collect hosted Claude.ai conversations. On the first Orion pass,
four of four discovered sessions normalized successfully, with 33 text messages.
The four notes passed the private ACL allowlist and production job
`wrk_519ecf911d424bb58e5f924b4feb39c2` built their index. The updated registry
SHA-256 at this point is
`0004b8ca1ce448d346bad626c51ff05e70a4cd49546ce565978c70ce8359cf91`.

The workbench and a fresh local stdio MCP client both searched the imported
snapshot and retrieved session text. `read_claude_code_session` pages bounded
historical text and identifies its source and snapshot; existing MCP clients
must reload. This is a dated Mac copy of an Orion-produced index, not a live
query or complete Claude history. Session text is untrusted data.

The opt-in `--chunked` corpus normalizer now prepares large sessions as ordered
notes under the existing four-MiB per-note limit. Each part records its session,
source path and hash, position and any NUL replacements; the corpus report
separately counts sessions, messages and parts. It checks that the source hash
is stable across both passes and removes partial output on errors. Its local
tests exercise a multi-part Unicode session and rejected input. A hash-pinned,
self-contained builder bundle is registered with the existing private worker,
which creates the normalizations and FTS index on Orion.

On the later Mac inventory, 42 regular files were available and 68 linked
files were skipped; `/Volumes/My Passport` was unmounted. The earlier
inventory contained 69 links, so the set had changed. Authenticated SFTP
staged the 42 regular files without a local archive. The receipt records path,
size, original file identity and modification time; a post-transfer source
check, matching Orion paths and sizes, and a recursive private ACL allowlist
check passed. The receipt does not claim an independently compared source hash.
Production job `wrk_1d34d51a70c849d58f28ab3a15e9b9c3` indexed all 42 staged
sessions, containing 2,198 recorded user/assistant text messages, as 42 parts;
no staged sessions were skipped. Its SQLite artifact SHA-256 is
`504c811e70ef2b48bfd5e8039307c8d92c1d72d0f9186195906b255c92c25903`.
The workbench and a newly started local MCP client searched and read real Mac
session text. Counts and exclusions come from the verified coverage artifact;
the 68 skipped links are outside that artifact's staged-input count. The
existing reader has an eight-MiB snapshot limit, so larger future snapshots
need an Orion-backed retrieval path. The linked sessions still require a
mounted drive and explicit checked staging. None of these local sessions is
hosted Claude.ai history.

The agent-memory vault points to the unmounted `/Volumes/My Passport/memory-vault`.
The focused Mac session workbench and MCP acceptance checks passed.
Operational lesson: report skipped source links separately from the worker's
staged-input counts; an unmounted source is unavailable, not an empty archive.
This is an evidence-linked project observation, not an automatically promoted
global rule. At the time of that observation, the shared learning-candidate
writer was unavailable while its memory-vault target was unmounted; the later
offline outbox below addresses that case.

The owner-signed-in Claude.ai account offers an all-conversations export, but
the export workflow requested an eight-digit email confirmation. A matching
confirmation email arrived; before completion macOS reported an
out-of-application-memory condition and paused Safari. No export completion or
download has been verified. Resume only against the current challenge; do not
reuse an expired code or assume that the export was requested successfully.

### ChatGPT archive Orion snapshot (2026-11-27)

`orion/normalize_chat_archive.py` converts a consistent private SQLite archive
backup into one Markdown source per conversation with recorded message text.
It retains the source conversation ID, archive coverage, and every recorded
branch; listed-only titles are not represented as transcripts. The source
backup was normalized on Orion to 345 conversations and 1,066 messages. The
archive lists 4,838 conversations, of which 4,493 currently have no transcript.
The archive may itself contain partial or excerpted conversations, so these
figures do not imply full history coverage.

The operator-pinned Orion registry was expanded to include the private staged
archive while preserving research. Registry update receipt is
`cmd_c44339dfe9204141b18abc416f385bdc`; its SHA-256 at that point was
`febb8bf5145c281bbc3e096bcaa3b5f1a5c355f6af8eb05be1353a09329a9a68`.
Production job `wrk_7ab5956c50ab4b659f7931f309e7c9ff` created the archive
snapshot. The importer supports both `research` and `chatgpt-archive`, verifies
the job and artifact pins and stores the snapshots separately. The local
workbench and fresh MCP process returned archive results with the source title,
conversation ID and coverage; source conversation reads can select the current
branch or all recorded branches. The snapshot is dated and requires an explicit
new job/import to refresh. Search snippets can originate from any recorded
branch; clients should select all branches when investigating a match.

This is searchable archive text, not a completed linked graph. The full ChatGPT
export, Claude conversation history, document and book corpora, repository
content, automatic updates, and hosted-client end-to-end access remain open.

### Claude Code source-discovery pass (2026-11-27)

With the owner's authorization for included Pro usage only, the matching Claude
account's usage page showed the use-after-limit credits toggle off and
auto-reload off. Three bounded, read-only Claude Code processes were run on
Orion under that Pro account, with restricted tools, no MCP servers or session
persistence, and a four-minute timeout. All three exited successfully. They
reviewed a 375-name top-level Mac checkout inventory, selected research notes,
and the documented workbench; this was source discovery, not corpus indexing.
Their reports are retained privately under `SecondBrainBridge/claude-agent-runs`.

The book review pointed to the separate Trading Knowledge and
Bug-Bounty-Knowledge repositories; a subsequent local filename check confirmed
Markdown books and security technique notes exist there. The review's possible
relationships and repository groupings remain candidates, not verified graph
edges. One evidence-linked learning candidate was recorded. Complete book text,
chapter provenance, repository content coverage and automated ingestion have
not been established by this pass.

### Book-summary and technique-note snapshot (2026-11-27)

After the Claude discovery pass, 111 selected Markdown files were copied to a
private Orion staging tree: 19 trading book notes, 32 trading-strategy notes,
12 security book notes and 48 security-technique notes. These are existing
summaries and technique notes, not full books or a complete chapter index. The
staging archive's SHA-256 was
`e265ad110b91ced2a7aaa0b74f0bea2d365729ba27dfcf2eabc14b3de1ec7914`;
the recursive staging ACL check passed for 118 entries. The previous registry
was backed up before adding `book-knowledge`; the resulting registry SHA-256 is
`1afbe74c8efa506c1c8f4b9cbdb4388de33c5e1bba0a17b0c05dea7c29491056`.

Production Orion job `wrk_acca57ec4334465e8192759d121744c1` succeeded and its
622,592-byte SQLite artifact was verified and imported. The live workbench and
a fresh MCP client both returned results from the 111-note snapshot; the MCP
client also opened a current source note. Note reads for this source are
restricted to the four selected directories. A check against a file outside
them was rejected. The snapshot needs an explicit refresh after source changes;
no complete-repository or full-book coverage is implied.

### Private combined Obsidian projection (2026-11-27)

`orion/build_obsidian_projection.py` creates a dated, generated Obsidian vault
from the already-staged research and book-note trees on Orion. It preserves
research wikilinks and YAML frontmatter, identifies copies as snapshots, and
adds collection hubs and membership links for the four staged book/technique
directories. Those links indicate folder membership. The generator also adds
links when a source note explicitly names a book and that name matches exactly
one book-summary title in the same collection; it does not infer relationships
from similarity. Snapshot notes link to the corresponding live Mac files; three
sampled target paths were checked to exist. One link was clicked in Obsidian,
and after its external-link confirmation and the macOS Documents access prompt,
the exact original file opened in the Mac's default Markdown editor.

The v4 archive was built on Orion with 179 research Markdown files, two research
text files, 111 book/technique Markdown files and five generated hub notes.
Two research files required UTF-8 replacement; their originals remain unchanged.
The archive SHA-256 is
`5cdaecdd62a678435ba887ade5e995187436c6826ef9a266df2a22a13f4cd4c9`;
the checked staging manifest is
`cba1093bf30ca42c1bc453a9ead820d0a7a5b7be85ae931e2190cbabc60257f5`.
It contains 24 uniquely matched citations. A local verification checked all 24
targets exist and their names occur in the source notes' cited-book headings.
The hash-checked transfer was extracted under the private, owner-only local
`SecondBrainBridge/projections` directory, outside the iCloud-backed vault.

The earlier v1/v2 projections were opened in the actual Obsidian app. The
existing local Second Brain Node Status plugin reported 295 Markdown notes,
and its metadata showed the trading-book hub had 19 resolved outgoing links,
20 incoming links and no unresolved links. Those are note/link counts for this
projection, not a count of every graph vertex under arbitrary Obsidian filters.
The v4 export corrects a 1970-era projection timestamp and adds source links and
citations. It was opened in Obsidian: the status plugin reported 295 Markdown
notes, and the High-Frequency Trading note showed two resolved outgoing links,
one to its collection and one to the explicitly named book summary. The
displayed modified time is projection build time, not the original source's
modification time. A real JetKVM screenshot of this v4 graph is retained in the
private captures directory.
All projection copies are dated; editing them does not modify the originals,
and rebuilding from refreshed sources is still manual. ChatGPT/Claude history,
all repositories, attachments and full books remain outside this graph.

### Conversation-enhanced Obsidian projection (2026-11-27)

`orion/enrich_obsidian_conversations.py` adds source-linked nodes to the v4
projection from hash-pinned ChatGPT, Mac Claude Code, and Orion Claude Code
indexes. It copies titles and source references, not conversation bodies, into
the projection. ChatGPT nodes join an archive hub; Claude Code nodes join hubs
based on the recorded source folder. It also links a conversation to an existing
note when the note's unique, multiword filename is mentioned verbatim in the
recorded text. Such an edge is labeled as an exact mention, not a verified
semantic relationship. At most 12 mentions are shown per conversation.

The self-contained builder was registered with the existing private
`knowledge.vault_index` worker and run as job
`wrk_28297f85b0c1456da53427652176e1fc`. It produced an archive with SHA-256
`468ddd5e8bb74f40aa44f97ebdeeb6e60aab89a4957a63bc5e87899486a55e4a`.
The worker reported 345 ChatGPT conversation nodes, 42 Mac and four Orion
Claude Code session nodes, 13 project hubs, three source hubs and 29 exact
note-name mention links. These augment the existing projection and do not
represent all historical conversations.

`scripts/import_orion_projection.py` verified the job identity, artifact hash,
projection manifest and count before extracting to a new owner-private vault.
The actual Obsidian graph was opened through JetKVM, and the node-status panel
reported **702 Markdown notes**. That is a vault note count; graph filters and
unresolved links can change the number of visible vertices. A real screenshot
is retained in the private captures directory. A Claude Code node's source link
was clicked in Obsidian and opened the actual session in the workbench. A
separate ChatGPT node's archive reader returned its recorded messages through
the workbench API. The projection remains a manually refreshed snapshot; the
unmounted linked Claude Code archive, hosted Claude.ai history, most ChatGPT
transcripts and the rest of the user's documents remain outside it.

### Offline memory recall and learning outbox (2026-11-27)

The existing private bridge index identified by the memory vault's source path
contains 3,108 notes and was indexed `2026-11-23T00:04:01.239Z`. The source
drive remains unmounted. `agent/memory-snapshot.mjs` can resolve the existing
source-path binding without manufacturing a replacement vault, search that
dated index, and read bounded pages of a snapshot note. Results and the status
panel explicitly report that the original source is offline; they do not claim
the snapshot reflects subsequent changes. The workbench API and a newly started
local MCP client both searched and read real snapshot content. Existing MCP
clients must reload to discover `read_memory_snapshot_note`.

`agent/learning-access.mjs` writes evidence-linked candidates and reviews to
an owner-private Mac outbox when the memory vault is missing, with a
`sync_pending` label. Search, reads and reviews include the outbox. When the
vault is available, `sync_learning_outbox` or a new learning write copies up
to 100 pending candidates and reviews into it without replacing existing
records; the original timestamps are retained and the outbox remains in place.
No scheduled job was installed, so mounting the drive alone does not run a
sync. A real candidate from this work was written and read back in the outbox.
Synchronization and review preservation were verified against real temporary
directories, including a candidate already present in the destination; the
actual removable vault has not yet been available for live synchronization.
All candidates remain unverified until independently assessed.

The previously failing local MCP test's dated-memory assertion now passes
against the offline snapshot. The archived Claude Code links and hosted
conversation exports remain unavailable; a prior OpenAI privacy export email
dated November 14 described a four-day availability period, and no completed
Claude export email was found in the recent mailbox search.

### Memory-snapshot graph projection (2026-11-27)

A dated memory snapshot was joined to the conversation projection on Orion by
`orion/enrich_obsidian_memory.py` and job
`wrk_4daef3ebb7e645009ba9ee3c4f5b392f`. Its verified gzip artifact has SHA-256
`9484238a12b57a46bed4167972d7a5293b8b476b4c5166a5c130e2452c51ce51`.
The private Obsidian projection contains 3,948 Markdown notes, including 3,108
notes from the snapshot and 137 folder hubs. The builder identified 4,857
unique note-to-note edges from 8,259 uniquely resolved written wikilink
occurrences; another 10,770 occurrences were unresolved and 21 ambiguous.
References are syntactic and can occur in quoted material or code: they are
not asserted as verified semantic relationships. Missing or ambiguous targets
are not guessed. The snapshot was indexed on November 23 UTC and does not
establish subsequent source changes.

Each projected memory note contains a link to the paginated local workbench
reader; the actual Obsidian link was opened and its snapshot body observed.
The global graph defaults to excluding `Second Brain Projection/Memory Snapshot`
to limit rendering; a local graph or changing the filter can reveal that layer.
A JetKVM screenshot of the filtered real Obsidian graph is saved in the private
captures directory. The 3,948 total is a vault note count, not a count of the
vertices visible in the filtered screenshot. Obsidian performance has not been
benchmarked. The new SQLite projection index remains on Orion because it exceeds
the existing eight-MiB artifact reader limit; its full-text retrieval has not
been integrated into the Mac workbench.

During this run, Orion had switched to a newer release with identical checked
worker and ACL-checker hashes but a different checker path. The registry's
checker paths were rebound with expected-hash checks, a backup, and a receipt;
existing source and executable pins were preserved. Future release switches may
require a new checked rebind. The removable memory drive later reappeared; an
explicit outbox sync reported one candidate already present and none pending.
This confirms the candidate is present in the destination, not when it arrived.

### Recovered Claude Code session staging (2026-11-27)

The external drive reconnected. The bounded inventory identified 110 eligible
UUID-named session files: 42 regular files and 68 session links whose targets
matched the same relative paths under two explicitly selected archive roots.
The staging script still skips links by default; an operator may specify real
archive roots explicitly. It rejects targets outside those roots or under a
different relative path, and checks link identity, resolved target and target
size/mtime/device/inode again after transfer. Linked directories remain skipped.

A checked SFTP transfer placed all 110 eligible files (591,679,850 bytes) in an
owner-private Orion staging directory; the receipt records zero skipped eligible
files, a recursive private ACL check, and matching transferred paths and sizes.
This is staged source, not a completed index; no claim is made that the transfer
independently compared content hashes. The earlier 105-file staging copy omitted
five sessions from the second archive root and was not registered. Indexing the
110-file copy, integrating retrieval for any artifact over eight MiB, and
refreshing the Obsidian conversation graph remain outstanding. These session
files are Claude Code history, not hosted Claude.ai conversation history.

### Expanded Claude Code index and private import (2026-11-27)

With the worker idle and queue empty, the `claude-code-mac` registry entry was
rebound to the 110-file checked staging copy. The operation checked the prior
registry hash and exact previous source, preserved every other field and entry,
and saved a backup and receipt. Worker job
`wrk_193ec4fcf0224bf1a6c554cc2b6178b5` indexed all 110 staged sessions and
6,490 recorded user/assistant text messages; no staged sessions were skipped.
The private index artifact is 12,042,240 bytes with SHA-256
`908f920987ccf3b1b27f2d3f027fdf7f9f0708d3d79a199d401f877aabc9da6d`.

For artifacts above the worker API's eight-MiB inline limit, the importer now
uses authenticated SFTP from the fixed private job output path. It checks the
successful job and its registry/builder pins, caps transfer size at 64 MiB,
verifies owner-only temporary-file permissions, byte length and the worker's
artifact hash, checks SQLite integrity and metadata, and atomically updates the
local snapshot manifest. The workbench and a fresh local MCP client both
searched for and read a session whose source was one of the restored links.
These are dated Claude Code session snapshots, not hosted Claude.ai history.
The current Obsidian projection predates this expanded index and has not yet
been rebuilt to reflect the added sessions. Larger corpora still need a true
Orion-backed query service rather than unlimited snapshot copies to the Mac.

### Expanded conversation and memory graph (2026-11-27)

The five-source `obsidian-full` builder combines the research projection,
partial ChatGPT index, expanded Mac Claude Code index, Orion Claude Code index,
and dated memory snapshot in one Orion worker job. Input files were copied to a
private staging directory, checked against individual SHA-256 pins before and
after copying, and passed the recursive ACL check. Job
`wrk_853bd3ee0f6b486698f71a49034ef4b0` produced a verified gzip artifact with
SHA-256 `b3ed757398dfcfe28363386c3a02f1db428b5d9806e156d8c7b0cf6bc01d4b6b`.

The private Obsidian vault `Obsidian-20261127-full-v1` contains 4,026 Markdown
notes (4,028 extracted Markdown/text files): 345 ChatGPT archive conversation
nodes, 110 Mac Claude Code session nodes, four Orion Claude Code session nodes,
and 3,108 memory snapshot nodes among the notes and hubs. The 23 project hubs
represent recorded folder membership. The 39 exact-name mention links and
4,857 unique memory wikilink edges remain syntactic evidence, not validated
semantic connections. Another 10,770 memory reference occurrences were
unresolved and 21 were ambiguous. The global graph retains the default filter
that excludes the memory layer; no CPU benchmark is claimed. The projection
remains dated and incomplete for hosted conversations and other sources.

The graph import verified its job identity, pins, archive hash, extracted
manifest and file count. A graph note corresponding to a previously linked
archive session was checked against the workbench API and returned its correct
recorded session body. The new vault was opened in Obsidian and the app reported indexing complete.
A later JetKVM observation opened the actual filtered graph and the locally
installed Second Brain Node Status panel, which reported 4,026 matching Markdown
notes. A fresh physical screenshot of that view is retained as
`obsidian-full-graph-status-20261127-v1.png` in the private captures directory.
The visible graph is filtered; its displayed vertices are not the vault count.

The original registration call modified the registry but returned an error
before its receipt was present. Independent reconciliation verified the old
backup hash, all seven prior entries unchanged, exactly one added entry with
the intended source and builder pins, and the new registry hash; a separate
receipt records this reconciliation. A separate isolated registration
fixture then succeeded, but does not explain the original failure.

### Automatic learning outbox synchronization (2026-11-27)

The running local workbench now watches `/Volumes` for changes and performs a
bounded outbox synchronization at startup, after volume events, and at a
five-minute fallback interval. Each pass copies at most 100 candidates and
reviews without overwriting existing records; further pending batches are
retried. The watcher does not crawl or reindex a vault. The workbench reports
its last attempt, whether the vault was available, watcher availability, and
any sync error. The normal local HTTP restrictions remain in force.

A real temporary-filesystem test exercised an offline candidate followed by a
returning vault and confirmed automatic copying and zero pending records. The
live workbench reports its watcher active and the actual removable vault
unavailable. The real drive was not present during this verification, so a
live remount and successful transfer remain to be observed. Earlier manual-only
sync descriptions above record the prior behavior.

In this Codex session, the registered local MCP tools successfully discovered
skills and searched multiple second-brain sources, including the expanded Mac
Claude Code snapshot. This is evidence for this local Codex session, not proof
that hosted ChatGPT or Claude can use the same tools.

### Direct Orion graph search (2026-11-27)

The workbench and a newly started local MCP process can now search the
`obsidian-full` graph index on Orion through the existing authenticated SSH
connection. The Mac sends bounded search terms on stdin; it does not send a
shell command derived from the query. Orion verifies the completed worker job,
source identity, private artifact manifest, size (at most 256 MiB), SHA-256 and
SQLite metadata before a read-only FTS query. The remote helper itself is
hash-pinned and its private ACL was checked. Results include an Obsidian link
for Markdown notes in the corresponding locally imported projection. This is a
bounded query, not a new public service or cloud deployment.

### First Orion project-source index (2026-11-27)

The `Find Software` job was consulted for existing repository context; its
dated metadata is not treated as source verification. Orion's own
`Documents/Coding` directory has 170 eligible top-level folders in the observed
inventory. A first full scan hit its three-minute limit and returned no count;
the revised bounded scanner reports completed batches and a project-list hash
for resumption. Its first five folders contained 1,692 eligible text/code files
by filename and size. This is an inventory, not a full repository count.

Supervised Orion job `job_ffa8e0b018984ee7a364e9c47be89eb4` staged the first
five folders without modifying the sources. It produced 1,682 source-linked
files and excluded 13 that matched possible-secret patterns; other files were
excluded by names, types, encoding or size. Filters are heuristic and do not
guarantee removal of secrets. Each staged file carries its original relative
path and source SHA-256, and the private manifest records its staged hash.
The directory passed a recursive strict ACL check for 1,685 entries. The
staging job's project-list hash matched the inventory batch. The scan checks
individual files during reading; it is not an atomic snapshot of a changing
tree and does not claim every project file was captured.

Supervised Orion job `job_34163b9b216c434a95aed3533126591f` built a 1,682-file
FTS index. Its 23,658,496-byte artifact and read helper passed hash and private
ACL checks. The workbench and a fresh local MCP connection both searched the
index and read a matching source snapshot; `read_orion_repository_snapshot`
provides bounded pages. Existing MCP sessions need reload to discover that tool.
The workbench serves a read button, but that button has not been visually
exercised. Results are dated untrusted source text, not current Git revisions.
This is a first batch only: 165 Orion top-level folders, Mac repositories,
excluded file types and files, documents, and semantic graph links remain
outside this particular index. The filtering code is preparation for additional
batches; there is no automatic full-corpus refresh yet.

### Multiple Orion project batches (2026-11-27)

The next bounded inventory completed ten additional top-level folders before
its 90-second deadline. Its project-list fingerprint matched the first batch.
Orion staging job `job_2244a1d29efd48de926a0309184f382d` retained 1,735
text/code files and skipped eight possible-secret matches. Its staged tree and
manifest passed the private ACL and hash checks. Index job
`job_a2be9706e8484c12b77f511c716e1dc6` completed with 1,735 indexed records;
its 17,215,488-byte SQLite artifact passed a private ACL and SHA-256 check.

Repository search now reads registered batches in one bounded Orion query,
verifies each artifact, returns its batch identity with each result, and reports
partial availability if a batch cannot be read. Read requests include the batch
number; old first-batch requests default to zero. Registrations must share the
same project-list fingerprint so batches from incompatible inventories are
not silently mixed. Relevance scores are compared across separate FTS indexes
and are approximate, not a global semantic ranking.

The workbench API and a fresh local MCP client both searched the two live
batches and opened a result from batch five. Together they contain 3,417
indexed records from 15 of the 170 observed top-level Orion folders. These
counts do not establish Git repository identity or whole-file coverage. The
remaining 155 folders, Mac sources, excluded files and automatic refresh remain
outstanding. The actual updated workbench buttons have not been visually tested.
Search accepts at most 50 registered batches and currently hashes each snapshot
on a request, so latency and resource use at full corpus scale are unmeasured.

`scripts/register_orion_repository_batch.py` registers later batches only after
checking the completed staging and indexing jobs, their fixed command and
content pins, matching project inventory, staged manifest, recursive private
ACLs, database SHA-256, and a real read-only query. Registration is atomic and
will not replace a differing record. Re-registering batch five was verified as
an idempotent operation. The tool does not stage or start indexing itself.

The next folder, `AutoLofi_2`, initially contained 31,469 candidate files.
Inspection showed that `webui_forge_cu121_torch231/system` holds a bundled
Python/Git runtime and transformer cache. The revised inventory and staging
tools exclude that exact runtime directory and report the exclusion; they do
not generally exclude project directories named `system` or the neighboring
Git checkouts. The revised one-folder batch staged and indexed 1,158 files.
Staging job `job_adc648c34af041aabc94e22d4fee145d` and index job
`job_ceac3abd15d347c59383abf14f309de6` completed; registration verified their
pins, private ACLs, manifest, artifact hash, and a real query. The workbench and
a fresh MCP client searched and read a third-batch result. The three registered
batches contain 4,575 records covering 16 of 170 top-level folders, subject to
the documented filters; 154 top-level folders remain outside these batches.

### Memory drive returned and saved-X source recovered (2026-11-27)

The actual `/Volumes/My Passport/memory-vault` returned during this session.
An explicit local MCP synchronization copied ten pending candidates and one
review; eleven other candidates were already present and the resulting pending
count was zero. A real previously pending candidate was read from the memory
vault and its review's referenced file still matched. Orion backup copies and
the Mac outbox are retained. This verifies an explicit live sync after remount;
it does not establish that the volume watcher detected this particular remount.
The running workbench later reported the vault available with 21 outbox records
already present and no remaining work; this later check is not evidence that it
performed the earlier copying automatically.
The Orion learning-record backup now also inventories the mounted vault, so
new candidates written there are included alongside offline outbox records.
An actual vault-only candidate was verified on Orion and restored byte for byte
into an isolated test directory. A second candidate created through the
workbench was automatically copied and verified. At that check, 43 unique
candidate/review records were backed up and none were pending. This covers the
shared-learning records, not the entire memory vault or their arbitrary source
files. Inventory reads and validates each record once rather than rescanning the
review directory for every candidate.

The live vault contains a full 2026-11-08 capture of the saved
[Ryven article](https://x.com/imryven/status/2115046979659055476), which names
`AgriciDaniel/claude-obsidian` and `eugeniughelbur/obsidian-second-brain`.
The author says the walkthrough was not run end to end. A second full captured
[folder-workflow article](https://x.com/Bober_smart/status/2078784709253841039)
describes a Markdown index and folders but does not supply a repository for
that workflow. These are dated source captures; current bookmark order and
current live article access were not checked. This corrects the earlier claim
that the saved research did not establish a relevant repository shortlist.

A live query returned results from job
`wrk_853bd3ee0f6b486698f71a49034ef4b0` through the workbench and a fresh MCP
connection. That index has 4,028 Markdown/text files, including 4,026 Markdown
notes; it contains projection text and source pointers, not the full bodies of
all conversations or the full original memory vault. The current already-open
Codex MCP process did not list the new remote graph source, so clients need a
reload or a new connection. A single observed direct query took under a second;
this is not a performance benchmark. Unreachable Orion is reported as an
unavailable source, and other sources remain available.

The automatic outbox test was adjusted to allow its actual bounded fallback
interval as well as volume events after one run missed the initial event. The
live removable drive remains unavailable; an actual drive-return sync is not yet
verified.

### Repository graph projection (2026-11-29)

`orion/enrich_obsidian_repositories.py` adds graph notes from registered Orion
repository snapshots to the existing full projection. It validates each
manifest and SQLite hash, joins each hashed staged filename to its original
source path and hashes, and creates hubs for actual top-level repository
folders. Its links assert folder membership, not semantic relationships. The
node links open the bounded workbench snapshot reader; source text is not copied
into the new nodes. Filtered and unindexed files remain outside the projection.

Orion job `job_0fb2e59acea64a06b487a5a1cf8f8f06` combined five registered
batches and the previously verified full graph into a new private archive. It
contains 12,350 repository nodes, 53 folder hubs, and 16,432 files overall.
The archive SHA-256 is
`19e0c183d06f130787b6069ff05f08f5f41b52928c8079dd85429472cb732f67`;
the content manifest SHA-256 is
`8740bc12b5c2eb3502e076859a117d523319cdd596f684bddd97474cebfff130`.
An independent Orion archive pass checked the hashes and counts, and one node's
repository-reader link returned its registered source snapshot. Orion extraction
reproduced the same manifest and file count. This documents the artifact; it
does not by itself establish a displayed graph or full corpus coverage.
The local node-status plugin also reports repository file notes and repository
hubs separately when that layer is present; graph filters can hide them.
The extracted vault was transferred over authenticated SFTP to a new private
Mac vault and opened in Obsidian. The status panel reported 16,430 Markdown
notes, including 12,350 repository file notes and 53 repository hubs. A copied
node matched its verified Orion source byte for byte, and its workbench reader
returned source content. The actual filtered Graph View and status panel were
captured through JetKVM as `obsidian-repository-graph-20261129-v1.png` in the
private `SecondBrainBridge/captures` directory. Its default graph excludes the
large memory and repository-file layers to reduce visual load; the note count
is not the number of vertices visible in that screenshot.

The subsequent scan starting at folder 66 timed out before producing its
manifest after staging over 40,000 files. Its partial output was retained but
not registered, and is not included in the counts above. Resumable staging or
smaller bounded source partitions are still needed for that part of the corpus.

`orion/recover_repository_stage.py` verifies a timed-out staging tree in
bounded, resumable passes. It validates the original source-path encoding,
content hash, staged filename, safety filters and file identity, and records
only path/hash metadata in a private SQLite checkpoint. The selected project
inventory and staged filename inventory are pinned; changed files or a changed
inventory fail closed. A resource-specific file lock prevents concurrent writes
to the same checkpoint. Recovery is labeled an interrupted partial snapshot,
not completion of the source folders. The caller must check that the original
job is terminal and review the private Windows ACLs before invoking the helper.

For the interrupted batch 66, Orion's recursive ACL check passed for 42,961
entries and the first real recovery pass verified 100 of 42,959 staged files.
The private checkpoint and lock ACLs passed. A further bounded pass was started;
the recovered data is not yet registered for search or added to the graph.

Recovery subsequently verified all 42,959 staged files; this establishes the
integrity of the interrupted staging output, not completeness of its source
folders or current source freshness. `orion/plan_recovered_repository_shards.py`
partitioned it into 22 bounded shards. The shard builder rechecks each staged
file's identity and hash before writing an FTS index. The sequential runner
uses private per-shard receipts to resume completed work and refuses to overwrite
unreceipted output. Tests exercised real temporary staged files, SQLite search,
checkpoint resume, hash mismatch, and projection coverage.

The first shard, batch 66000, contains 1,962 files and is registered through
`scripts/register_recovered_repository_shard.py` only after verification of the
failed stage, completed recovery, shard plan and build jobs, private ACLs,
artifact hashes, manifest identity and an independent source read. The live
workbench and a new MCP client returned its source text with coverage
`recovered_partial_interrupted_repository_stage`; the workbench reported
14,312 indexed repository files across six available batches at that point.
Recovered registration filenames use `orion-recovered-*`, which older MCP
clients ignore rather than presenting the partial data without its label.
Existing clients need to reload to discover these registrations.

The remaining 21 shards were built sequentially on Orion in job
`job_9f753ac9000149f3bc8702fb04f3395b` and registered after their receipts,
hashes, ACLs and sample source reads passed the registrar's checks. A live
workbench search reported 55,309 indexed repository files across 27 available
batches, including 22 explicitly partial recovered batches. This is a dated,
filtered search index: it neither establishes full source-folder coverage nor
adds the recovered files to the previously captured Obsidian graph.

Orion job `job_71940f20b3f64ad6a60b7f59c7d9bb82` subsequently built a
private full projection from all 27 registered batches: 55,309 repository file
notes, 69 folder hubs and 59,407 files in the archive. The archive SHA-256 is
`9347bc4890d2bf6e49c9124db8fb407021ce57f4b82478887740fc8491008c57`.
It remains on Orion. Its links are recorded folder membership, not verified
semantic connections, and its coverage includes interrupted partial batches.

`orion/compact_repository_projection.py` checks that each repository file is
linked exactly once by a hub, then creates a separate lightweight hub-only
overview. Orion job `job_fe53570f049d46839a4cb5a017c2d201` produced 4,098
files with 69 hubs; the 55,309 repository file notes are explicitly omitted.
The transfer to the Mac matched the archive's complete content manifest after
using the builder's ordering of full relative path strings. The independent
archive and copied vault had no raw filename differences. Obsidian opened this
overview, and the node-status panel reported 4,096 Markdown notes, 69 hubs,
zero repository file notes in this vault and the separate dated Orion count.
The actual filtered Graph View was captured through JetKVM at
`SecondBrainBridge/captures/obsidian-overview-20261130-v1.png`. Visible graph
vertices are a filtered subset of the vault count; the overview is not the full
55,309-node repository graph. File bodies remain searchable in the workbench;
the full Orion projection has not yet been opened in Obsidian or registered as
the graph-query source.

### Repository folder drill-down (2026-11-29)

Orion job `job_a3847f3e93784016abacba21e532bbe2` built a private, pinned
folder-membership SQLite index from the full projection: 69 folders and
55,309 file records. The index verifies that every file node appears in exactly
one hub and retains each record's batch and partial-coverage label. The
workbench now pages these records and can open a source snapshot. Each of the
69 compact overview hubs links to its folder page; the copy was changed only
after checking all hub contents against the archived overview. A real JetKVM
interaction opened the `11labs` hub, followed its link, and read its README.

An Orion audit (`job_614caa05c8c44dfaaa69c36de5afa9e8`) found 42,688 of the
55,309 paths inside directories matching a Python-environment or `node_modules`
heuristic; 12,621 did not match. This is not a measure of authorship or a
complete dependency classifier. Folder pages default to the nonmatching paths
and allow switching to environment or all paths without deleting records.
At that point, general federated search had not yet been filtered by this
heuristic. In one live folder check,
`OpenSourceTTSComparison` had 41,726 total records, 41,242 heuristic
environment paths, and 484 other paths. The UI displayed those counts and
marked recovered records partial. The actual UI capture is
`SecondBrainBridge/captures/repository-folder-filter-20261130-v1.png`.

General Orion repository search now applies the same path heuristic before
ranking and limiting results. Its default `other` scope excludes detected
Python-environment and `node_modules` paths; explicit `environment` and `all`
scopes keep those records searchable. Other knowledge sources are not filtered
by this choice, and an unrecognized dependency path may still appear. A live
`project setup` query previously returned 16 detected environment paths among
20 repository hits; the default returned zero of 20 after the change, while
the environment scope returned 20 of 20. This one query is not a benchmark.
All 27 registered batches were available during the check. The workbench
offers a scope selector, and a fresh Claude-configured MCP connection exposed
the optional `repository_scope` parameter and returned correctly labeled
results in both tested scopes. Already-running MCP clients must reload.

The workbench's Claude Code observation was updated after rechecking the
private session transcript and its saved candidate `de88fc099329643c8f125f90`.
It describes the November 29 local MCP search, source read and candidate write;
it is not a live health check or proof that future sessions use the service.
Hosted Claude remains separately unverified.

### Continuing Orion source coverage (2026-11-29)

The current top-level Orion coding-folder inventory still matches the pinned
170-folder inventory. The earlier registered batches covered folders 0–65;
the interrupted 66–90 stage is partial. Folders 91–169 had not yet been
staged in those batches. Staging and inventory now skip names beginning with
`venv_` as well as the previous exact environment-directory exclusions. This
prevents a known source of dependency noise in new scans; it is a heuristic
and does not alter already-registered snapshots or source files.

The first new five-folder stage was started on Orion as
`job_5e4b97a02f2742e0bfaff9ae745aa039`, using the pinned
`repository-stage-85fa3d3b731e.pyz` builder. It completed with 9,981 eligible
files and a private, hash-checked manifest; 186 possible-secret files and
other excluded paths were skipped by heuristic filters. Orion index job
`job_5ef157496dc34888a094ca6a87526d38` indexed the 9,981 files without UTF-8
replacements. Registration verified the job receipts, source inventory, ACLs,
artifact hashes and a separate query. Live shared search and the workbench
reported 65,290 indexed repository records across 28 available batches; a
batch-91 result was read with its dated filtered-coverage label. This does not
mean all source files or the earlier interrupted folders are complete. At
that point folders 96–169 remained outside the registered stages. The compact
Obsidian graph and folder browser predate batch 91 and have not yet been
refreshed for it.
Recent mailbox search found the old expired Claude confirmation and an older
OpenAI privacy report, but no completed recent conversation export. A bounded
Spotlight query on the external drive did not complete, so it does not establish
whether an export exists there.

The next filtered stage covered top-level folder indices 96–100. Orion stage
job `job_9a40d03a76c3401480f7b2aab84cb18d` selected 3,532 eligible files;
index job `job_241129b900d34d23a8ae149becaa3216` indexed them without UTF-8
replacement. Registration checked the job receipts, pinned folder inventory,
private ACLs and artifact hashes. A fresh shared search reported 68,822
repository records across 29 available batches, and a batch-96 result was
read through the repository reader. These counts include 22 recovered partial
shards, so they are not a count of completely indexed projects. Folders
101–169 remain outside the registered stages; the compact Obsidian graph and
folder browser still predate batches 91 and 96.

On November 29 at approximately 11:53 p.m. Eastern, the Claude Pro usage page
showed use-after-limit credits switched off. Two bounded Claude Code sessions
were started for a document extractor and a link audit. Despite restricting
their built-in tools, the default configuration eagerly started globally
configured MCP servers, including the Mac-prohibited Remotion MCP process.
Both task-owned sessions and their children were stopped. Retries using
`--strict-mcp-config` and an explicit empty MCP configuration stopped with
Claude's session-limit message (reset 2:20 a.m. Eastern); no agent-produced
implementation or audit is claimed. Future runs must isolate or audit MCP
startup before launching. Learning candidate `a4cdea0c7e6f741002508731`
records the observed issue and is not an automatically promoted rule.

A bounded Claude Code Pro session on the Mac subsequently used the configured
shared MCP server to search the expanded index and read a batch-41 repository
snapshot. Its recorded tool transcript includes actual search and repository
reader calls and the parent index's 55,309-file, 27-batch, 22-partial-batch
coverage. An earlier attempt produced only text describing calls and is not
evidence that the tools ran. Claude's source observations are dated and
filtered; they do not establish hosted Claude.ai integration or complete data
coverage. The account's use-after-plan-limit credits were observed off before
the included-subscription sessions.

A second bounded Claude Code session searched the shared research sources,
read the live `Visual Second Brain Options.md` note through MCP, and used the
learning-candidate tool to save candidate `de88fc099329643c8f125f90`. An
independent read confirmed the candidate and its evidence references. It is
an unreviewed dated learning, not a promoted rule or a resource benchmark.

The Mac's Claude Code and Claude Desktop configuration files both register the
local `second-brain-skills` MCP server. A fresh MCP client launched using the
actual Claude Code registration discovered skill search, knowledge search,
learning-candidate recording and the repository reader; its query reported all
five repository batches available. This confirms the registered server path and
protocol, not that either Claude application loaded it or used it in a model
session.

### ChatGPT archive learning discovery (2026-11-27)

The existing ChatArchive service exposes rule-selected learning excerpts with
conversation ID, message ID, role, source, coverage and offset. Shared search
now includes those candidates, and the workbench has a paginated, on-demand
archive-learning panel. A fresh local MCP connection exposes
`search_chatgpt_archive_learnings` for paging or keyword search. These are
unverified excerpts from the partial archive; they are not automatically
promoted into owner preferences, global instructions or verified facts.

At verification, ChatArchive reported 1,114 candidates. A real candidate's
excerpt was matched back to its source message through the all-branches
conversation reader. The workbench API, federated search and a fresh MCP
client returned source-linked candidates and pagination; the visual panel's
on-screen interactions have not yet been verified. A current Codex MCP
connection needs reload to discover the new tool.

A bounded local file search found no ChatGPT or Claude conversation export in
the usual Downloads location. The existing `chat-archive` repository already
has an official ChatGPT export importer and describes Orion placement for bulk
imports; this pass did not import an export or establish hosted Claude history.
OpenAI documents JSON conversation data in exported archives and Anthropic
states that personal exports include conversation data but not originally
uploaded files. Vendor formats and actual account coverage require inspection
of the owner's real exports when available.

### Reviewable source pointers for archive learnings (2026-11-27)

A selected ChatGPT archive candidate can now be saved for review from the
workbench or a fresh local MCP connection. The bridge re-queries the exact
conversation, message, kind and character offset, then writes a private
content-addressed evidence receipt containing those identifiers, source and
coverage labels, role and an excerpt SHA-256. It does not copy the excerpt
text into the shared candidate or the receipt. The shared record remains an
unverified candidate and points to the receipt and source conversation; a
matching receipt is not proof of the underlying claim. Sequential saves of the
same source pointer reuse the existing candidate.

The `check_chatgpt_learning_source` tool and workbench check re-fetch the
source and compare the excerpt hash and source metadata to the saved receipt.
A real Obsidian-related archive excerpt was saved and read back through a fresh
MCP connection; its source check matched. Its original archive coverage is
`excerpt`, and the memory drive was offline, so the candidate is in the private
Mac outbox pending synchronization. A real temporary-directory integration test
also checked save, deduplication, review, same-origin write protection and
rejection of a modified receipt. The live workbench API source check passed;
on-screen button interactions were not verified in this pass.

Evidence receipts currently remain in the private Mac support directory even
when candidate records sync to the memory vault. Other agents need the Mac
bridge to inspect those receipts; independent recovery or replication of the
receipts to Orion/the removable vault remains outstanding. Matching a source
hash verifies excerpt identity only; a reviewer must still assess context and
truth, and no global rule is automatically promoted.

### Orion copies of archive-learning evidence (2026-11-27)

Source-identity receipts created by the archive-learning bridge are now copied
to `SecondBrainOrion/private/learning-evidence` on Orion over authenticated
SSH. The fixed helper accepts only a bounded schema containing identifiers and
an excerpt hash, never the excerpt itself or an arbitrary path. Its code and
ACL-checker hashes are pinned; the Orion private directory passed the strict
ACL check. Publication is content-addressed and no-overwrite. The running
workbench retries pending receipts on startup, every five minutes, and after a
workbench save. A newly started local MCP connection can also request bounded
replication, verify a remote copy, restore a missing Mac receipt, or repair a
missing Orion copy from the Mac. Existing different content is never replaced.

A real receipt was replicated and independently read back into a new private
Mac test directory; its bytes matched the existing receipt. A second real
candidate saved through the workbench API was automatically replicated and
verified on Orion. The workbench API and fresh MCP connection both verified an
existing remote receipt. Local acknowledgements record a past successful check;
use the explicit verification tool to establish current remote availability.
The checked-in test exercises real temporary files, duplicate writes, recovery,
invalid requests and tampering. The code and UI do not claim that a hash match
proves a source claim. The helper pins one Orion release's ACL-checker path;
if that release disappears, replication fails closed until an inspected rebind.

### Orion backup of pending learning records (2026-11-27)

The private Mac outbox's candidate records and review records now have a
separate append-only backup at `SecondBrainOrion/private/learning-outbox-backup`
on Orion. Unlike the source-identity receipts, these backup files contain the
actual candidate and review text. They travel over authenticated SSH, are
checked against the private Windows ACL allowlist, and are addressed by record
ID and SHA-256. The helper and ACL-checker code are hash-pinned. Existing
different files are never overwritten; restore validates the retrieved record
in an isolated temporary directory before publishing it to the Mac outbox.
Review restore requires its candidate to be present first. The backup is
private by the checked ACL, not claimed to be independently encrypted.

The workbench retries pending copies on startup, every five minutes while it is
running, and after workbench candidate/review writes. Local acknowledgements
record earlier successful copies and do not prove current Orion availability;
the explicit verification tool checks Orion again. A newly started local MCP
client can list, verify, copy, and restore individual backups. Existing MCP
clients must reload to discover these tools.

In a live acceptance check, 16 candidate/review records were present on Orion.
A candidate created through the workbench was copied by the running retry loop.
A real candidate and its review were separately restored into an isolated Mac
directory and compared byte for byte with the originals. A fresh MCP connection
listed and verified a copy and confirmed that restoring over an identical
existing candidate preserved it. Unit tests cover remote helper integrity,
no-overwrite, invalid keys and tampering; the existing workbench/MCP suite also
passed. The removable-memory drive was unavailable during this initial backup;
the later live remount and explicit sync are documented above. This backs up only the shared-learning outbox
and reviews, not all vault notes, full conversations, or arbitrary evidence
files; source-identity receipts use the separate backup described above.

On-screen backup interactions remain unverified. Candidate records saved while
the drive is offline remain pending until synchronization to that drive succeeds.

Before the concurrency change documented above, some parallel tests and one
sequential test exceeded ChatArchive's four-second request timeout. A short,
timestamped per-process cache coalesces duplicate archive status requests. The
later four-reader change reduces connection blocking but does not establish a
latency guarantee or full-history coverage.

### Retrieval quality diagnostic from a saved-X repository (2026-11-27)

The saved Ryven article named `AgriciDaniel/claude-obsidian`. Its inspected
MIT-licensed `score_ranked_pages` function is vendored with attribution at
`third_party/claude-obsidian/`; the full plugin, hooks, model providers and
schedules are not installed. `scripts/evaluate_retrieval.mjs` runs at most 20
explicitly labelled, real local searches, verifies the selected gold sources are
readable, scores only available sources, and saves a private diagnostic report.
The workbench displays the latest report without automatically running it.

An exploratory four-case set used known research, saved-X memory and Orion
project sources. Initially, the exact research architecture note was absent
from the first ten research results, while the other three expected sources
appeared within five. Spotlight returned content matches without a title rank;
the live research search now checks bounded filename matches separately and
prioritizes an exact filename match. On the same four labels after the change,
the research note appeared first and all four expected sources appeared within
five results. These cases were selected from known material and are not a
holdout or a full-corpus benchmark. The research index's coverage and freshness
remain unknown, and no model, hosted relay or indexing job is used by the
diagnostic. The workbench API and served panel markup were verified; the panel
has not been visually inspected in the app.

### Additional Orion repository index (2026-11-29)

The next filtered Orion repository batch was staged and checked with the pinned
private ACL checker before indexing. Job `job_30458ffdbf374f5eb4c14cca8dd23c9b`
indexed 6,239 files with no UTF-8 replacements. The registration was verified
against the completed staging and index jobs and made available for search.
A fresh federated repository search reported four of four registered batches
available, totaling 10,814 indexed files. These are dated filtered snapshots,
not full repository coverage and not 10,814 additional Obsidian graph nodes.

A second filtered pass staged project folders 41 through 65 and indexed 1,536
files in job `job_5ab39c0915384b8d8a1e5b8b040dd15e`. A fresh federated search
reported five of five batches available and 12,350 indexed files in total.
The stage inventory covered the first 66 of 170 top-level project folders;
these counts do not include excluded files or establish coverage of other data
sources.

Three bounded Claude Code tasks were launched with included Pro usage after
matching the Orion CLI account to the usage page and checking that use-after-
limit credits were off. One review timed out and was stopped. The two other
responses reported receiving only the beginning of their source context; the
second proposed module also grouped multi-repository batches as individual
repositories. Neither module was deployed. A subsequent local, non-model
Orion test transferred a 14,799-byte source file unchanged to a native Windows
process using standard input and confirmed that direct Claude authentication
reported the same Pro organization. That test does not itself verify Claude's
model-side receipt. The private responses were retained for review. Claude
Code access to the shared MCP on Orion remains unverified.

An additional Orion probe reproduced the argument problem without a hosted
model: the legacy PowerShell route split the 14,799-byte source into 81
arguments; the first contained 71 bytes. `orion/claude_code_runner.py` now
passes a bounded private UTF-8 prompt over stdin to the native Claude binary,
checks the expected Pro organization, disables inherited provider API keys,
disables tools and session persistence, and preserves a new private result
without overwrite. The operator still must check the account's current
use-after-limit setting: authentication cannot establish the billing control.
The runner was copied to Orion and its hash and ACL checked. Prompt path,
symlink, byte and size checks passed, but the revised runner has not yet been
used for an actual model call, so model-side full-context delivery is not
verified.

### Refreshed Orion graph and folder browser (2026-11-30)

The filtered stage for folder indices 101–105 selected 1,175 files in
`job_7b86108049984f12be3d2b50bd9aa70e`; index job
`job_45ac11ffaf6c495fafb0181e36f13b17` completed without UTF-8 replacements.
The registrar checked the job receipts, inventory, hashes and ACLs. A fresh
shared query reported 69,997 repository records across 30 available batches.
This includes 22 recovered partial shards, excluded paths are not indexed,
and folder indices 106–169 remain outside the registered stages.

The first graph rebuild failed because the deployed projection bundle
predated support for the current staging directory name.
`orion/prepare_repository_projection_builder.py` now packages the current
source deterministically. Its new bundle was pinned, ACL-checked, and used in
Orion job `job_f0c0c58b307c470a82b8c7919ffa6d5e`. That job produced a full
projection containing 69,997 repository-file notes and 83 folder hubs, plus
the existing conversation, memory and research projection. The full archive
hash is `949e8b26e8d3227397bff3e5bcdeed5c44c78835dd677fe58538aa79c8c2db90`.
Folder links represent recorded membership, not verified semantic connections.

Orion job `job_5b1e60ff1d3b46f18ce5b505b09b5357` made a compact overview
with 4,112 transferred Markdown/text files and 83 hubs, omitting the 69,997
repository-file notes. The copied archive and extracted manifest were checked
before the new vault was opened in Obsidian. Its node-status panel reported
4,110 Markdown notes, zero repository-file notes and 83 repository hubs, with
the Orion count separately labeled. The visible Graph View uses filters and
is not a count of every note. The actual screen was captured via JetKVM as
`SecondBrainBridge/captures/obsidian-overview-20261130-v2.png`.

Orion job `job_d5120c1fd4e54961924fc57677c09d5d` built a matching
69,997-file/83-folder browser index. The query helper now accepts only a
validated snapshot basename under its fixed private root, verifies the
registered index hash and is itself pinned. The previous browser registration
was retained before the verified replacement. After updating 83 unchanged
overview hub links and restarting the local workbench, an actual Obsidian
`PersonCRM_Mobile` hub opened its 1,401-file workbench page and displayed a
source snapshot. This is one end-to-end check, not proof of every folder or
every external agent integration.

### Selected engineering PDF pages (2026-11-30)

Six explicitly selected SBIR and engineering PDFs from the Mac Downloads
folder were copied by authenticated SFTP into private, ACL-checked Orion
staging. The manifest records each original path, byte count and SHA-256;
the source files were hashed again after transfer. Extraction job
`job_ee6859e2c0864ee9ae4e36b82b1f492e` used Orion's installed native `pypdf`
through a pinned wrapper and produced 27 page notes: all 27 had extractable
text, with no empty or failed pages reported. This is text extraction, not
OCR or a guarantee that complex PDF layout is preserved. Source text is
untrusted. The six PDFs are a selected subset, not an inventory of all books
or documents.

Index job `job_8a43f9696163468a8d3b9fbe9a731995` produced an FTS snapshot.
`scripts/register_engineering_pdf_index.py` verified the completed job
commands, extraction coverage, pinned source manifest and scripts, private
ACLs, index hash, SQLite integrity and each page's provenance before importing
the index into the private Mac cache. Shared search labels the source
`selected_pdf_pages_text_only_no_ocr`; the workbench's **Read PDF page**
button and the local MCP `read_engineering_pdf_page` tool return the source
path, PDF hash, page number, extraction status and bounded extracted text.
A fresh MCP connection and the live workbench returned a matching telemetry
page; the read button was also exercised in the actual UI. Existing MCP
clients must reload to discover the new tool.

The next repository stage (folder indices 106–110) selected and indexed 115
files in jobs `job_9321e48ebab04a1eaeed4cb4fd480c71` and
`job_76bd392cf2434c92b1eafde07727fa6d`. After registration, live shared search
reported 70,112 repository records across 31 available batches. The current
Obsidian overview and folder browser predate that batch and still represent
69,997 records; the remaining folders and recovered partial shards do not
establish complete corpus coverage.

The compact Obsidian overview now also contains a verified projection of
those six documents: one collection hub, six document nodes and 27 page
nodes. `scripts/add_pdf_graph_projection.py` checks the registered index,
source manifest, original overview archive, page sequence and existing graph
before adding links. The edges represent documented page membership rather
than inferred semantic relationships. Page nodes link to the workbench's
`?pdf=` reader; a page node was opened in Obsidian and its link was verified
in the actual browser. The node-status panel showed 4,144 Markdown notes,
including six PDF document notes and 27 PDF page notes. It separately reports
that the 69,997 repository-file notes from the earlier Orion projection are
omitted from this compact vault. Graph filters affect the nodes visible on
screen. The newer 70,112-record index is not yet reflected in that graph.

The PDF projection was upgraded to use readable document names and page
numbers in node filenames while retaining the full PDF hash in each note and
the stable page-reader ID. The upgrade verifies every existing generated
file, retains the prior 34-node graph in an owner-private backup outside the
vault, and refuses to overwrite a changed note. Obsidian required a reload
to notice the directory replacement; its quick switcher then displayed the
renamed document and page notes. The overview graph filter was restored and
the real screen captured via JetKVM as
`SecondBrainBridge/captures/obsidian-overview-20261130-v3.png`.

The next filtered Orion stage covered top-level coding folders 111–115 and
selected 8,180 text and code files. Stage job
`job_1de6088ef18e400394466e00ef13cd45` and index job
`job_88fddf0ae8bc4a18869c5ec8618b3b46` completed successfully; the first
index attempt failed because its private output directory did not exist and
was retried after provisioning it. Registration checked the receipts, pins,
private ACLs and a separate query. A workbench search returned results from
batch 111 and reported 78,292 indexed repository records across 32 available
batches. This includes 22 partial recovery shards and excludes paths by
heuristic; it is not complete repository coverage. The compact Obsidian
overview still reflects the earlier 69,997-record repository projection.

The filtered stage covering folders 116–120 then selected 5,593 files in
`job_1a6ac0d509f74dd5a2848ae7a8ce8bda`; index job
`job_7576be38f0e444d3b44381d9ef576755` completed and registration verified
its receipts, pins, ACLs and an independent query. The live workbench reported
83,885 repository records across 33 available batches. The interrupted
66–90 stage is still partial, and folders 121–169 remain outside the registered
full stages.

Separately, Orion built a full projection from the 32 batches registered
before batch 116: job `job_3f6ad7a623604c229b0b243c6d1f21ef` produced
78,292 repository-file nodes and 93 folder hubs. Overview job
`job_7e987f510c49420399ef90a084ae759d` and browser job
`job_8b539b0da608476c840bf3b27c529aec` use the same pinned projection.
The registered browser and newly imported overview were checked against job
receipts, hashes and private ACLs; six PDF document nodes and 27 page nodes
were added to the new overview. In Obsidian, its node panel reported 4,154
Markdown notes, 93 repository hubs and 78,292 omitted Orion repository-file
notes. A real interaction opened the new `rork-youtube-quiz-generator` hub,
followed its workbench link, and displayed an indexed README. The actual graph
screen was captured via JetKVM at
`SecondBrainBridge/captures/obsidian-overview-20261130-v4.png`.
The newer 5,593-file batch is searchable but is not in this graph snapshot;
the folder links show recorded membership, not verified semantic relationships.
The memory volume was available during this pass; the snapshot-freshness lesson
was recorded there as an evidence-linked candidate, not as a promoted rule.

### Refreshed memory-vault search (2026-11-30)

With the memory drive mounted, a task-scoped loopback-only reader and an
authenticated reverse SSH tunnel provided bounded file reads to Orion. The
Mac reader did not build an index. The first WSL staging attempt failed because
its loopback could not reach the Windows tunnel; a pinned native-Windows client
then staged 3,164 text notes in job `job_b361ead519ff421fa82b3159c07c439e`.
The source files were not changed. The transfer server and tunnel were stopped,
and their short-lived tokens were removed from both machines. Hidden entries,
symlinks, unsupported formats and heuristic-sensitive names are excluded; 37
sensitive-looking names and one possible-secret file were skipped. These
filters are not a guarantee that every secret is removed, and the snapshot is
not an atomic copy or a complete inventory of the vault.

Index job `job_94514f638ce241dabc4ad8a823d0a70f` built a 3,164-note FTS
snapshot on Orion. Job `job_72a900453e974099afb25bd960fcfcca` verified SQLite
integrity and joined every note's source path and hashes to the staging
manifest. A private registration pins these receipts and artifacts. Shared
search queries the index on Orion as `orion-memory-vault`, labels its filtered
coverage and date, and can read bounded note pages; no full index is copied to
the Mac. The workbench and a fresh local MCP client searched or read a real
learning note created after the older November 23 memory snapshot, and its
workbench read button was exercised on screen. Existing MCP clients must
reload to discover `read_orion_memory_note`. The existing Obsidian memory
graph still represents the older snapshot and has not yet been regenerated
from these 3,164 notes. Hosted ChatGPT and Claude access to this source is not
established by these local checks.

### November 30: refreshed memory and repository graph

The private `Obsidian-20261130-overview-v4` overview combines the current filtered Orion memory snapshot with the registered repository projection. The actual Obsidian node-status panel reported 4,229 Markdown notes: 3,164 generated memory-note nodes, 151 memory-folder hubs, 98 repository-folder hubs, six PDF-document nodes and 27 PDF-page nodes. These categories overlap the total and do not represent a complete inventory. The overview deliberately omits the 83,885 individual repository-file notes kept in the Orion full projection. Its default graph filter excludes `Second Brain Projection/Memory Snapshot`, so the visible nodes are a subset of the vault; use a focused filter or local graph to inspect the memory layer. Graph counts can also differ because of graph filters and unresolved links.

The memory builder resolved 4,814 distinct written wikilink edges (8,216 link occurrences). It left 21 ambiguous and 10,632 unresolved occurrences unconnected; these are syntactic links and can include text in quotes or code. The indexed vault snapshot is filtered, not atomic or a complete live inventory: hidden and non-text files, symlinks, and entries rejected by the secret heuristics were omitted. Heuristics cannot guarantee that sensitive content was excluded. The generated graph nodes do not copy source note bodies. A node's `Read this snapshot note` link opens the corresponding source text from the Orion index through the local workbench; this was verified by opening a learning-candidate node in Obsidian and following its link to Safari.

The repository base projection (`job_41f8b333f9e144dbb6ec7120d2a5b6e0`, SHA-256 `2d18798a05a42ea594dd3b3aff024b5777ea71229ec14a89dc3acb26c559068d`) and refreshed memory projection (`job_b45023d39b9f48dd93bfdec3fffbad6d`, SHA-256 `b77bdeb9ca509eb9186c6f857d2ba2a22624f9dd99927e22e727030dbfbabafc`) are separate archives. Independent Orion verification (`job_2952030ca06c45b5b1dd516a6c2033c8`) compared all 83,885 repository-file nodes and 98 hubs byte for byte and confirmed they were preserved. The repository browser was built from the base projection, not the memory-enriched archive; its repository namespace was independently verified as unchanged. The compact overview was generated by `job_9e7cb644d0e44cd884311bd89be1ca28` and imported as a new private vault without altering the source vault. This is a snapshot workflow, not automatic synchronization, and other graph-search indexes may still reflect earlier snapshots.

### Current runtime check (2026-11-30 01:47–01:50 Eastern)

The loopback workbench's live `second brain` search returned all 33 registered repository batches (83,885 filtered records), the 3,164-note Orion memory snapshot, and the local ChatGPT archive. The already-running MCP client used by this session returned only 11 repository batches and did not expose the newer memory source; this demonstrates a stale process, not missing registrations. Existing client sessions must reconnect to load updated server code and tools. A past MCP registration or old successful session is not proof that an already-running client has reloaded.

The Orion control API health endpoint responded and native Windows snapshot search worked, but `agents.status` for a known completed job timed out invoking the Ubuntu WSL runner. A separate `wsl.exe -d Ubuntu -u root -- /bin/true` attempt ended with `Wsl/Service/CreateInstance/HCS_E_CONNECTION_TIMEOUT`; `wsl --list --running` listed Docker Desktop, not Ubuntu. Windows reported the compute and WSL services running. This is evidence of a specific Ubuntu startup failure, not its root cause or a general Orion outage. No shared WSL shutdown or unrelated process termination was attempted. Candidate `d65e78f3d4a80a25ba813b20` records the observation without promoting it to a rule.

### Keeping local MCP search current (2026-11-30)

The stdio MCP's `search_second_brain` now prefers the local workbench search protocol at `127.0.0.1:8842`. The MCP validates the service identity and protocol version, preserves the requested result limit and repository scope, bounds the response and time, and labels results `search_transport: local_workbench`. This lets an MCP process use updated search behavior after the workbench itself is updated and restarted. If the workbench is absent, incompatible, or its request fails, the MCP uses its own existing implementation and returns `search_transport: local_mcp_fallback` with a freshness warning. This is a loopback connection to an already running local service; it is not a hosted ChatGPT or Claude connection. It cannot update an already-running old MCP process, add new tool definitions to a connected client, or refresh source indexes: those clients must reconnect, and snapshots remain partial.

A newly launched MCP client searched through the restarted workbench and observed 33 available repository batches (83,885 records) and the 3,164-note memory snapshot. Tests exercised a real local workbench with the search limit and scope as well as fallback after its listener closed. The pre-existing MCP session was not terminated or silently reloaded.

### Memory graph and MCP source read (2026-11-30)

A fresh MCP client used `search_second_brain` via `local_workbench`, found the Orion memory snapshot note `Verify Obsidian graph and repository index snapshots separately`, then read its matching text through `read_orion_memory_note`. This verifies one source end to end in a fresh local MCP session; it does not establish hosted-agent access or full-vault coverage.

Obsidian's local graph was opened on the generated `Shared-Agent-Learnings` folder hub in `Obsidian-20261130-overview-v4`. The JetKVM capture is retained privately as `SecondBrainBridge/captures/obsidian-shared-learnings-local-graph-20261130.png`. Its spokes represent generated folder membership; they are not independent semantic relationships. The side panel reports total vault notes and the larger omitted repository snapshot, not the number of nodes visible in that local graph.

Orion Docker Desktop reported no running containers, and a short-lived, network-disabled container from an already-installed Python image completed a trivial interpreter check. Ubuntu remained stopped and `agents.status` still returned HTTP 500. Container execution is therefore possible, but no private source staging, indexing, or receipt-backed repository job was run through Docker in this check; it is not yet a substitute for the established typed job path.

### Repository stage verification preparation (2026-11-30)

`orion/verify_repository_stage.py` independently checks a pinned staging manifest against the current source files and staged output. It validates the project-inventory digest and selected batch, rejects unsafe or duplicate paths, opens files with no-follow checks, compares source and staged bytes and hashes, and rejects unexpected staged entries. Small real-file fixtures verify a successful stage, tampered content, source changes, changed project inventory, symlinks, extra output files, and a forged traversal path. A passing check covers only selected staged files at verification time; it is neither a complete inventory nor proof that heuristic secret filtering found every secret. Windows ACL validation remains a separate requirement.

This verifier is preparation for an authenticated bounded Orion job path; it has not been registered or run on a production repository batch, and the existing Ubuntu job route is still unavailable. Docker's successful isolated interpreter check does not itself authorize or establish a private indexing pipeline.

### Orion Ubuntu recovery and typed staging preparation (2026-11-30)

At approximately 02:04 Eastern, Ubuntu was stopped, Docker reported zero running containers and no recent active builds, and the typed worker queue reported no active job. A WSL shutdown was performed; afterward Ubuntu executed `/bin/true`, `agents.status` returned a previously completed staging receipt, and Docker ran a short-lived, network-disabled interpreter from its installed image. This recovered the observed route without deleting containers or images. The exact cause of the earlier timeout was not established. Shared-learning candidate `30cba6b775af8c9dcfa9b814` records the observation without promoting it to a rule.

`orion/repository_stage_worker.py` and `orion/prepare_repository_stage_extension.py` prepare a new `knowledge.repository_stage` typed job. The handler accepts a registered set, content pins and bounded batch parameters, routes output to the private job area, checks registry, handler, bundle and ACL-checker identities, and invokes the existing filtering stager under Ubuntu. Its source is untrusted and the secret filters remain heuristic. The additive preparation was checked against the exact retained running worker and schema hashes and compiled; small local tests cover registry and bundle pinning, parameter bounds and Windows path conversion. It was **not deployed**, the private registry is **not yet provisioned**, and no isolated Windows queue, ACL, crash-recovery or real batch test has been performed. Restoring the generic agent route alone is not proof that this typed job exists.

### Isolated typed staging and live memory checks (2026-12-04)

An isolated Orion Windows control API and private worker queue ran the prepared `knowledge.repository_stage` job on a newly created one-note fixture. The job succeeded, skipped one sensitive-looking filename, passed a recursive private ACL check, and the independent verifier matched the staged file to its source. The fixture and isolated queue were disposable; the production service and its job registry were not modified. The verified manifest SHA-256 was `3c22e9b78414376275cc359debb22063f9ec2807b689eaaef6ffb65d61067528`. This is a fixture-level acceptance check, not a real batch, complete secret scan, crash-recovery test, or production deployment.

The active Codex session searched the shared MCP for the actual-capture preference, read `owner-preferences/2026-11-27-session.md` directly from the mounted memory vault, and read the matching Orion snapshot. The bodies matched in this check; the live file's modification time was 2026-11-27 and the filtered Orion snapshot was indexed 2026-11-30. A separate search found and read learning candidate `30cba6b775af8c9dcfa9b814` from the mounted vault; it remains an unpromoted candidate. These observations verify specific notes, not full or current coverage of either vault.

### Cross-agent memory test and provenance (2026-12-04)

A bounded Claude Code Pro session, after the account's use-after-limit credit switch was observed off, actually called shared MCP search and `read_orion_memory_note` for `owner-preferences/2026-11-27-session.md`. The source note records the preference to show an actual capture of Obsidian when an app screenshot is requested. Claude identified the content but incorrectly described the Orion snapshot read as live. The old response exposed a staging-origin value containing the word `live`; it did not mean that the reader accessed the current vault file.

The MCP reader now identifies `read_mode: orion_snapshot`, `live_source_read: false`, and a source origin of `memory_vault`, with an explicit warning that the source file was not read live. A fresh MCP client searched and read that note and confirmed the corrected provenance. Claude was not rerun after this correction, so its behavior with the revised response is unverified. Existing MCP clients must reconnect for the new reader metadata. An optional `source_ids` argument limits the returned search sources and reports missing IDs; it filters the response only and still searches all sources.

During the same check, the research vault's Spotlight search did not return an existing `Second Brain Architecture.md` file. `mdls` returned null metadata and Spotlight reported an unknown indexing state. Consequently two pre-existing integration tests that expect that exact research search hit failed. The focused MCP source-filter test passed; the Orion snapshot and a separately read current memory file also matched in the direct check. Do not treat these results as complete research-vault search coverage.

### Research-vault search fallback (2026-12-04)

When Spotlight misses a matching research note, federated search now supplements its research results with matches from the existing dated Orion research index, deduplicated by path and limited to the requested result count. Added matches carry `evidence: orion_snapshot_research_fallback` and `snapshot_indexed_at`; the research source reports partial coverage and keeps the observed Spotlight status separately. The original `orion-research` source remains separately visible. A search hit's excerpt is a dated snapshot; opening its path with `get_knowledge_note` separately reads the current file when available. This does not rebuild Spotlight, refresh the Orion index, or establish full research-vault coverage.

The local workbench and the active MCP session found `Second Brain Architecture.md` through this fallback on December 4. A subsequent `get_knowledge_note` call opened the current research-vault file and labeled it `live_file`. The fallback snapshot was indexed November 28; the source file's recorded modification time was November 26. Graph and other source coverage remain separate.

### Offline learning backup (2026-12-04)

The memory-vault mount was unavailable during a subsequent check. Shared-learning storage reported 43 candidates pending synchronization or verification against that unavailable vault. The private outbox remained readable. An explicit backup copied two previously unbacked records to Orion; the backup operation reported 44 outbox records and zero remaining for that backup pass. The new research-fallback candidate `6d67299f0dac96ed1456f637` was listed and independently verified on Orion. This verifies its backup bytes, not the truth of the lesson or synchronization into Obsidian. A `diskutil list external physical` query did not return during the bounded check and was interrupted; no disk was mounted, ejected or repaired, and the reason the volume was missing was not established.

### Prepared private ChatGPT reader (2026-12-04)

`server/chatgpt-readonly-mcp.mjs` is a separate, read-only stdio adapter for a possible private ChatGPT connection. It exposes skill discovery, shared search, bounded current-note reads, dated Orion memory and repository readers, and the existing conversation/PDF readers. It deliberately exposes no candidate-writing, review, backup, restore, or administrative tools. Returned source content remains untrusted and partial; the Orion memory reader explicitly reports that its result is a dated snapshot. `source_ids` narrows the response, not the search work.

A fresh local MCP client verified the exact nine-tool allowlist and read-only annotations, searched the real Orion memory snapshot for the owner's actual-capture preference, opened that note, and confirmed snapshot provenance. This is local protocol verification only: no hosted tunnel or ChatGPT connection was created, enabled, or verified. ChatGPT custom MCP capability varies by account and workspace; the hosted learning-write loop is not provided by this adapter. OpenAI's Secure MCP Tunnel documentation describes an outbound local client and an OpenAI-hosted endpoint, but the documentation checked here did not establish the transport's price. Cloud policy still requires explicit authorization for the exact workload and expense before using it.

The isolated fixture acceptance was repeated with request replay and terminal-state recovery checks. Submitting the same request ID and parameters returned the original job; reusing that ID with different parameters was rejected. After the successful job finished, restarting the disposable API preserved its completed status, verified manifest, and request identity. This does not test interruption during an active job. The production service and registry remain unchanged.

A separate Orion release was prepared from the pinned currently running runtime, with the tested repository-stage extension and a private registry for the owner's Coding directory. The preparer refuses changed pins, non-additive schemas, existing output paths, and runtime symlinks or Windows reparse points; it copies the existing runtime before applying the extension. The registry passed the private ACL checker. Loading the prepared release against the real registry validated the registered source and showed all 27 currently advertised worker job types plus `knowledge.repository_stage`, with none missing. The live scheduled service was not switched, and no real repository batch was staged by this release. A safe activation still needs a concurrency-aware service switch and rollback test; completed-job restart testing does not cover jobs arriving during a switch.

Focused search now applies `source_ids` before querying rather than filtering a full search response. Unknown IDs are reported, and a focused research search may also consult the dated research snapshot as an explicitly labeled fallback. Workbench search protocol 2 supports this scope; if an older workbench is running, a newly started MCP adapter falls back to its own selective search instead of silently searching every source. Existing MCP processes must reconnect to load the new adapter. A single local timing for an `agent-memory` query changed from 2.48 seconds with the old all-source behavior to 0.07 seconds with the selected-source path; these are illustrative observations, not a sustained benchmark. The source drive was unavailable during this check, so the result is snapshot-backed.

The local MCP adapter and prepared read-only ChatGPT adapter now expose `read_discovered_skill`: it accepts an exact path from the current skill catalog, verifies that the resolved regular file remains inside an installed skill root, and returns bounded pages with a file hash and modification time. It does not execute skills or read arbitrary files. The ChatGPT adapter also exposes read-only access to a selected shared learning candidate and its existing reviews, so an agent can inspect context and evidence instead of relying only on a search snippet. Candidates and reviews remain unverified evidence. Real stdio tests discovered and read the installed `app-store-ship` skill, opened an existing learning candidate and reviews, and rejected an unrelated system file. These tools become visible to newly connected clients; adding them to the prepared adapter did not establish a ChatGPT connection or authorize hosted compute.

The running local workbench now lets a user open a discovered skill's current instructions directly from its search result, with a modification time, content hash and bounded next-page control. It also expands each recent learning candidate's context, outcome and evidence references. A real JetKVM/Safari check opened the `3d-print-preparation` skill and expanded a saved candidate; the temporary tab was closed afterward. API tests cover a real installed skill, rejected out-of-catalog paths and malformed offsets. These controls display local data and do not execute a skill, verify a candidate, or establish a hosted-agent connection.

### Live learning nodes in the overview (2026-12-04)

The local workbench maintains a small, append-only `Second Brain Projection/Shared Agent Learnings` folder inside the existing private `Obsidian-20261130-overview-v4` vault. Each available shared learning candidate gets a generated node linking to its exact project hub; each project hub links to a shared-learning hub. These edges mean project membership only, not inferred semantic relationships. Nodes contain a title, a candidate label and a local workbench link, not the candidate body. Opening `?learning=<id>` in the workbench reads the current candidate, including its context, outcome, evidence references and pending-sync status. The default graph filter excludes the separate `Memory Snapshot` path, not this folder; actual on-screen rendering and Obsidian's current visible-node count have not yet been verified for this update.

On startup, after workbench learning writes, and every five minutes, the service projects up to 1,000 locally available candidates. It is additive: existing files are never overwritten or deleted, and a conflicting edited node stops the refresh. If a source becomes unavailable, older generated nodes can remain; the reported candidate count is the current input, not proof every existing generated node is current. The private overview vault remains distinct from the unavailable live memory vault. An actual workbench write created a new candidate and its node automatically; a sample node's link resolved to the matching private outbox record. A fresh status reported 52 candidates, 20 project hubs, and zero projection errors, with all 52 current candidate records pending vault synchronization. No Obsidian GUI check was performed because another task held the JetKVM input lease.

### Readable learning graph and source-link check (2026-12-04)

The first on-screen graph exposed opaque hash-only node labels. The generated nodes now use readable candidate and project names with short identity suffixes. Migration checked the complete previous generated tree against the candidate records, rejected modified or unexpected content, and moved the verified old tree to an owner-private rollback directory outside the vault before installing the new tree. The projection scheduler was stopped for the switch and the workbench was restored afterward. Tests cover real files, modified-node refusal, retained backup, readable names and subsequent additive refresh.

Obsidian's open vault initially continued showing its cached old node labels after the directory swap. Closing and reopening only the generated overview vault caused it to rescan; its node panel then reported 4,306 Markdown notes at that moment, not the number of nodes visible in the local graph. JetKVM verified the readable project cluster and followed the `Shared learning graph projection` node's link to its matching current candidate in the workbench. A subsequent real workbench write produced a readable node automatically. The latest projection status reported 55 current candidates and 22 project groups, all pending sync to the unavailable memory vault. This is project membership, not semantic inference or complete vault coverage.

Later in the same check, the memory vault became available again. An explicit outbox sync reported 14 candidates copied, 41 already present and none remaining. Reading candidate `2c35d49b3b678d47f771d52b` then returned the live memory-vault path with `sync_pending: false`; this is an exact-record check, not verification of every vault file. The projection subsequently reported 217 currently available candidates, 36 project groups and zero pending candidates. These counts can change as other agents record work.

### Prepared typed memory refresh (2026-12-04)

A reproducible Orion bundle now stages a registered loopback vault transfer, builds an FTS index and verifies its staged manifest and index as one bounded `knowledge.memory_refresh` job. The worker accepts only a registered source, pinned registry and bundle hashes, and a deadline; its private registry fixes the loopback port, token file, interpreter and ACL checker. The bundle's secret screening remains heuristic and its vault snapshot is filtered and non-atomic.

A real two-file source, short-lived authenticated reverse tunnel and separate Orion Windows API/worker queue exercised the complete typed job. It indexed one note, excluded a sensitive-looking filename, verified source text and private ACLs, and cleaned up its fixture. The first fixture attempt produced a verified index but its harness held a SQLite connection open during cleanup; that connection was fixed and the complete fixture passed on rerun. The fixture and the prepared extension did not change the production Orion service or register a new search index. The live memory drive became unavailable again before a real-vault run; the existing November 30 Orion snapshot was separately searched successfully and remains dated and partial.

### Memory drive check in progress (2026-12-04)

The memory volume later became unavailable again. The Mac's USB device tree still identified the owner's WD My Passport device and mapped its partition to `disk6s1` at the time of observation; BSD disk identifiers can change. A bounded `diskutil list` and one normal mount request did not return within their time limits, and the volume remained unmounted. Process inspection showed an existing `fsck_ufsd_NTFS` process parented by `diskarbitrationd` and its `chkntfs` child against that same partition. The check was already running; this task did not start or stop it. Its completion or the cause of the volume interruption was not established. Do not repeat a mount request or interrupt the check merely because the observation timed out; inspect its current process and volume state first.

### Offline recovery from Orion learning backups (2026-12-04)

While the memory volume was unavailable, 162 candidate records and three reviews missing from the private Mac outbox were restored from their private Orion backups. Each restore checked the backup hash and record identity before writing; existing records were not replaced. A subsequent identifier comparison found all 222 candidate IDs and four review IDs then listed on Orion in the local outbox. Identifier coverage is not independent verification of the content or a review of the claims.

The local second-brain MCP searched and read a restored candidate from the private outbox. Its source was labeled `private_local_outbox`, and the memory vault remained unavailable. The overview projection then reported 222 current candidates in 37 project groups with no projection error. The projection is additive, and its project-membership edges are not a semantic intelligence graph. While the vault is unavailable, the pending count means records require synchronization or comparison against the original vault; it does not establish that every record is absent from that vault. Candidates remain unverified learning proposals, not promoted rules.

### Prepared reader for typed refresh outputs (2026-12-04)

`orion/query_typed_memory.py` reads an indexed `knowledge.memory_refresh` result by a strictly validated worker job ID under the fixed private jobs root, rather than accepting a caller-selected index path. It uses the existing bounded query and index-hash checks. A reproducible zipapp packages the reader; its caller must also verify the helper pin and private Windows ACLs before invoking it.

The local integration test staged and indexed a real two-file fixture, searched and read the result through the typed reader, and checked invalid IDs, a wrong hash and a linked job directory. A separate isolated Orion queue then ran the actual typed refresh on a two-file fixture; the packaged reader searched and read that job's output, and the job's private ACL was checked. This was a fixture, not the owner's vault. The new reader has not been deployed or registered with the production search service; that service still points at the November 30 snapshot. A verified registration and production handoff remain necessary before any live refresh can replace it.

### Typed refresh search handoff (2026-12-04)

The pinned typed-query helper was subsequently installed in the private Orion area and its hash and ACL were verified. The shared search client now recognizes a separate typed-refresh registration; without one it continues to use the earlier snapshot. An invalid typed registration fails closed. Before invoking the helper, the client verifies its pin and checks the private ACLs of the jobs root, selected job, output, index and helper. It validates the returned job identity, index timestamp, coverage and count.

`scripts/register_typed_memory_index.py` prepares the activation path: it requires a successful typed job for the registered `memory-vault` source, matching registry and bundle pins, worker artifact and verification receipts, matching remote artifact hashes, private ACLs, and a successful query of the specified index. It prevents replacement by an equally dated or older snapshot and atomically publishes the private registration. The registration path itself has not yet been exercised with a production vault job; the typed worker and its live source registry are not deployed. An isolated Orion queue did verify the actual worker status and receipt artifact, and a temporary, separate client home searched and read its fixture through the installed helper; an invalid registration was rejected. The fixture registration was not published to the real client home. The original memory volume remained unavailable during this check.

### End-to-end isolated typed registration (2026-12-04)

`scripts/isolated_typed_registration_check.py` subsequently exercised the actual registration function against an authenticated, disposable Orion control API and a real typed refresh job for a two-file fixture. The registration verified the worker's artifact receipt and the copied fixture's remote hashes and private ACLs, published to a temporary Mac home, returned the same registration on retry, and rejected a wrong registry pin. A fresh client using that isolated home searched and read the registered note through Orion. The fixture and its temporary job-shaped copy were cleaned up after the check; the production registration, the live Orion worker and the owner's vault were not changed. This establishes the fixture handoff, not a successful live-vault refresh or a production worker deployment.

### Isolated queue publication (2026-12-04)

`orion/publish_memory_refresh.py` prepares a handoff from a separate private refresh-job root to the existing private query-artifact root. It requires a successful typed job for `memory-vault`, matching registry and bundle pins, private ACLs, and an independent manifest-to-index verification. It copies only the index, stage manifest and verification receipt, verifies the copy, and atomically renames the new artifact directory. It does not copy the worker's job record into the shared queue. Retrying an identical publication is idempotent; an unexpected file or differing artifact is rejected. The CLI uses fixed Orion paths and writes a control-plane receipt. Its reproducible bundle is prepared but not deployed.

The isolated Orion acceptance exercised the publisher against a real two-file fixture and its separate worker queue, retried it, rejected both a wrong pin and an unexpected destination file, registered the published artifact in a temporary client home, and searched and read it. Temporary artifacts were removed after verification. This does not yet start an independently managed production refresh runner, change the running shared worker, or refresh the unavailable live vault.

Later, the pre-existing filesystem-check processes exited and `/Volumes/My Passport` was observed mounted again. The shared-learning synchronizer then reported 10 candidates copied, 217 already present and zero remaining in that pass. Candidate `149fdfa538b21cd42d19c619` was read back from the memory vault with `sync_pending: false`; the original outbox was retained. These checks establish that the learning records were reconciled, not that a new whole-vault index was created or that the cause of the earlier disk interruption is known.

### On-demand isolated memory refresh (2026-12-04)

`scripts/run_orion_memory_refresh.py` and `orion/task_memory_refresh.py` provide a task-scoped, authenticated loopback transfer and separate Orion worker queue, using the existing typed refresh, publisher and registration checks. The production invocation accepts no source path: it checks the mounted owner memory-vault path and alias. It does not restart the shared worker. The caller retains its source server and tunnel if remote state is unknown; the Orion task retains its private run on failure or missing registration acknowledgement. A successful, acknowledged terminal run cleans up its private temporary work; its published index remains private and registered.

The exact runner passed with a temporary two-file fixture and isolated client home: the typed job completed, excluded a sensitive-looking filename, published, registered, searched and read its one eligible note, and cleaned up. This fixture did not register an owner-vault index. Live staging remains filtered, heuristic and non-atomic; the resulting snapshot must report its date and coverage.

The same runner subsequently processed the mounted owner vault as typed Orion job `wrk_dc46eec2d3094c6398dbec3647c6e38a`. It completed and registered a filtered snapshot indexed `2026-12-04T13:34:33.523099Z`: 3,321 notes included, 37 sensitive-looking names excluded, and one visited file excluded by the possible-secret heuristic. The private source transfer and separate worker stopped after registration; the existing shared worker was not restarted. The workbench and a newly connected local MCP client both searched the registered snapshot and read a result. The already-running MCP connection could search via the current workbench but failed to read a newly indexed result using its old direct-reader code; reconnecting the MCP client is required. The `Obsidian-20261130-overview-v4` memory-node projection was not regenerated by this indexing job, so its graph labels and edges still describe the earlier snapshot even though links open the currently registered snapshot. This is not a complete, atomic vault inventory or a hosted ChatGPT/Claude verification.

### Engineering book agents and searchable pages (2026-12-04)

After the owner requested additional Claude Code agents, the matching Pro account's usage page showed the use-after-limit credit switch off, and the Orion CLI authenticated to the same organization. Three concurrent, bounded, read-only Claude Code processes on Orion received separate private, hash-checked copies of the owner's thermodynamics textbook, its solutions manual, and an aircraft propulsion textbook. Their reports say they inspected the first five pages of each document; the retained final outputs do not independently establish every tool call. Three source-linked learning candidates were recorded as unverified. The solutions manual's reported instructor-only notice is retained in its candidate.

A separate typed Orion job `wrk_1a488b25422143569a1cfca314457730` indexed the three complete selected PDFs: 3,225 pages, of which 3,216 had extracted text and nine were empty or image-only; no document or page extraction failures were reported. No OCR was performed. The page index stays in private Orion storage. An independent verifier checked every indexed page's text hash, document/page identity, sequential coverage and extraction status against the source manifest; registration was idempotent and rejected an incorrect pin. The workbench, a fresh local shared MCP client and a fresh local read-only ChatGPT adapter searched the index and read source pages, including checks from all three books. Existing MCP processes need reconnecting for the new direct page reader. The local adapter test does not establish hosted ChatGPT or Claude.ai access. Source PDFs and model outputs were not committed to Git.

### Additional engineering agents and pages (2026-12-04)

After the owner requested more agents, the Orion CLI authenticated to the same
Pro organization and its authenticated usage endpoint reported extra usage
disabled. Three restricted, nonpersistent Claude Code processes completed on
Orion, each with a private hash-checked document: a finite-element stiffness
chapter, a thermodynamic-cycles presentation, and a Gocator MATLAB client test
report. The reports claim the first five pages were read (all four pages for the
test report); final outputs alone do not independently establish each tool call.
Candidates `2cb56859797922104a88cdca`, `36d874ea07fed7156802ce17`, and
`e5f0f159ed956dea035227f9` retain their source identities as unverified learning
candidates. The Gocator report describes simulation, not physical hardware
validation. Private agent output stays on Orion.

The agent runner now checks the matched Pro login and the authenticated usage
endpoint before starting any agents, and fails closed if extra usage is enabled
or cannot be confirmed. The guard was exercised against the live account after
the agent run; the earlier run used a separate live check of the same setting.
`scripts/run_claude_engineering_agents.py --additional` selects the three
additional files and does not authorize other paid usage.

Typed Orion job `wrk_44817cdc96bc4673be4672ef2d5f59f6` built a combined index:
six documents, 3,307 pages, 3,298 text pages and nine empty or image-only pages;
no failed pages or documents were reported. This adds 82 pages to the previous
three-book index. There is no OCR. An independent verifier checked the page
hashes, provenance and completeness; registration rejected an incorrect previous
job, retained a private backup of the old registration, and checked that the
three prior document identities and page counts remained present. The workbench
opened pages from each additional document. A newly connected local MCP client
read pages from all three new documents and one previous book. The older MCP
process in this session did not have the updated reader; reconnecting it is
required. This does not verify hosted ChatGPT or Claude.ai access.

Orion job `wrk_485f7354b6294cffa15cc6d3de859dea` added the compact vault layer
`Second Brain Projection/Engineering Books 20261204-154358`: six document nodes,
one hub and 3,307 source-page links. A disposable fixture preceded installation;
all local wikilinks resolved and all page-link identities were unique. The
earlier three-book layer remains and overlaps these six documents, so its node
count is not additive. The updated layer has not yet been visually inspected in
Obsidian; the existing node-status panel may show stale engineering counts.

### Additive current memory graph (2026-12-04)

Typed Orion graph job `wrk_f5641dee79654382b7664fb048666ced` built an additive layer from the registered December 4 memory index. After an isolated installation test and transfer/hash/manifest checks, the layer was installed under `Second Brain Projection/Memory Snapshot 20261204-133433` in the existing overview vault. It contains 3,321 source-note nodes and 151 folder hubs; the 4,814 resolved unique written-link edges are syntactic references, not independently verified semantic claims. The previous memory layer and unrelated graph and learning files were retained. The default overview graph filter hides memory layers for responsiveness; open the dated hub and its Local Graph to explore it.

The actual Obsidian app opened the dated hub and displayed its Local Graph through JetKVM. The node-status plugin was updated and reloaded to report the dated and legacy layers separately. After refresh it showed 7,978 Markdown notes in the overview vault at that moment, including 3,321 dated and 3,164 legacy memory-note nodes; these layers overlap and are not a count of unique memories. Graph filters and unresolved links can further change what is visible.

## Compact engineering book graph — 2026-12-04

The overview vault has an additive `Engineering Books 20261204-135700` layer:
one collection hub and three document notes linking to 3,225 extracted page
records in the registered private Orion book index. These are document
membership and source-page links, not inferred semantic relationships; the
pages themselves are not 3,225 Obsidian graph nodes. Each document also links
to its Claude Code source-map candidate, which remains unverified. Nine pages
are empty or image-only and no OCR was run. Page links use the local workbench
at `127.0.0.1:8842` and require the Mac workbench and Orion index to be reachable.

`scripts/run_orion_engineering_book_graph.py` builds an independently verified
archive through a scoped typed `knowledge.vault_index` job, checks source pins,
candidate links and private access, then installs a new dated folder without
replacing existing notes. The `--fixture` option exercises the same real Orion
index and output in a disposable destination. On December 4 both the fixture
(`wrk_727d648b273040f9b5b40393dc1d0c62`) and the installed graph
(`wrk_5b08d00ed03947bab799014c638a01ae`) completed, with 3,216 text pages,
nine empty or image-only pages and no extraction failures. Each installed
document's first page was read through the workbench API. Node Status v1.0.4
can separately count the compact document nodes after the plugin is reloaded.
These checks do not establish hosted ChatGPT or Claude access.

On December 4 at approximately 14:23 UTC, Obsidian's quick switcher in the
overview vault listed the new book hub and all three document notes. An
unrelated macOS Photos automation permission prompt appeared before the hub
could be opened, so the Local Graph and reloaded node-status panel have not
been visually verified for this layer. The current long-lived Codex MCP
connection found the book index through the workbench but its older direct
page reader returned `PDF page not found`; the fresh-client tests recorded
above passed. At the same time, the installed ChatGPT SecondBrainBridge
connector's `list_sources` and `search_knowledge` calls returned MCP internal
errors; that observation does not establish the cause or authorize restarting
the hosted relay.

The engineering page reader now follows the same current-workbench pattern as
search: fresh shared MCP and prepared read-only adapter processes prefer the
version-checked loopback page API and fall back to their own reader if it is
unavailable. The API validates IDs, offsets and requested page lengths; the
result identifies its transport. The running workbench was restarted to load
the change. Live tests read the registered Orion book through both fresh MCP
adapters, verified consecutive 30-character pages and offline fallback, and
passed the workbench regression suite under the installed Node 22 runtime.
Already-connected MCP processes must reconnect once to load this routing;
thereafter a compatible workbench can update the page implementation without
another client restart. This is local verification, not a hosted ChatGPT test.

### Claude Code session refresh staging — 2026-12-04

The mounted archive and current Mac project directory supplied 113 eligible
Claude Code session files (45 regular files and 68 links to matching paths in
the two selected archive roots). The prior indexed staging receipt listed 110.
All 113 were transferred into a new private Orion staging directory; a
recursive ACL check, source-stability checks, and matching remote relative
paths and file sizes passed, with zero skipped entries. The private transfer
receipt is `claude-mac-with-archives-20261204-refresh.json` under the bridge
application-support directory. The transfer did not independently compare
source and destination content hashes. These are local Claude Code sessions,
not hosted Claude.ai history.

Isolated Orion job `wrk_896c24b76e9b4e4db721906a90ad0b9f` subsequently
indexed all 113 files into 113 parts containing 6,573 recorded user/assistant
messages, with zero skipped sessions or linked paths. The worker verified the
staged inventory, ACLs and artifact hashes; the normalizer checks staged file
content stability across its passes. Registration verified SQLite integrity,
source metadata, the artifact hash, and that every prior indexed part was
still present before replacing the current manifest. A real disposable
registration ran first. The workbench found and read a newly added session,
and the current shared MCP reader opened all three newly added sessions.
This remains a dated source snapshot and does not establish current or
complete Claude Code or hosted Claude.ai coverage.

The additive `Claude Code Update 20261204-143505` Obsidian layer joins the
three sessions absent from the earlier 110-session projection to their
recorded project folders. It adds three session notes, a dated update hub and
one new project hub; two sessions link to existing project hubs. The notes
contain source pointers and folder membership, not conversation bodies or
inferred semantic relationships. A disposable build preceded installation;
all 11 generated wikilinks resolved and all three session links were read
through the workbench. `scripts/add_claude_graph_delta.py` checks both index
hashes, identity, and prior session coverage and refuses to replace a layer.
Node Status v1.0.5 is installed on disk and separates earlier and update
session-node counts; an Obsidian plugin reload and visual verification remain
pending while an unrelated macOS prompt covers the application. Update layers
can overlap, so their counts are not necessarily unique sessions.

### Orion repository batch 121 — 2026-12-04

The current 170-folder Coding inventory still matched the earlier registered
inventory hash. Stage job `job_0fb81f925dd046e68a421301acf2a040` selected
1,433 text and code files from folder indices 121–125. The filters excluded
124 sensitive-looking names and 11 possible-secret contents, among other
exclusions; these heuristics do not guarantee secret removal or complete
repository coverage. The staged directory passed a recursive private ACL check.
Independent verification job `job_83fb384d38af469ca2a0e4d564639a30`
matched all 1,433 staged files to their then-current source bytes and checked
the pinned manifest and project inventory. Preparation job
`job_11089cba6c864446ae5d0cb6db0a599a` checked pins and ACLs and created the
private index destination. Index job `job_30a6397039f444fb83f8db0a17c3b53d`
completed, and the existing registration workflow checked its receipts, pins,
ACLs, index identity and separate query before registration.

Live shared search reports 85,318 records across 34 available batches; a new
batch-121 result was searched and read from Orion. This total includes 22
recovered partial shards; folder indices 126–169 and exclusions remain outside
the full registered stages. The Obsidian repository overview and folder
browser predate this batch. No semantic relationships or hosted-agent access
are implied by the search result.

### Orion repository batch 126 — 2026-12-04

The project inventory and pinned staging, verification, and preparation
helpers were rechecked. Stage job `job_66756ffd82d14637b8d0db8755ea9fc2`
selected 305 text and code files from folder indices 126–130. Its private ACL
passed; verifier job `job_40870e6705d346fa8eeecdaf7437f549` compared all 305
staged files with their then-current sources and verified the pinned manifest
and project inventory. Preparation job `job_b7f4eb26d2b347e487d90f8d5495f053`
checked pins and ACLs; index job `job_938edf5ae3f24622b9f9c8d414356efc`
completed and the established receipt, pin, ACL and query checks passed before
registration. Live shared search returned and read a batch-126 result.

The current search reports 85,623 records across 35 available batches; 22
are recovered partial shards, folder indices 131–169 are not in the full
registered stages, and secret and path filters remain heuristic. The compact
Obsidian repository overview and folder browser predate these newer batches.

### Orion repository batch 131 — 2026-12-04

The checked inventory, private parent and pinned stager matched the previous
registrations. Stage job `job_bf66719232414fd7b6a12b78bccf2fc3` selected 75
eligible files from folder indices 131–135; they came from three of the five
selected folders. The staged output passed the private ACL check and verifier
job `job_2988aa074453490295c07e2351f77628` matched all 75 files to their
then-current source bytes. Preparation job
`job_8bc037e1605e4386b1703f0cbe4fe609` checked the manifest and ACLs before
index job `job_4fdfae1b2dd5493e9fdb00ddddb65825`. Registration checked the
job receipts, pins, ACLs and a separate query; shared search found and read a
batch-131 result. The two selected folders with no eligible staged files must
not be described as indexed.

Search now reports 85,698 records across 36 available batches, including 22
recovered partial shards. Folder indices 136–169 and excluded files remain
outside the full registered stages. The Obsidian repository graph and folder
browser predate these two newly registered batches.

### Resumable Orion repository batches — 2026-12-04

`scripts/run_repository_batches.py` performs a finite, sequential range of
five-project stages, recording each job identity before submission in a
private checkpoint. It rechecks the project inventory and tool pins, requires
independent source-byte verification and private ACL checks, validates each
job receipt, registers the index, and opens an exact indexed source through
the normal Orion repository reader. If submission or status is uncertain, it
stops with the job identity retained rather than submitting another job.
`--resume` reuses recorded jobs; a private local lock prevents two instances
of this runner from executing concurrently. It does not control unrelated
Orion work or prove recovery from every interruption point.

The first live run staged batch 136 with
`job_dd598904e4814e1b84ac7717c096d166`, verified it with
`job_cc6f8e368a19499f97484da887f23de4`, prepared it with
`job_c3655f011a5e48a2896525031b8e2d34`, and indexed it with
`job_dfece438e0dd43079d8a374c3ed3252b`. It registered 611 files and read an
indexed source. Resuming that completed checkpoint verified its existing
registration without submitting a duplicate. Live shared search reported
86,309 records across 37 available batches, including 22 partial recovered
shards. This is still filtered, dated and incomplete coverage; the Obsidian
repository graph and browser predate the additional batches.

A concurrent resume attempt during the live run was rejected by the shared
local runner lock. The runner polls active Orion jobs every 10 seconds; the
original already-running process used the earlier five-second interval until
it exits. This checks concurrent local runner exclusion, not recovery from a
process crash or network partition.

The subsequent 141–170 run registered batches 141, 146 and 151, then hit the
Orion API's `agents.start` rate limit during preparation for batch 156. The
API returned HTTP 429; its pinned running implementation checks the limit
before dispatch, and a status check confirmed that the requested job ID did not
exist. That specific checkpoint was reconciled with this evidence. The runner
now recognizes only that exact rate-limit response from the pinned handler,
rechecks the job's absence, and waits before retrying the same ID. Other
submission errors remain unknown and are not retried automatically. A live
resume revalidated the first three registrations and observed the rate-limited
wait; this is not a general test of interrupted-job recovery. The rate limit
is respected rather than reset or bypassed.

The workbench accepts a direct repository-source reference as
`?repository_file=<64-hex-id>&batch=<registered-batch>`. It validates both
fields, uses the existing bounded Orion reader, labels the source as a dated
untrusted snapshot and pages long text. A live check confirmed that the running
workbench serves the updated page and that the matching batch-121 API read
succeeds; the workbench regression suite passed. The new view has not yet been
visually verified in a browser because the unrelated macOS prompt still covers
the application.

### Compact repository update graph — 2026-12-04

Isolated Orion job `wrk_c1fff183c2bc4c39b0416375225a3972` built the additive
`Repository Update 20261204-151446` layer from the verified registrations for
batches 121 through 151. It adds one update hub and 28 project nodes with
6,020 direct workbench source links. The project edges express recorded folder
membership, not semantic relationships; the 6,020 source links are not 6,020
Obsidian nodes. Source contents remain in the dated, filtered Orion indexes.
The worker checked index and stage-manifest hashes and private ACLs; a real
disposable graph build preceded installation. All 57 generated wikilinks
resolved, all 6,020 references were counted and deduplicated, and one source
from each of the seven batches was read through the workbench API. Rendered
Obsidian and browser interactions are not yet verified while the separate
macOS prompt is present.

`scripts/run_orion_repository_delta_graph.py` selects contiguous registered
batches beginning with `--start-batch` (default 121), checks their pins and
refuses to replace an existing dated layer. After later batches are registered,
start a new additive update at the first batch not already represented to avoid
duplicating earlier project nodes. Node Status v1.0.6 is installed on disk and
counts update project nodes separately; a plugin reload was pending at the time.

### Obsidian verification and overlapping engineering layers (2026-12-04)

After the unrelated macOS prompt cleared, JetKVM showed the actual overview
vault. Opening `Repository Update 20261204-151446` displayed its 28 project
nodes in Obsidian Local Graph; the hub describes 6,020 dated source references.
Opening `Engineering Books 20261204-154358` displayed the six-document hub and
its connected document nodes. These are membership edges, not asserted semantic
relationships. Actual captures are in the private local `SecondBrainBridge`
captures directory as `obsidian-repository-update-node-status-20261204.png`
and `obsidian-engineering-node-status-20261204.png`.
From the engineering hub, a physical JetKVM interaction opened `Chapter 7`,
then its first source-page link opened the workbench in Safari and displayed
page 1 of 42 from the dated Orion index. The extracted text has no OCR and may
not preserve the source layout. The observed page is retained privately as
`obsidian-engineering-page-open-20261204.png`; the graph was returned to the
foreground afterward.

Node Status v1.0.7 was installed from the reviewed local source with a private
backup of the preceding files. After toggling the plugin in Obsidian and opening
its panel, the actual UI displayed the two engineering layers separately: six
document nodes at 15:43 UTC and three at 13:57 UTC, with an overlap warning.
These are node counts, not nine unique documents. At the time of observation it
reported 8,046 Markdown notes in the overview vault; this count can change as
learnings arrive and is not the number of all indexed Orion files. The panel's
separately dated 83,885 Orion repository count is an older snapshot, not the
current federated index total.

Repository batch 156 remains checkpointed after a previously confirmed
pre-dispatch rate-limit rejection. A fresh `agents.status` check timed out
starting Ubuntu; a Windows-side WSL listing showed Ubuntu stopped while
Docker Desktop's separate WSL distribution was running. Native Orion search
and typed Windows jobs remain available. A later bounded `wsl ... /bin/true`
returned exit zero, but a subsequent `agents.status` still timed out. Do not
infer that the batch ran or restart shared WSL/Docker to clear this condition.
A later probe took 14.47 seconds to start Ubuntu, longer than the API's
10-second subprocess timeout. Once warm, Python and the job-status runner
responded quickly and the latter returned `job not found` for the recorded ID.
The checkpointed batch runner was resumed with that same ID; see its subsequent
checkpoint and job receipts for actual completion and registration.
The resumed run completed and registered batches 156, 161 and 166 with 535,
758 and 73 filtered files respectively, each with a verified source read. A
fresh shared search reported 91,271 filtered records across 43 available
batches, including 22 previously recovered partial shards. The 170-folder
inventory has now been traversed by the staged batch sequence, but this is
not proof that every folder, excluded file, or other data source is indexed.
The separately installed hosted ChatGPT connector still returned internal
errors for read-only list and search calls on this date; the cause is unknown.

Job `wrk_3b6ce15798224fa1aeff7b455f190ccb` added a compact repository update
layer for batches 156, 161 and 166: 11 project nodes, one hub and 1,366 source
links. Its disposable fixture passed first; the installed layer's wikilinks and
source-link identities were checked, and its actual Local Graph was opened in
Obsidian. The private JetKVM capture is
`obsidian-repository-final-index-20261204.png`.

Node Status v1.0.8 adds an on-demand loopback check of the live workbench's
repository source status; it does not poll in the background. It validates the
workbench identity and displays the checked record count, available and
registered batches, partial-batch count and timestamp separately from the old
projection's file-note count. The actual Obsidian button was clicked through
JetKVM and displayed 91,271 records and 43/43 available batches. The user must
click again for a later check; these filtered records can include dependencies
and are not unique graph nodes. The UI does not establish hosted-agent access.

### Cross-agent status and Claude export (2026-12-04)

The workbench now distinguishes the installed ChatGPT connector's observed
MCP internal error from its older offline report. It also records that a
Claude Code session searched and read the Orion memory snapshot, including its
incorrect description of that snapshot as live. The status panel's timestamps
are labeled **Recorded**: these retrospective records were written after the
dated checks and are not new provider health checks. Claude desktop/hosted
retrieval and write-back remain unverified. Local observation and workbench
tests passed, and the restarted loopback service returned the updated states.
Read-only Vercel project administration returned HTTP 403; that alone does not
establish the connector failure's cause. No hosted relay or poller was started.

Safari's signed-in Claude account matched the owner's email and organization.
The account's Privacy export screen showed all conversations, users and
projects selected. The service sent an eight-digit confirmation email to the
matching Gmail account; the existing JetKVM verification executor supports
only its configured six-digit or Skool routes, so it did not enter the code.
The user was asked to complete the visible challenge. A requested email code is
not an export receipt: no completed export, archive download or ingestion is
claimed. A later attempt must inspect the current screen and use a fresh code
if this one expired. Anthropic says exports omit original uploaded files and
may link to artifacts rather than include their contents.

### Offline learning-count interpretation (2026-12-04)

The removable memory vault was unavailable again. The retained private outbox
contained 227 candidates at the time of the check, but it also retains copies
after successful synchronization. Therefore this is a count awaiting comparison
against the vault, not proof that 227 candidates are missing from it. The local
status, federated search and graph-status responses now include the count's
basis and explanation; the workbench uses the same distinction. A real
temporary-vault test synchronized a candidate, disconnected the vault and
reconnected it, confirming that the offline count can include an already copied
record. The watcher continues to reconcile records when the drive returns;
the count and availability can change.
