import { acquisition, type AcquisitionPreview } from "@/lib/api/acquisition";
import { ApiError } from "@/lib/api/client";
import { folderSelection, packageFolder } from "@/lib/source-archive";

export type ImportMode = "github" | "archive" | "folder";
export type ImportSource =
  | { mode: "github"; url: string; ref: string; credential: string }
  | { mode: "archive"; file: File }
  | { mode: "folder"; files: File[] };

export type Attempt = {
  key: string;
  preview?: AcquisitionPreview;
};

const sensitiveName = /^(?:\.env(?:\..+)?|\.npmrc|\.pypirc|\.netrc|id_rsa|id_ed25519|credentials\.json)$|\.(?:pem|p12|pfx|key)$/i;

export function selectFolder(files: File[]) {
  return folderSelection(files).selected.filter((file) => {
    // Leave common example templates in the selected source.
    if (/^\.env\.(?:example|sample|template)$/i.test(file.name)) return true;
    return !sensitiveName.test(file.name);
  });
}

export function githubRepository(value: string): string {
  const match = /^https:\/\/github\.com\/([a-z\d](?:[a-z\d-]{0,38}))\/([\w.-]{1,104})\/?$/i.exec(value.trim());
  const repository = match?.[2]?.replace(/\.git$/i, "");
  if (!match || !repository || repository === "." || repository === ".." || repository.length > 100) {
    throw new Error("Enter a GitHub repository URL in the form https://github.com/owner/repository.");
  }
  return `https://github.com/${match[1]}/${repository}`;
}

export function sourceName(source: ImportSource): string {
  if (source.mode === "github") return source.url.split("/").at(-1) || "Imported project";
  if (source.mode === "archive") return source.file.name.replace(/\.zip$/i, "") || "Imported project";
  const path = source.files[0]?.webkitRelativePath;
  return path?.split("/")[0] || "Imported project";
}

export async function submitSource(project: string, source: ImportSource, attempt: Attempt) {
  if (source.mode === "github") {
    const preview = attempt.preview ?? await acquisition.preview(project, {
      kind: "github", url: source.url, ref: source.ref || null, credential_ref: source.credential || null,
    });
    if (!preview.verified || !preview.commit_sha) {
      throw new Error("The repository revision could not be verified. Check the repository address, revision and permissions.");
    }
    attempt.preview = preview;
    return acquisition.github(project, {
      repository_url: preview.url,
      ref: source.ref || null,
      expected_commit_sha: preview.commit_sha,
      ...(source.credential ? { credential_ref: source.credential } : {}),
    }, attempt.key);
  }
  const { limits } = await acquisition.capabilities(project);
  const archive = source.mode === "archive" ? source.file : await packageFolder(source.files, limits.archive_bytes, limits.files);
  if (archive.size > limits.archive_bytes) {
    throw new Error("This ZIP is above the configured upload limit. Choose a smaller archive.");
  }
  return acquisition.archive(project, archive, attempt.key);
}

export function importError(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    if (error.status === 401 || error.status === 403) return "Check your workspace and repository permissions before retrying.";
    if (error.status === 404) return "The selected project, repository or import could not be found. Check the source and access.";
    if (error.status === 413) return "The source exceeds the upload limit. Choose a smaller project or archive.";
    if (error.status === 429) return "The service is busy. Wait a moment, then retry.";
    if (error.status === 0 || error.status >= 500) return fallback;
    return error.detail;
  }
  return error instanceof Error ? error.message : fallback;
}

