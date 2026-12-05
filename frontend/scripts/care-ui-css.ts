import { dirname } from "node:path";
import tailwind from "@tailwindcss/postcss";
import postcss, { type AtRule } from "postcss";
import type { Plugin } from "vite";

/** The federated stylesheet is loaded into an existing CARE document. */
export function scopedCareUi(): Plugin {
  return {
    name: "lab-connect-care-ui",
    enforce: "pre",
    async transform(input, id) {
      if (!id.endsWith("/src/care-ui.css")) return;
      const built = await postcss([
        tailwind({ base: dirname(id), optimize: { minify: false } }),
      ]).process(input, { from: id });
      for (const message of built.messages) {
        if (message.type === "dependency") this.addWatchFile(message.file);
      }
      const root = built.root;
      const globalDefinitions: AtRule[] = [];
      const names = new Map<string, string>();
      root.walkAtRules("keyframes", (rule) => {
        names.set(rule.params, `lab-connect-${rule.params}`);
      });
      root.walkDecls((decl) => {
        if (!/(animation|animate)/.test(decl.prop)) return;
        decl.value = decl.value.replace(
          /[\w-]+/g,
          (word) => names.get(word) ?? word,
        );
      });
      root.walkAtRules((rule) => {
        if (rule.name === "keyframes") rule.params = names.get(rule.params)!;
        if (rule.name === "property" || rule.name === "keyframes") {
          globalDefinitions.push(rule.clone());
          rule.remove();
        }
      });
      root.walkRules((rule) => {
        rule.selector = rule.selector
          .replaceAll(":root", ":scope")
          .replaceAll(":host", ":scope");
      });
      // Prefix Tailwind's registered custom properties, which would otherwise
      // affect the host even when all the ordinary rules are scoped.
      const output = postcss.root();
      output.append(...globalDefinitions);
      const scope = postcss.atRule({
        name: "scope",
        params: "(.lc, .lc-portal)",
      });
      for (const node of [...root.nodes]) scope.append(node);
      output.append(scope);
      return {
        code: output.toString().replaceAll("--tw-", "--lab-connect-tw-"),
        map: null,
      };
    },
  };
}
