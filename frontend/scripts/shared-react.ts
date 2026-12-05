import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import type { Plugin } from "vite";

const require = createRequire(import.meta.url);
const store = "use-sync-external-store/shim";
const selector = store + "/with-selector";

/**
 * Base UI supports older React with two CommonJS shims. The CARE host always
 * provides React 19 over ESM federation. A nested require("react") would bind
 * the shim's hooks to a second dispatcher.
 */
export function sharedReactStore(): Plugin {
  const virtual = "\0labconnect-host-store:";
  return {
    name: "care-react-store",
    enforce: "pre",
    resolveId(id) {
      if (id === store || id === selector) return virtual + id;
    },
    load(id) {
      if (id === virtual + store)
        return 'import * as React from "react"; export const useSyncExternalStore = React.useSyncExternalStore;';
      if (id !== virtual + selector) return;
      // Keep React's maintained selector/equality implementation. Translate
      // the pinned module boundary to ESM so federation can rewrite its import.
      const root = dirname(
        require.resolve("use-sync-external-store/package.json"),
      );
      const file = join(
        root,
        "cjs/use-sync-external-store-with-selector.production.js",
      );
      const source = readFileSync(file, "utf8");
      const imported = 'var React = require("react");';
      const exported = "exports.useSyncExternalStoreWithSelector =";
      if (!source.includes(imported) || !source.includes(exported))
        this.error(
          "Review the use-sync-external-store ESM adapter after this dependency update.",
        );
      return source
        .replace(imported, 'import * as React from "react";')
        .replace(exported, "export const useSyncExternalStoreWithSelector =");
    },
    generateBundle: {
      order: "post",
      handler(_, bundle) {
        const referenced = new Set(
          Object.values(bundle).flatMap((file) =>
            file.type === "chunk"
              ? [
                  ...file.imports,
                  ...file.dynamicImports,
                  ...file.referencedFiles,
                ]
              : [],
          ),
        );
        for (const file of Object.values(bundle)) {
          if (file.type !== "chunk") continue;
          const runtime = Object.entries(file.modules).some(
            ([id, module]) =>
              module.renderedLength &&
              /\/node_modules\/react\/cjs\/react\.(production|development)\.js$/.test(
                id,
              ),
          );
          if (!runtime) continue;
          // Federation removes its disabled fallback entries after Rollup split
          // their dependencies. Drop their orphaned vendor chunk as well.
          if (!file.isEntry && !referenced.has(file.fileName))
            delete bundle[file.fileName];
          else
            this.error(
              "Remote references a second React runtime: " + file.fileName,
            );
        }
      },
    },
  };
}
