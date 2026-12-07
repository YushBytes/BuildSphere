# Final implementation plan

This plan closes repository-verifiable gaps first, then requires external owner/infrastructure inputs. It is not a deployment authorization.

| Order | Work | Owner/dependency | Test/evidence | Acceptance |
|---|---|---|---|---|
| 1 | Keep Phase 0–12 systems as implemented; use final-completion matrix as gap ledger | Repository maintainers | Source, system suites, current CI run | Each claim carries source/test evidence and an explicit external state |
| 2 | Correct stale OIDC setup/security documentation and provide safe configuration examples | Repository | Docs review; config preflight tests | No doc says `dev_header` is the only mode; no credentials in examples |
| 3 | Complete current GitHub Actions run for the frontend rebuild SHA | GitHub Actions | Run `47761782770`; inspect final job/step and logs on failure | All seven jobs final success or root cause and tested fix documented |
| 4 | Maintain production preflight, local verification and runbooks | Repository | `scripts/check_production_config.py`, operation tests, Compose/CI | Configuration rejected safely when incomplete; deployment steps remain unexecuted |
| 5 | Register OIDC provider, provision Vault, choose GitHub App and target repository if writes are needed | User/operator-owned accounts | Real login/session and scoped secret/provider canary evidence | Readiness records actual successful use; no fake adapter claimed as live |
| 6 | Provision PostgreSQL, off-host backup/artifact storage and dedicated hardened worker | Infrastructure owner | Migration, backup/restore rehearsal, worker/gVisor probes | Restore meets operator-approved RPO/RTO; sandbox runs only on isolated host |
| 7 | Choose deployment platform; implement its provider only when selected | Product/operator decision and credentials | Provider contract plus disposable real-target failure/rollback tests | No production deployment; fake status never appears live |
| 8 | Independent security assessment and Python transitive lock | External reviewer / maintainers | Findings, lock audit and full CI | Critical/high findings closed; reproducible installation established |
| 9 | Re-run complete checks after any implementation change and record exact commit/run SHA | Repository maintainer | CI and required local tests | GitHub `main` equals intended SHA and current run is green |

## Stop condition

This work stops before deployment. An implementation is not accepted as complete merely because CI is green: live OIDC, Vault, production backup/restore, dedicated sandbox host, target provider verification and independent security review remain external acceptance gates.
