"use client";

import { useRef, useState } from "react";

export type Assertion = {
  kind: string;
  pointer: string;
  expected: unknown;
  schema_value: Record<string, unknown>;
};
export type Step = {
  title: string;
  method: string;
  path: string;
  identity: string;
  body: unknown;
  expected_status: number;
  assertions: Assertion[];
  category: string;
};
export type Plan = { title: string; steps: Step[] };
type EditableAssertion = Assertion & { editorKey: string };
type EditableStep = Omit<Step, "assertions"> & {
  editorKey: string;
  assertions: EditableAssertion[];
};
const assertionTypes = [
  "json_equals",
  "json_present",
  "json_absent",
  "header_equals",
  "body_contains",
  "schema",
  "latency_ms",
];

function JsonField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: unknown;
  onChange: (value: unknown) => void;
}) {
  const [text, setText] = useState(JSON.stringify(value, null, 2));
  const [error, setError] = useState("");
  return (
    <label>
      {label}
      <textarea
        aria-label={label}
        rows={3}
        value={text}
        onChange={(event) => {
          setText(event.target.value);
          try {
            onChange(JSON.parse(event.target.value));
            setError("");
            event.target.setCustomValidity("");
          } catch {
            setError("Enter valid JSON, including quotes around text values.");
            event.target.setCustomValidity("Enter valid JSON");
          }
        }}
      />
      {error && <span role="status">{error}</span>}
    </label>
  );
}

