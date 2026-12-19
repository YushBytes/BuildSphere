import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import {
  PlanEditor,
  type Plan,
  type Step,
} from "@/app/(app)/projects/[projectId]/backend-testing/plan-editor";

const request = (name: string): Step => ({
  title: `Validate ${name} data`,
  method: "POST",
  path: "/items",
  identity: "none",
  body: { name },
  expected_status: 201,
  category: "contract",
  assertions: [
    { kind: "json_equals", pointer: "/name", expected: name, schema_value: {} },
  ],
});

describe("reviewed backend scenario editing", () => {
  it("keeps the remaining request's displayed JSON aligned with the submitted plan", async () => {
    const user = userEvent.setup();
    const second = request("second");
    const plan: Plan = {
      title: "Review request removal",
      steps: [request("first"), second],
    };
    const onSave = vi.fn();
    render(
      <PlanEditor
        plan={plan}
        busy={false}
        onSave={onSave}
        onCancel={vi.fn()}
      />,
    );
    await user.click(
      screen.getAllByRole("button", {
        name: "Remove request",
      })[0]!,
    );
    expect(
      screen.getByLabelText("Request JSON body", { exact: true }),
    ).toHaveValue(JSON.stringify(second.body, null, 2));
    expect(
      screen.getByLabelText("Expected JSON value", { exact: true }),
    ).toHaveValue('"second"');
    await user.click(
      screen.getByRole("button", {
        name: "Save reviewed scenario",
      }),
    );
    expect(onSave).toHaveBeenCalledWith({ title: plan.title, steps: [second] });
  });

  it("preserves an invalid JSON edit when an earlier assertion is removed", async () => {
    const user = userEvent.setup();
    const step = request("first");
    const second = {
      ...step.assertions[0]!,
      pointer: "/other",
      expected: "second",
    };
    step.assertions.push(second);
    const onSave = vi.fn();
    render(
      <PlanEditor
        plan={{ title: "Review assertion removal", steps: [step] }}
        busy={false}
        onSave={onSave}
        onCancel={vi.fn()}
      />,
    );
    fireEvent.change(
      screen.getAllByLabelText("Expected JSON value", { exact: true })[1]!,
      { target: { value: '{"unfinished":' } },
    );
    await user.click(
      screen.getAllByRole("button", {
        name: "Remove assertion",
      })[0]!,
    );
    const retained = screen.getByLabelText("Expected JSON value", {
      exact: true,
    }) as HTMLTextAreaElement;
    expect(retained).toHaveValue('{"unfinished":');
    expect(retained.checkValidity()).toBe(false);
    await user.click(
      screen.getByRole("button", {
        name: "Save reviewed scenario",
      }),
    );
    expect(onSave).not.toHaveBeenCalled();
    fireEvent.change(retained, { target: { value: '"second"' } });
    await user.click(
      screen.getByRole("button", {
        name: "Save reviewed scenario",
      }),
    );
    expect(onSave).toHaveBeenCalledWith({
      title: "Review assertion removal",
      steps: [{ ...step, assertions: [second] }],
    });
  });
});
