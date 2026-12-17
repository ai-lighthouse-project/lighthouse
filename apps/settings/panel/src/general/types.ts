// ag's settings as config.read answers them (the system tier's `config`: application_layer/server/apps/config.py, the
// agent layer's config.toml read): what the panel shows of them.

export interface Settings {
  path: string;
  exists: boolean;
  text: string;
  version: string;
  /** why it doesn't parse ("": it does) */
  error: string;
  /** what this platform's environment sets over the file (LIGHTHOUSE_LLM_MODEL, ...) */
  env: Record<string, string>;
  llm: { model: string; api_base: string; key_env: string };
  policies: { default: string; available: string[] };
  pollers: { default: string[]; available: string[] };
  /** `harness`: [start] harness as written, the one a new agent starts on ("": none set; step 25) */
  cli: {
    gatherer: string;
    harness?: string;
    harnesses: Record<string, { command?: unknown; port?: number; upstream?: string }>;
  };
  /** after the model is set: what it runs on, in words */
  said?: string;
}

/** A harness a new agent can start on here (agents.harnesses: the default first). */
export interface Harness {
  name: string;
  label: string;
}
