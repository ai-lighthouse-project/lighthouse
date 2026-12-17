// The boundary lint fails what it should (eslint.config.mjs, imports.mjs), on modules as each package would have them:
// `node --test frontend/lint/` (`pnpm lint` runs it).
import assert from "node:assert/strict";
import path from "node:path";
import { describe, it } from "node:test";
import { ESLint } from "eslint";

const ROOT = path.resolve(import.meta.dirname, "../..");
const eslint = new ESLint({ cwd: ROOT });
/** The rules a module would break, at `file` (under the root), as the lint has them: [rule, message]. */
async function broken(file, code) {
  const [result] = await eslint.lintText(code, { filePath: path.join(ROOT, file) });
  return result.messages.map((m) => [m.ruleId, m.message]);
}
const rules = async (file, code) => (await broken(file, code)).map(([rule]) => rule);

describe("the boundaries between packages", () => {
  it("fail a relative import into another package, and one out of every package", async () => {
    const into = await broken(
      "frontend/compositor/src/features/x.ts",
      'import { plural } from "../../../packages/ui/src/format";\nexport const n = plural;\n',
    );
    assert.deepEqual(
      into.map(([r]) => r),
      ["workspace/imports"],
    );
    assert.match(into[0][1], /reaches into @lighthouse\/ui: import it by its name/);
    const out = await broken("frontend/packages/ui/src/x.ts", 'import "../../../../agent_layer/x";\n');
    assert.match(out[0][1], /reaches out of @lighthouse\/ui \(agent_layer\/x\)/);
  });

  it("pass a package's own modules by a path, another's by its name, and Lighthouse's shipped test helpers", async () => {
    assert.deepEqual(
      await rules(
        "frontend/compositor/src/features/x.ts",
        'import { plural } from "@lighthouse/ui/format";\nimport { PROTOCOL } from "@lighthouse/protocol";\n' +
          'import { usePlatform } from "../core/store";\nimport fs from "node:fs";\nexport const x = [plural, PROTOCOL, usePlatform, fs];\n',
      ),
      [],
    );
    assert.deepEqual(
      await rules("frontend/compositor/e2e/x.ts", 'export * from "../../../lighthouse/testing/e2e/test";\n'),
      [],
    );
  });

  it("fail a package that imports one its package.json does not name -- however it is imported", async () => {
    for (const code of [
      'import { usePlatform } from "@lighthouse/compositor";\nexport const x = usePlatform;\n',
      'export * from "left-pad";\n',
      'export const x = import("zustand");\n',
      'export type K = typeof import("left-pad");\n',
    ])
      assert.deepEqual(await rules("frontend/packages/ui/src/x.ts", code), ["workspace/imports"], code);
    assert.deepEqual(await rules("frontend/desktop/src/x.ts", 'import "react";\n'), ["workspace/imports"]);
  });
});

describe("the packages that run anywhere (the protocol's core, the tokens)", () => {
  it("fail a browser's API, and Node's", async () => {
    assert.deepEqual(await rules("frontend/packages/protocol/src/x.ts", "export const t = document.title;\n"), [
      "no-restricted-globals",
    ]);
    assert.deepEqual(await rules("frontend/packages/protocol/src/x.ts", "export const w = window;\n"), [
      "no-restricted-globals",
    ]);
    assert.deepEqual(await rules("frontend/packages/tokens/src/x.ts", "export const e = process.env;\n"), [
      "no-restricted-globals",
    ]);
    assert.deepEqual(
      await rules("frontend/packages/protocol/src/x.ts", 'import fs from "node:fs";\nexport const f = fs;\n'),
      ["no-restricted-imports"],
    );
  });

  it("pass what both have, and Node's in their tests", async () => {
    assert.deepEqual(
      await rules(
        "frontend/packages/protocol/src/x.ts",
        "export const e = new TextEncoder();\nexport const q = new URLSearchParams();\nqueueMicrotask(() => {});\n",
      ),
      [],
    );
    assert.deepEqual(
      await rules(
        "frontend/packages/protocol/src/x.test.ts",
        'import fs from "node:fs";\nexport const f = [fs, process];\n',
      ),
      [],
    );
    assert.deepEqual(await rules("frontend/packages/kit/src/x.js", "export const t = document.title;\n"), []); // (the kit is a browser's)
  });
});
