// The pinned front end resolves names, aliases, binders and proof fills before
// this pass. Foreign implementations are never loaded or executed.
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { basename, dirname, join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const [checker, entry, mode] = process.argv.slice(2);

function references(term, refs) {
  const pending = [term], seen = new Set();
  while (pending.length) {
    const node = pending.pop();
    if (!node || typeof node !== "object" || seen.has(node)) continue;
    seen.add(node);
    if ((node.$ === "Ref" || node.$ === "ADT") && typeof node.k === "string") refs.add(node.k);
    for (const [key, value] of Object.entries(node)) {
      if (key !== "s" && value && typeof value === "object") pending.push(value);
    }
  }
}

function closure(roots, edges) {
  const reached = new Set(roots);
  for (const key of reached) for (const next of edges.get(key) ?? []) reached.add(next);
  return reached;
}

async function check() {
  const resolvePinned = file => pathToFileURL(join(dirname(checker), file)).href;
  const B = await import(resolvePinned("bend.ts"));
  const Safe = await import(resolvePinned("safe.ts"));
  const book = B.book_nil(), seen = new Map();
  try {
    await B.book_load(book, resolve(entry), "", seen);
    B.book_valid(book);
  } catch (error) {
    throw error?.$ === "Err" ? Error(B.err_show(error)) : error;
  }
  if (book.hols) throw Error("unfilled proof in the source book");

  const edges = new Map(), users = new Map(), promises = new Map();
  for (const [key, decl] of Object.entries(book.tlds)) {
    const refs = new Set();
    for (const member of decl.$ === "ADT" ? [decl, ...decl.c] : [decl]) {
      references(B.term_lower(member.T), refs);
    }
    if (decl.$ === "Def") {
      references(decl.e, refs);
      if (decl.u) promises.set(key, "unsafe");
      else if (decl.i !== undefined) promises.set(key, "foreign");
      else if (decl.e === undefined && decl.v === null) promises.set(key, "axiom");
    }
    edges.set(key, refs);
    for (const ref of refs) {
      if (!users.has(ref)) users.set(ref, new Set());
      users.get(ref).add(key);
    }
  }

  // Snapshot ids match the manifest's sourceUris and per-law hashes.
  const spans = JSON.parse(readFileSync("trust-laws.json", "utf8"));
  const namespaces = new Map(), human = new Map(), roots = new Set();
  const owned = (ns, name) => ns ? ns + ":" + name : name;
  for (const [file, ns] of seen) {
    const match = /^module(\d+)\.bend$/.exec(basename(file));
    if (!match) continue;
    const module = Number(match[1]);
    namespaces.set(ns, module);
    const raw = readFileSync(file + ".source");
    for (const span of spans.filter(span => span.module === module)) {
      const text = raw.subarray(span.start, span.end).toString("utf8");
      const law = /^(?:law|invariant|transition)\s+([\w.]+)\s*:/.exec(text);
      if (!law) throw Error("invalid hashed law at source module " + module + " byte " + span.start);
      const key = owned(ns, law[1]);
      if (!Object.hasOwn(book.tlds, key)) throw Error("unresolved human law " + key);
      human.set(key, {module, name: law[1]});
      roots.add(key);
    }
    if (existsSync(file + ".roots")) {
      for (const name of readFileSync(file + ".roots", "utf8").trimEnd().split("\n")) {
        const key = owned(ns, name);
        if (!Object.hasOwn(book.tlds, key)) throw Error("unresolved contract root " + key);
        roots.add(key);
      }
    }
  }
  for (const [key, decl] of Object.entries(book.tlds)) {
    if (decl.l && !decl.b) roots.add(key);
    if (entry === "./comparison.bend" && !key.includes(":") && !decl.b) roots.add(key);
  }

  const reached = closure(roots, edges), affected = closure(promises.keys(), users);
  const report = [];
  for (const [key, kind] of [...promises].sort(([a],[b]) => a < b ? -1 : a > b ? 1 : 0)) {
    if (!reached.has(key)) continue;
    const sep = key.indexOf(":");
    const ns = sep < 0 ? "" : key.slice(0, sep);
    const name = sep < 0 ? key : key.slice(sep+1);
    const module = book.tlds[key].b ? "Base" : (namespaces.get(ns) ?? ns);
    const dependents = closure([key], users);
    const laws = [...human].filter(([law]) => dependents.has(law)).map(([,id]) => id);
    laws.sort((a,b) => a.module - b.module || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
    report.push({kind, module, name, laws});
  }
  if (report.length && mode !== "allow") {
    throw Error("build reaches declarations requiring --allow-unsafe: " + JSON.stringify(report));
  }
  // Prune only unreferenced trust-dependent declarations. Everything retained
  // for export has its original type, body, opacity and termination checks.
  for (const key of affected) if (!reached.has(key) && !book.tlds[key]?.b) delete book.tlds[key];
  book.order = book.order.filter(key => Object.hasOwn(book.tlds, key));
  const excluded = Safe.safe_emit(book, "checked.bendtt");
  if (excluded.length) throw Error("pinned exporter cannot verify the selected book:\n" + excluded.join(""));
  if (entry === "./module0.bend") writeFileSync("trust-report.json", JSON.stringify(report));
  else {
    const first = JSON.parse(readFileSync("trust-report.json", "utf8"));
    for (const dep of report) if (!first.some(x => x.module === dep.module && x.name === dep.name && x.kind === dep.kind)) {
      throw Error("comparison book introduced an unrecorded trust dependency: " + dep.name);
    }
  }
}

try { await check(); }
catch (error) { console.error(String(error)); process.exitCode = 1; }
