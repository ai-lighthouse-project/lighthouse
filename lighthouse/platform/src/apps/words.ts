// Words of the apps' contract: an AppError's kind as the protocol says it, and a manifest's template filled in (an
// app's agent's name: "{app} in {folder}").
import type { AppError } from "../interfaces/dispatch.ts";

/** An AppError's kind as the protocol says it. */
export function kindOfError(err: AppError): string {
  if (err.kind) return err.kind;
  const kinds: Record<number, string> = {
    400: "invalid",
    401: "refused",
    403: "refused",
    404: "not_found",
    409: "refused",
    410: "gone",
    413: "invalid",
    502: "gone",
    503: "gone",
  };
  return kinds[err.status] ?? "error";
}

/** A manifest's template filled in: each {name} its field's value ({{ and }} braces of its own). */
export function format(template: string, fields: Record<string, string>): string {
  return template.replace(/\{\{|\}\}|\{(\w*)\}/g, (all, key: string | undefined) =>
    all === "{{" ? "{" : all === "}}" ? "}" : key !== undefined && key in fields ? fields[key] : all,
  );
}
