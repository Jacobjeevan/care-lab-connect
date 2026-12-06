// Reproduce third-party notices from the installed, lockfile-pinned distribution.
import { readFile, readdir, writeFile } from "node:fs/promises";

const root = new URL("../", import.meta.url);
const read = (path) => readFile(new URL(path, root), "utf8");
const upstream = JSON.parse(await read("care-ui.lock.json"));
const upstreamRef = upstream.repository + "/blob/" + upstream.revision;
const mit = await read("../LICENSE");
const sections = [
  [
    "CARE Lab Connect frontend distribution",
    "These notices cover the component source, CSS, JavaScript and runtime helpers shipped in the standalone and federated frontend assets.",
  ].join("\n\n"),
  [
    "Care UI — Open Healthcare Network contributors",
    upstream.repository + "/tree/" + upstream.revision,
    "Upstream license declarations:",
    upstreamRef + "/README.md#-license",
    upstreamRef + "/REGISTRY.md#license",
    "",
    "MIT License",
    "",
    mit.slice(mit.indexOf("Permission is hereby granted")).trimEnd(),
  ].join("\n"),
];
const packages = [
  "@base-ui/react",
  "@base-ui/utils",
  "@floating-ui/utils",
  "class-variance-authority",
  "clsx",
  "cn",
  "lucide-react",
  "react",
  "react-dom",
  "scheduler",
  "use-sync-external-store",
  "shadcn",
  "tailwindcss",
  "tw-animate-css",
  "@originjs/vite-plugin-federation",
  "vite",
  "rollup",
];
for (const name of packages) {
  const dir = "node_modules/" + name + "/";
  const pkg = JSON.parse(await read(dir + "package.json"));
  const files = await readdir(new URL(dir, root));
  const filename = files.find((file) => /^license(\.md)?$/i.test(file));
  if (!filename) throw new Error("Missing license for " + name);
  const full = await read(dir + filename);
  let license = full;
  if (name === "vite" || name === "rollup") {
    license = full.split("# Licenses of bundled dependencies")[0];
  }
  if (name === "@originjs/vite-plugin-federation") {
    license = "Copyright (C) 2022 Origin.js and others.\n\n" + license;
  }
  let repo = pkg.repository.url ?? pkg.repository;
  repo = repo.replace(/^git\+/, "");
  if (!repo.includes("://")) repo = "https://github.com/" + repo;
  sections.push(
    name + " " + pkg.version + "\n" + repo + "\n\n" + license.trimEnd(),
  );
  if (name === "vite") {
    const commonJs = full
      .split("---------------------------------------")
      .find((section) => section.includes("@rollup/plugin-commonjs,"));
    if (!commonJs) throw new Error("Vite's commonjs helper notice changed.");
    sections.push(commonJs.trim());
  }
}
const notices =
  sections.join(
    "\n\n============================================================\n\n",
  ) + "\n";
const path = "public/THIRD_PARTY_NOTICES.txt";
if (process.argv.includes("--check")) {
  if ((await read(path)) !== notices)
    throw new Error(
      "Refresh the frontend third-party notices with npm run notices.",
    );
} else {
  await writeFile(new URL(path, root), notices);
}