export function PlanEditor({
  plan,
  busy,
  onSave,
  onCancel,
}: {
  plan: Plan;
  busy: boolean;
  onSave: (plan: Plan) => void;
  onCancel: () => void;
}) {
  const keyCounter = useRef(0);
  const newKey = () => `added-${keyCounter.current++}`;
  const [draft, setDraft] = useState<{ title: string; steps: EditableStep[] }>(
    () => ({
      title: plan.title,
      steps: plan.steps.map((step, index) => ({
        ...step,
        editorKey: `request-${index}`,
        assertions: step.assertions.map((assertion, position) => ({
          ...assertion,
          editorKey: `assertion-${position}`,
        })),
      })),
    }),
  );
  const update = (index: number, change: Partial<EditableStep>) =>
    setDraft((value) => ({
      ...value,
      steps: value.steps.map((step, position) =>
        position === index ? { ...step, ...change } : step,
      ),
    }));
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        onSave({
          title: draft.title,
          steps: draft.steps.map((step) => ({
            title: step.title,
            method: step.method,
            path: step.path,
            identity: step.identity,
            body: step.body,
            expected_status: step.expected_status,
            category: step.category,
            assertions: step.assertions.map(
              ({ kind, pointer, expected, schema_value }) => ({
                kind,
                pointer,
                expected,
                schema_value,
              }),
            ),
          })),
        });
      }}
    >
      <label>
        Scenario title
        <input
          value={draft.title}
          minLength={8}
          maxLength={160}
          required
          onChange={(event) =>
            setDraft((value) => ({ ...value, title: event.target.value }))
          }
        />
      </label>
      {draft.steps.map((step, index) => (
        <fieldset key={step.editorKey}>
          <legend>Request {index + 1}</legend>
          <label>
            Request title
            <input
              value={step.title}
              minLength={3}
              maxLength={100}
              required
              onChange={(event) => update(index, { title: event.target.value })}
            />
          </label>
          <div className="backend-form-row">
            <label>
              Method
              <select
                value={step.method}
                onChange={(event) =>
                  update(index, { method: event.target.value })
                }
              >
                {[
                  "GET",
                  "POST",
                  "PUT",
                  "PATCH",
                  "DELETE",
                  "HEAD",
                  "OPTIONS",
                ].map((method) => (
                  <option key={method}>{method}</option>
                ))}
              </select>
            </label>
            <label>
              Path
              <input
                value={step.path}
                required
                maxLength={256}
                onChange={(event) =>
                  update(index, { path: event.target.value })
                }
              />
            </label>
          </div>
          <div className="backend-form-row">
            <label>
              Identity
              <select
                value={step.identity}
                onChange={(event) =>
                  update(index, { identity: event.target.value })
                }
              >
                {["none", "primary", "other", "invalid"].map((identity) => (
                  <option key={identity}>{identity}</option>
                ))}
              </select>
            </label>
            <label>
              Expected HTTP status
              <input
                type="number"
                min={100}
                max={599}
                value={step.expected_status}
                required
                onChange={(event) =>
                  update(index, { expected_status: Number(event.target.value) })
                }
              />
            </label>
          </div>
          <label>
            Validation purpose
            <select
              value={step.category}
              onChange={(event) =>
                update(index, { category: event.target.value })
              }
            >
              {[
                "contract",
                "authentication",
                "ownership",
                "invalid_input",
                "edge_case",
                "persistence",
                "security",
                "workflow",
              ].map((category) => (
                <option key={category}>{category}</option>
              ))}
            </select>
          </label>
          <JsonField
            label="Request JSON body"
            value={step.body}
            onChange={(body) => update(index, { body })}
          />
          {step.assertions.map((assertion, position) => (
            <fieldset key={assertion.editorKey}>
              <legend>Assertion {position + 1}</legend>
              <label>
                Assertion type
                <select
                  value={assertion.kind}
                  onChange={(event) =>
                    update(index, {
                      assertions: step.assertions.map((item, p) =>
                        p === position
                          ? { ...item, kind: event.target.value }
                          : item,
                      ),
                    })
                  }
                >
                  {assertionTypes.map((kind) => (
                    <option key={kind}>{kind}</option>
                  ))}
                </select>
              </label>
              <label>
                JSON pointer or header
                <input
                  value={assertion.pointer}
                  maxLength={160}
                  onChange={(event) =>
                    update(index, {
                      assertions: step.assertions.map((item, p) =>
                        p === position
                          ? { ...item, pointer: event.target.value }
                          : item,
                      ),
                    })
                  }
                />
              </label>
              <JsonField
                key={assertion.kind === "schema" ? "schema" : "expected"}
                label={
                  assertion.kind === "schema"
                    ? "Response JSON schema"
                    : "Expected JSON value"
                }
                value={
                  assertion.kind === "schema"
                    ? assertion.schema_value
                    : assertion.expected
                }
                onChange={(value) =>
                  update(index, {
                    assertions: step.assertions.map((item, p) =>
                      p === position
                        ? {
                            ...item,
                            ...(item.kind === "schema"
                              ? {
                                  schema_value: value as Record<
                                    string,
                                    unknown
                                  >,
                                }
                              : { expected: value }),
                          }
                        : item,
                    ),
                  })
                }
              />
              <button
                type="button"
                disabled={step.assertions.length === 1 || busy}
                onClick={() =>
                  update(index, {
                    assertions: step.assertions.filter(
                      (_, p) => p !== position,
                    ),
                  })
                }
              >
                Remove assertion
              </button>
            </fieldset>
          ))}
          <button
            type="button"
            disabled={step.assertions.length >= 8 || busy}
            onClick={() =>
              update(index, {
                assertions: [
                  ...step.assertions,
                  {
                    editorKey: newKey(),
                    kind: "json_present",
                    pointer: "/status",
                    expected: null,
                    schema_value: {},
                  },
                ],
              })
            }
          >
            Add assertion
          </button>
          <button
            type="button"
            disabled={draft.steps.length === 1 || busy}
            onClick={() =>
              setDraft((value) => ({
                ...value,
                steps: value.steps.filter((_, p) => p !== index),
              }))
            }
          >
            Remove request
          </button>
        </fieldset>
      ))}
      <button
        type="button"
        disabled={draft.steps.length >= 10 || busy}
        onClick={() => {
          const editorKey = newKey();
          setDraft((value) => ({
            ...value,
            steps: [
              ...value.steps,
              {
                editorKey,
                title: "Validate API response",
                method: "GET",
                path: "/",
                identity: "none",
                body: null,
                expected_status: 200,
                assertions: [
                  {
                    editorKey: `${editorKey}-first`,
                    kind: "json_present",
                    pointer: "/status",
                    expected: null,
                    schema_value: {},
                  },
                ],
                category: "contract",
              },
            ],
          }));
        }}
      >
        Add request
      </button>
      <p>
        Bind earlier response identifiers with {"{{1.id}}"}. Only bounded
        identifiers are supported. Status alone cannot establish correctness.
      </p>
      <button disabled={busy}>Save reviewed scenario</button>
      <button type="button" disabled={busy} onClick={onCancel}>
        Cancel editing
      </button>
    </form>
  );
}
