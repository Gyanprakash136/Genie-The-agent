# Final publication audit · 27 December 2026

**PUBLICATION BLOCKED — CORRECTIONS REQUIRED**

The developer confirmed the **AI Engineer · Build** track and the **Sunday, 27 December 2026, 11:59 PM IST** deadline through the official participant dashboard and organizer email. All three public commits and the latest recorded push fall within that window. The remaining blockers concern dataset rights, CI and release verification.

## Authority and scope

The participant-specific confirmation supersedes the earlier public cutoff for this audit. The dashboard and email were reported by the developer. The [AccioJob rules](https://acciojob.com/aiopen/rules) remain the source for the 21 December unlock and submission requirements. The [event overview](https://acciojob.com/aiopen) lists 27 December for the combined milestone.

The supplied dataset README identifies AI Engineer Build, describes data and gives the M6 minimum. I could not locate the gated Round 2 problem statement, full submission form, evaluator specification, dataset license, participant-specific unlock record or receipt in the repository, supplied archives or public sources. Project instructions and previous engineering reports are implementation evidence. The matrix distinguishes verified requirements from project expectations awaiting the brief.

## Compliance matrix

| Official requirement | Implementation evidence | Verification evidence | Status | Remaining action |
| --- | --- | --- | --- | --- |
| Fresh repository after 21 December unlock | Public, non-fork GitHub repository | Created 25 December, first commit 26 December | Satisfied | Retain original metadata |
| Work within submission window | Three public commits | All three predate the confirmed 27 December cutoff | Satisfied | Record the final submitted SHA and receipt |
| Submit repository, live link and three-line description by cutoff | Public repository and demo guide | No receipt, submitted SHA or live URL supplied | Unverified | Obtain portal receipt and exact submitted package |
| Repository visibility and access | GitHub reports public | Public access now. Specific visibility rule and original visibility unavailable | Unverified | Confirm public access requirements |
| Keep live link available through 31 January 2027 | Oracle deployment instructions and hosted checklist | No hosted acceptance evidence supplied | Unverified | Confirm URL and availability obligation |
| Solo work and AI use explanation | Engineering notes describe AI-assisted development | Rules permit AI tools. Authorship and walkthrough cannot be independently established | Unverified | Explain tools, decisions and independent checks |
| One 15–20 minute post-submission walkthrough with camera and microphone | Local demo script | No completion evidence | Unverified | Verify portal status and attempt rules |
| Seed supplied catalogue, retain IDs, reject closed restaurants and treat descriptions as untrusted | Validator, importer, search and policy code | Archive comparison, mapping checks and seeded integration test passed | Satisfied | Preserve authorized source and repeat on eligible build |
| M6, run at least 25 supplied intents end to end | Existing runner and historical 25-case records | Historical runs reached 25. Current Gemini stopped after 24 attempts | Partially satisfied | Confirm which run qualifies and whether rerun is allowed |
| Exact MCP tools and transport, pending track brief | Eleven typed tools at /mcp | Official SDK listed all eleven and called view_cart on seeded checkout | Unverified | Compare against original contract |
| Exact API requirements, pending track brief | POST /api/eval/token, commerce REST, chat SSE, health routes | Evaluation token and authenticated MCP smoke passed | Unverified | Obtain route, payload and authentication specification |
| Dataset redistribution and evaluator access | Ignored raw sources, public derived files | No distribution grant located | Unverified | Obtain written permissions and private provisioning instructions |

The implemented tool set is search_restaurants, get_menu, set_order_constraints, add_to_cart, view_cart, update_cart_item, remove_from_cart, preview_order, place_order, track_order and cancel_order. See [contracts](../mcp/TOOL_CONTRACTS.md). A successful discovery test covers the registered names and a read-only call. It does not establish hidden evaluator compatibility.

## Repository chronology

[GitHub repository metadata](https://api.github.com/repos/Gyanprakash136/Genie-The-agent), [commits](https://api.github.com/repos/Gyanprakash136/Genie-The-agent/commits) and [events](https://api.github.com/repos/Gyanprakash136/Genie-The-agent/events) were checked directly. Local HEAD and origin/main matched the remote at c3ae42a. One branch, no tags or releases. All commit author and committer times agreed.

| Event | UTC | IST |
| --- | --- | --- |
| GitHub repository creation | 25 Dec 07:23:31 | 25 Dec 12:53:31 |
| First commit 3fd331c | 26 Dec 12:33:09 | 26 Dec 18:03:09 |
| Branch CreateEvent | 26 Dec 12:33:40 | 26 Dec 18:03:40 |
| Commit 08f9186 | 26 Dec 19:07:24 | 27 Dec 00:37:24 |
| Commit c3ae42a | 26 Dec 20:16:30 | 27 Dec 01:46:30 |
| Latest PushEvent | 26 Dec 20:16:33 | 27 Dec 01:46:33 |
| Confirmed participant deadline | 27 Dec 18:29 | 27 Dec 23:59 |

The exact unlock hour is unavailable. Creation falls after the entire published unlock day. Current visibility and branch events do not establish initial visibility, the first public-access time or what was submitted. All recorded commits and the latest push predate the confirmed deadline. Local changes have no commit timestamp. The submission receipt remains separate evidence.

## Dataset rights and integrity

The archive directs contestants to seed the service and use the intents for evaluation. No redistribution license or explicit prohibition was found. Each publication category below is **Unresolved / clarification required**.

| Material | Exposure and handling |
| --- | --- |
| Raw JSON, CSV and archive README | Keep twiggy_genie_v1/ ignored. No raw dataset path in reachable Git history. |
| Transformed records and derived data | Already public under data/processed/city_centroids.json, data/manifests/ and data/reports/. Review these with the organizer. |
| Evaluation scenarios | Keep evals/scenarios/intents_v1.json ignored. Four tracked reports contain original prompt text. |
| Evaluation transcripts | Existing public reports contain conversation evidence. Hold new JSONL and journey records. |
| Derived examples, screenshots, metrics and reviews | Review dataset excerpts and supplied food images separately. Prefer aggregate results only after permission. |

The two local downloaded ZIPs and the six extracted files matched byte for byte. Local SHA-256 comparisons support consistency with those copies. No organizer-signed digest was available. The scenario fixture exactly matched the 40 original intent objects in order. The validator reconciled JSON and CSV with zero findings. The importer mapping matched all 120 restaurant IDs R001–R120 and 3,000 dish IDs D0001–D3000, restaurant associations, names, prices multiplied by 100 into integer paise, diet, allergens, Jain flags, spice, ratings, prep times, opening hours and open status. The observed spice scale includes zero. Dish availability defaults to true at import. Taxonomy, ranking, estimated ETA and city centroids are computed. These checks cover local files and mapping, not managed database contents.

## Security and personal information

The original inspection covered 338 tracked files, 38 modified files, no staged changes and 54 non-ignored untracked files before this report. Scans covered 473 distinct reachable and working-tree contents, including reports, example environments, deployment files and generated schemas. The scan compared local secret values without displaying them and checked provider key, JWT, bearer, confirmation, connection string, address, email and image metadata patterns. No matching live credentials, private customer addresses or service-role keys were identified. Pattern checks cannot exclude unknown secrets or visually embedded information.

- **Public commit metadata** — all three commits contain a personal-provider author email. Confirm consent. Configure a GitHub privacy address for future commits. No history changes were made.
- **Public evaluation records** — evals/reports/formal_25_gemini_current.jsonl, formal_25_reviewed.json, targeted_gemini_acceptance.json and targeted_gpt_oss_postfix.json contain supplied prompt text. Four more local reports match original prompts. Review the whole reports directory for derived content and identifiers. Removing a file from a future tree would leave history accessible.
- **Fixtures** — connection strings in .env.example and configuration, logging and middleware tests are examples or test values. Invalid bearer and confirmation fixtures occur in phase 07 and 09 integration tests. Example emails in test_config.py and test_logging_and_exceptions.py are fixtures. The public Supabase publishable key is distinct from a privileged service-role secret.
- **Media** — five tracked WebP food assets and no tracked screenshots found. No EXIF or GPS marker was detected. Asset licensing remains unverified.
- **Scope** — .env and runtime Oracle secrets are ignored. The scan did not inspect private GitHub settings, secret stores, deleted remote references or external copies. No credentials were revoked.

## Clean checkout and CI

A disposable local clone of the verified public head used frozen uv and pnpm lockfiles, Python 3.12.13, pnpm 10.34.10 and local Node 25.9.0. CI targets Node 22 and pnpm 10. Both dependency installs, backend import, 114 backend unit tests, frontend build and Alembic upgrade passed. Migration 0016 is already tracked. The checkout lacks the local portal, reference logic, demo and latest reports.

Without private inputs the seed validation failed on missing restaurants.json, the evaluation runner failed on missing intents_v1.json, the dataset integration test failed and the unseeded MCP smoke failed. With the authorized archive copied privately and the intent fixture supplied, the dataset integration test passed. A fresh migration and seed then passed official SDK discovery and authenticated view_cart. No managed database was used.

[GitHub Actions](https://github.com/Gyanprakash136/Genie-The-agent/actions) reports all three runs failed. The latest frontend and Compose jobs passed. Backend failed at integration tests. The workflow on the public head provisions PostgreSQL and Redis without a dataset acquisition step. The missing files reproduce a failure locally. Remote logs would be needed to attribute every failing test.

The local candidate adds scripts/provision_dataset.py and optional private archive provisioning. Its workflow currently uses `secrets.TWIGGY_DATASET_ARCHIVE_URL` directly in a step condition. GitHub disallows this. Use a trusted job with an environment-variable condition or a shell check inside the provisioning step. Require the dataset for full acceptance and report skipped modules in public runs. The new workflow remains unverified on GitHub. [GitHub Actions secret handling](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets)

For an authorized reviewer, obtain the archive privately from the organizer. Use a disposable database and Redis, configure the local example environment with private values, then run:

```sh
uv sync --project apps/backend --frozen
uv run --project apps/backend python scripts/provision_dataset.py --archive-path /private/path/to/authorized.zip
pnpm --dir apps/frontend install --frozen-lockfile
uv run --project apps/backend python scripts/seed_dataset.py --validate-only
(cd apps/backend && uv run alembic upgrade head)
uv run --project apps/backend python scripts/seed_dataset.py
make dev-backend
```

In separate terminals use make dev-frontend and run `uv run --project apps/backend python evals/mcp_smoke.py --base-url http://127.0.0.1:8000`. For evaluation use evals/run_agent.py with an isolated backend, explicit free provider configuration and a new output path. The smoke test is read-only after token issuance. The evaluation approval flag permits simulated placements.

For CI use an approved private source with checksum validation in a trusted job. Keep credentials away from untrusted pull requests. Preserve mandatory dataset tests and report failures. The backend Docker build context excludes repository-level data. The new fallback under apps/backend/app/modules/search/city_centroids.json matches the derived file byte for byte. Hold that copy pending permission and verify an approved runtime source in the deployed image.

## Submission inventory and accuracy

| Artifact | Finding |
| --- | --- |
| README, architecture and development status | Present. Reconcile stale phase labels, conflicting browser claims and older benchmark summaries. |
| Authentication, security, MCP and integration docs | Present. Keep external-client verification limited to demonstrated clients. |
| Developer Portal and generated schemas | Local only. Include portal dependencies and generator together if authorized. |
| Evaluation methodology and records | Present. Latest Gemini review is local. Use 19/25 planned (76%), 24 attempted, three failures, two unresolved, one unattempted after rate limiting. The 86.4% figure covers decidable cases only. |
| Deployment and demo | Deployment guide and Oracle configuration tracked. The Oracle guide references an ignored .env.oracle.example file. Provide a reviewed template without secrets. Demo script and hosted checklist local only. Correct the demo status to SECOND_APPROVAL_REQUIRED. |
| Acceptance | Local browser acceptance is reported in README. Hosted acceptance remains unverified. Commerce and tracking are simulated. |

The latest local checkpoint reports 142 backend unit, 46 isolated integration and 25 frontend tests. Those counts belong to the working candidate. The public checkout independently passed 114 backend unit tests. The current Gemini run and historical results must stay distinct.

## Release decision and handoff

**Remaining publication blockers**

1. Obtain explicit permission for public derivatives and existing prompt excerpts (`data/manifests/`, `data/reports/`, `data/processed/city_centroids.json`, and existing public `evals/reports/` in `e291d13` and earlier commits), or agree on remediation and private delivery with the organizer. **Resolved for future commits:** removed `apps/backend/app/modules/search/city_centroids.json` from the working tree and added `.gitignore` / `.dockerignore` exclusions for new derived exports and `.jsonl` transcripts without rewriting Git history.
2. **CI workflow fixed locally:** `.github/workflows/ci.yml` no longer references `secrets.*` directly in `if:` expressions (uses `GITHUB_OUTPUT` + separate `backend` and `backend-dataset-integration` jobs), and local isolated `REQUIRE_DATASET_TESTS=1` passed 46/46 integration tests. Hosted GitHub Actions verification still requires an authorized push or workflow dispatch.
3. Confirm organizer permission to seed/use the challenge dataset inside the private hosted backend database without publicly redistributing raw files, then complete hosted deployment and live acceptance (`HOSTED_ACCEPTANCE_CHECKLIST.md`).

### Final release inventory

The working tree had 46 modified tracked files, 54 untracked files and no staged changes at the inventory check. Of the untracked files, 35 were evaluation reports. The following is a review list for Antigravity, subject to permissions and developer authorization.

| Disposition | Paths and review scope |
| --- | --- |
| Include reviewed source and tests | apps/backend/app/ and tests/, including agent/intent.py, agent/references.py, the new intent, NVIDIA and concierge tests, and integration guards. Exclude the derived centroid JSON pending clearance. Retain all migrations through 0016, pyproject.toml and uv.lock. |
| Include frontend | apps/frontend/src/ including App.tsx, AuthPanel, Checkout, developer-portal/ and recommendationPortions files, tests, package.json, pnpm-lock.yaml and build configuration. Review the five food assets separately. |
| Include reproducibility tools | Makefile, scripts/seed_dataset.py, scripts/provision_dataset.py, scripts/generate_mcp_tool_docs.py, evals/run_agent.py, evals/mcp_smoke.py, provider and journey scripts. Review embedded examples for original prompts. |
| Include after correction | .github/workflows/ci.yml, Dockerfiles, Compose, infra/oracle/, render.yaml, apps/frontend/vercel.json and sanitized environment templates. The Oracle example is ignored and needs an explicit safe template review. |
| Include reviewed documentation | README.md, ARCHITECTURE.md, DEVELOPMENT_STATUS.md, docs/agent/, docs/auth/, docs/mcp/, docs/demo/DEMO_SCRIPT.md, deployment checklist, security and evaluation methodology. Resolve broken links to withheld reports. Review the audit and handoff for private operational details before sharing. |
| Hold pending written permission | data/manifests/, data/reports/, data/processed/city_centroids.json, the identical backend centroid copy, evals/reports/ including the 35 local reports, prompt excerpts, derived examples and images. Review public history separately. |
| Keep private | .env, runtime secrets, original ZIPs, twiggy_genie_v1/, evals/scenarios/intents_v1.json, logs, private screenshots, generated dependency folders and caches. |

### Questions for organizers

1. May raw files, transformed records, city centroids, manifests, prompts, transcripts, screenshots, derived examples and aggregate results be published individually? What remediation is required for material already public?
2. How should reviewers and trusted CI obtain authorized data? What permissions cover supplied visual assets and third-party reference material?
3. Please supply the official Build brief, exact endpoint and tool contract, evaluation evidence requirements, required live links and walkthrough instructions. Does an earlier completed 25-intent run satisfy M6 when the newest run stopped at 24?

Antigravity can prepare the release privately. Hold further public updates until the distribution and CI issues are resolved. Verify the hosted link before submission. Git history and timestamps were preserved.

**PUBLICATION BLOCKED — CORRECTIONS REQUIRED**
