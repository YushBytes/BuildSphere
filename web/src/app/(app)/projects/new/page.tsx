"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { useWorkspace } from "@/components/providers";
import { Field, Input, Textarea } from "@/components/ui/form";
import { PageHeader } from "@/components/ui/page";
import { Button, ButtonLink, Notice, Panel } from "@/components/ui/primitives";
import { ApiError } from "@/lib/api/client";
import { platform } from "@/lib/api/endpoints";

/**
 * Project creation uses the backend's ProjectCreate contract exactly: name (required) and description. An idea or a
 * repository is added afterwards in Intelligence or Project Intelligence, which have their own APIs.
 */
export default function NewProjectPage() {
  const { current } = useWorkspace();
  const router = useRouter();
  const client = useQueryClient();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [next, setNext] = useState<"overview" | "intelligence" | "repository">("overview");
  const mutation = useMutation({
    mutationFn: () => platform.createProject(current?.organization.id as string, { name: name.trim(), description: description.trim() || null }),
    onSuccess: async (project) => {
      await client.invalidateQueries({ queryKey: ["projects"] });
      router.push(next === "overview" ? `/projects/${project.id}` : `/projects/${project.id}/${next}`);
    },
  });
  const error = mutation.error instanceof ApiError ? mutation.error : null;
  const nameError = error?.fieldErrors.find((f) => f.field === "name")?.message;

  return (
    <div className="max-w-2xl space-y-4">
      <PageHeader title="New project" description={`Create a project in ${current?.organization.name ?? "the current workspace"}.`} />
      {!current ? (
        <Notice tone="warning" title="No workspace">Create or select a workspace first (Settings).</Notice>
      ) : (
        <Panel>
          <form
            className="space-y-4"
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              if (name.trim()) mutation.mutate();
            }}
          >
            <Field label="Name" required error={nameError ?? (name.length > 0 && !name.trim() ? "A name is required." : undefined)}>
              {(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value)} maxLength={200} required autoFocus />}
            </Field>
            <Field label="Description" hint="Optional. What this project is for.">
              {(p) => <Textarea {...p} value={description} onChange={(e) => setDescription(e.target.value)} maxLength={2000} />}
            </Field>
            <fieldset className="space-y-1.5">
              <legend className="text-xs font-medium">After creating</legend>
              {([
                ["overview", "Open the project overview"],
                ["intelligence", "Describe an idea (BuildSphere Intelligence)"],
                ["repository", "Import a repository (Project Intelligence)"],
              ] as const).map(([value, label]) => (
                <label key={value} className="flex items-center gap-2 text-[13px]">
                  <input type="radio" name="next" value={value} checked={next === value} onChange={() => setNext(value)} className="accent-[var(--accent)]" />
                  {label}
                </label>
              ))}
            </fieldset>
            {error && !nameError && <Notice tone="danger" title="The project was not created">{error.detail}</Notice>}
            <div className="flex gap-2">
              <Button type="submit" variant="primary" disabled={!name.trim() || mutation.isPending}>{mutation.isPending ? "Creating…" : "Create project"}</Button>
              <ButtonLink href="/projects">Cancel</ButtonLink>
            </div>
          </form>
        </Panel>
      )}
    </div>
  );
}
