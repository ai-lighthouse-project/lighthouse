// The panel's unit tests' `lighthouse`: @lighthouse/kit/testing's FakeLighthouse as Settings' own -- its manifest's capabilities
// (../../app.toml's), first party, bound to its instance of group g -- each call answered by `answers` (a value, or
// fn(args) -> it; thrown: refused) or the fake's default, and kept (`fake.made(call)`).
import { FakeLighthouse } from "@lighthouse/kit/testing";
import { setLighthouse, type PanelLighthouse } from "./lighthouse";

export const CAPABILITIES = {
  config: true,
  manage_apps: true,
  machines: true,
  notifications: true,
  home: true,
  organize: true,
  layout: true,
  chat: true,
};

export function fakeLighthouse(answers: Record<string, unknown> = {}): FakeLighthouse {
  const fake = new FakeLighthouse({
    manifest: { name: "settings", label: "Settings", capabilities: CAPABILITIES },
    firstParty: true,
    instance: { app: "settings", label: "Settings", group: "", id: "s0000000000000001", title: "", folder: null },
    answers: answers as Record<string, unknown>,
  });
  setLighthouse(fake.lighthouse as unknown as PanelLighthouse);
  return fake;
}
