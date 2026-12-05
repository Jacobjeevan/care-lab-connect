// Install the source entries published by the official Care UI shadcn registry.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import postcss from "postcss";
import { format } from "prettier";

const revision = "f06d245b42dd5c58839dfeb0f2def2e7e40715a0";
const root = fileURLToPath(new URL("../", import.meta.url));
const sourceRoot = process.env.CARE_UI_SRC;
const check = process.argv.includes("--check");
if (
  sourceRoot &&
  execFileSync("git", ["-C", sourceRoot, "rev-parse", "HEAD"], {
    encoding: "utf8",
  }).trim() !== revision
) {
  throw new Error("CARE_UI_SRC does not match the pinned Care UI revision");
}
async function source(path) {
  if (sourceRoot) return readFile(join(sourceRoot, path), "utf8");
  const response = await fetch(
    `https://raw.githubusercontent.com/ohcnetwork/careui/${revision}/${path}`,
  );
  if (!response.ok)
    throw new Error(`Cannot retrieve ${path}: HTTP ${response.status}`);
  return response.text();
}
async function output(path, text, formatFile = true) {
  if (formatFile) text = await format(text, { filepath: path });
  const dest = join(root, path);
  if (check) {
    if ((await readFile(dest, "utf8")) !== text)
      throw new Error(`Installed Care UI source differs: ${path}`);
    return;
  }
  await mkdir(dirname(dest), { recursive: true });
  await writeFile(dest, text);
}

const components = [
  "alert",
  "alert-dialog",
  "badge",
  "button",
  "card",
  "checkbox",
  "dialog",
  "field",
  "input",
  "label",
  "native-select",
  "separator",
  "table",
  "tabs",
  "textarea",
  "typography",
];
const items = {};
for (const name of [...components, "use-auto-space"]) {
  const file = `public/registry/care-ui/${name}/${name}.json`;
  const entry = JSON.parse(await source(file));
  const raw = entry.files[0].content;
  if (entry.name !== name || entry.files.length !== 1)
    throw new Error(`Unexpected registry item: ${name}`);
  items[name] = createHash("sha256").update(raw).digest("hex");
  let installed = raw
    .replaceAll('"@/lib/utils"', '"cn"')
    .replaceAll('"@/components/ui/', '"./')
    .replaceAll('"@/hooks/use-auto-space"', '"./use-auto-space"');
  // Base UI creates these portals under body. Give their wrapper its own theme scope.
  if (name === "dialog" || name === "alert-dialog")
    installed = installed.replace(
      `data-slot="${name}-portal"`,
      `className="lc-portal" data-slot="${name}-portal"`,
    );
  await output(
    `src/registry/${name}.${name === "use-auto-space" ? "ts" : "tsx"}`,
    installed,
  );
}
const sheet = await source("src/index.css");
const tokens = postcss.root();
for (const node of postcss.parse(sheet).nodes) {
  if (
    node.type === "rule" &&
    /^(:root|\.dark|\.high-contrast|\[data-theme)/.test(node.selector)
  ) {
    const rule = node.clone();
    // Preserve the preferences set by CARE on documentElement when the tokens
    // are declared on a facility page or a portal instead of the entire app.
    rule.selector =
      node.selector === ":root"
        ? ":scope"
        : `:scope:where(${node.selector}, ${node.selector} *)`;
    tokens.append(rule);
  } else if (
    node.type === "atrule" &&
    (node.name === "theme" ||
      node.name === "custom-variant" ||
      (node.name === "utility" &&
        /^(rounded-squircle|hit-area)/.test(node.params)))
  )
    tokens.append(node.clone());
}
await output("src/registry/theme.css", tokens.toString());
await output(
  "src/care-ui.ts",
  [
    'import "./care-ui.css";',
    ...components.map((name) => `export * from "./registry/${name}";`),
  ].join("\n"),
);
await output(
  "care-ui.lock.json",
  JSON.stringify({
    repository: "https://github.com/ohcnetwork/careui",
    revision,
    theme_sha256: createHash("sha256").update(sheet).digest("hex"),
    registry_source_sha256: items,
  }),
);
