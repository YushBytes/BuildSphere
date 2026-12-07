# Component system

A compact design system for a dense engineering product: graphite dark surfaces, warm light surfaces, readable system typography and one restrained blue action color. Components use semantic tokens only, never raw colours.

## Tokens (`web/src/app/globals.css`)

| Token | Purpose |
|---|---|
| `bg`, `surface`, `surface-2`, `surface-3` | Background and layered surfaces |
| `border`, `border-strong` | Subtle and emphasised borders |
| `fg`, `muted`, `subtle` | Text hierarchy |
| `accent`, `accent-bg` | Interactive emphasis (one restrained blue) |
| `success`, `danger`, `warning`, `info`, `incomplete`, `neutral` (+ `-bg`) | State tones |
| `code`, `diff-add`, `diff-del` | Code and diff surfaces |

The light theme (`[data-theme="light"]`) redefines the same variables, so components are unchanged. Radii are small (4–8 px); type is 13–14 px with a mono face for ids and hashes, and numbers use tabular figures.

## State vocabulary (`web/src/lib/status.ts`)

Every backend state renders with its real name (`labelOf`), coloured by tone (`toneOf`).

| Tone | Examples |
|---|---|
| success | PASS, succeeded, VERIFIED, PUSHED, approved |
| danger | FAIL, failed, REJECTED, FAILED_VERIFICATION |
| warning | BLOCKED, NEEDS_HUMAN_REVIEW, awaiting approval, PARTIALLY_VERIFIED, stale |
| info | running, queued, VALIDATING, BUILDING, DEPLOYING (pulsing dot) |
| incomplete | INCOMPLETE, INCOMPLETE_VERIFICATION, unavailable |
| neutral | NOT_APPLICABLE, cancelled, archived |

The five quality gate outcomes (PASS, FAIL, BLOCKED, INCOMPLETE, NOT_APPLICABLE) each have a distinct tone and label and are never collapsed into success/failure. VERIFIED and PARTIALLY_VERIFIED are visually distinct.

## Primitives (`web/src/components/ui`)

| Component | Use |
|---|---|
| `StatusBadge`, `Badge` | A state or label; the dot pulses for active states |
| `Button`, `ButtonLink` | Variants primary, secondary, ghost, danger; sizes sm, md |
| `Panel` | Bordered section with optional header, description and actions |
| `PageHeader`, `Section` | Page title, description, status and primary actions |
| `KeyValue`, `Stat`, `Hash`, `Notice` | Facts; a metric tile; a truncated hash with copy; inline notice (role `alert` for danger) |
| `DataTable`, `Pager`, `Tabs`, `TabPanel` | Accessible table (caption, responsive columns, client paging); server paging; ARIA tabs |
| `QueryState`, `LoadingBlock`, `Skeleton`, `EmptyState`, `ErrorState`, `Unavailable` | All loading / empty / error / unavailable states |
| `ConfirmDialog` | Consequential actions: native modal, disabled until confirmed, backend error shown inline, closes only on success |
| `Field`, `Input`, `Textarea`, `Select`, `Checkbox` | Labelled controls with hint and error wiring (`aria-describedby`, `aria-invalid`) |
| `CodeBlock`, `JsonView`, `DiffView` | Read-only code, structured evidence and unified diffs (text only; nothing is executed) |

## Feature components

| Component | Use |
|---|---|
| `components/shell/*` | Grouped navigation, workspace and project context, breadcrumbs, theme/account controls, development-identity banner and Ctrl/Cmd-K page navigation |
| `components/shell/project-context.ts` | Project selection preference and route-aware project context |
| `components/delivery/capabilities.tsx` | `CapabilityNotice` (what is actually available) and `ProviderBadge` ("fake · not live") |
| `components/delivery/register-environment.tsx` | Admin registration of targets and environments |
| `components/audit/audit-table.tsx` | Read-only audit history with filters; sensitive metadata keys are never shown |
| `components/xray/graph-canvas.tsx` | Deterministic SVG graph: focusable nodes, zoom and pan |

## Patterns

- **Approval:** a notice explaining what is pending, then "Review and approve", then a `ConfirmDialog`. The dialog shows the exact diff, plan or specification and the hash, requires a checkbox (and a high-risk acknowledgement where the backend requires one), sends the hash to the real endpoint, and waits for the backend.
- **Model output:** always labelled ("Model-generated", "hypothesis", origin badges explicit / inferred / recommendation, provenance check).
- **Evidence:** file:line references in mono; the evidence basis (declared, resolved or derived vs inferred or heuristic) is shown as a badge where the backend provides it.
- **Unavailable capability:** `Unavailable` or a `Notice`, never a disabled-but-fake control.
