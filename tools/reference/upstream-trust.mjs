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

function clipped(text, limit) {
  return text.length <= limit ? text : text.slice(0, limit - 1) + "…";
}

// The checker has already established that the terms differ. Normalizing
// either side again for display can expand a symbolic ABI result by gigabytes.
// Describe the source terms with a finite node budget, without forcing binders.
function diagnostic(B, err, seen) {
  if (err?.$ !== "Err") return err;
  const file = err.spn?.file;
  const name = k => clipped(B.name_show(file, k), 120);
  const bindings = new Map();
  function expression(root, collect = true) {
    let remaining = 64;
    function show(t, depth = 0) {
      if (typeof t === "string") return clipped(t, 1000);
      if (remaining-- <= 0 || depth > 10 || !t) return "…";
      const child = v => show(v, depth + 1);
      switch (t.$) {
        case "Var": {
          if (collect && bindings.size < 6 && !bindings.has(t.i)) {
            const binding = B.pmap_get(err.ctx, t.i);
            if (binding) bindings.set(t.i, binding);
          }
          return name(t.k);
        }
        case "Ref": return name(t.k);
        case "Hol": return "?" + name(t.k);
        case "Ctr": case "ADT": {
          const args = t.x.slice(0, 8).map(child);
          if (args.length < t.x.length) args.push("…");
          if (t.$ === "Ctr") return name(t.k) + "{" + args.join(", ") + "}";
          return name(t.k) + (args.length ? "<" + args.join(", ") + ">" : "");
        }
        case "App": {
          const args = [];
          let f = t;
          while (f.$ === "App" && args.length < 8) { args.push(f.x); f = f.f; }
          const head = f.$ === "App" ? "…" : child(f);
          return head + "(" + args.reverse().map(child).join(", ") + ")";
        }
        case "Eql": return "{" + child(t.a) + " == " + child(t.b) + " : " + child(t.T) + "}";
        case "Rfl": return "{==}";
        case "Lit":
          return t.k === "String" ? JSON.stringify(clipped(t.v, 96)) : String(t.v) + (t.k === "Nat" ? "n" : "");
        case "Ann": return "{" + child(t.x) + " : " + child(t.T) + "}";
        case "All": return "(" + name(t.k) + ": " + child(t.A) + ") -> …";
        case "Lam": return name(t.k) + " => …";
        case "Typ": return "Kind(" + child(t.g) + ")";
        case "Qnt": return "Quant";
        case "Qua": return {None: "&0", Lone: "&1", Many: "&2"}[t.q.$];
        default: return t.$ + "(…)";
      }
    }
    return clipped(show(root), 1000);
  }
  const lines = err.obs === undefined ? [expression(err.exp)] :
    ["expected " + expression(err.exp), "observed " + expression(err.obs)];
  for (const binding of bindings.values()) lines.push(name(binding.k) + " : " + expression(binding.T, false));
  if (err.def !== undefined) lines.push("Location: " + name(err.def));
  if (err.spn) {
    const {beg, end} = err.spn;
    const src = file.str;
    let line = 1, start = 0;
    for (let i = 0; i < beg; i++) if (src.charCodeAt(i) === 10) { line++; start = i + 1; }
    let path;
    for (const [source, ns] of seen) if (ns === file.ns) { path = source; break; }
    const left = Math.max(start, beg - 80);
    const excerpt = src.slice(left, beg + 100).split("\n", 1)[0];
    lines.push((path ? clipped(basename(path), 120) + ":" : "") + line + ":" + (beg - start + 1),
      excerpt, " ".repeat(beg - left) + "^".repeat(Math.max(1, Math.min(16, end - beg))));
    if (end - beg < 120 && beg - start < 160) {
      const hint = B.err_lost_type(err);
      if (hint) lines.push(clipped(hint, 500));
    }
  }
  if (err.nte) lines.push(clipped(err.nte, 500));
  return Error(lines.join("\n"));
}

function checked(B, book, seen, inspectMissing = false) {
  try { B.book_valid(book); }
  catch (error) { throw diagnostic(B, error, seen); }
  if (book.hols && !inspectMissing) throw Error("unfilled proof in the source book");
}

function exportComplete(Safe, book) {
  const excluded = Safe.safe_emit(book, "checked.bendtt");
  if (excluded.length) throw Error("pinned exporter cannot verify the selected book:\n" + excluded.join(""));
}

// Validation adds checked bodies and specialized template instances to the book.
// Always start from the same parsed source terms, with fresh validation state.
function validate(B, parsed, seen, ordinary = new Set(), inspectMissing = false) {
  const book = B.book_nil();
  book.order = [...parsed.order];
  book.ctrs = parsed.ctrs;
  for (const [key, decl] of Object.entries(parsed.tlds)) {
    book.tlds[key] = decl.$ === "Def" ? {...decl, u: ordinary.has(key) ? false : decl.u} : decl;
  }
  checked(B, book, seen, inspectMissing);
  return book;
}

async function check() {
  const resolvePinned = file => pathToFileURL(join(dirname(checker), file)).href;
  const B = await import(resolvePinned("bend.ts"));
  const Safe = await import(resolvePinned("safe.ts"));
  const parsed = B.book_nil(), seen = new Map();
  try {
    await B.book_load(parsed, resolve(entry), "", seen);
  } catch (error) {
    throw diagnostic(B, error, seen);
  }
  if (mode === "proof") {
    checked(B, parsed, seen);
    exportComplete(Safe, parsed);
    return;
  }
  let book = validate(B, parsed, seen, new Set(), mode === "facts");
  // The bootstrap frontend still supplies the resolved book on syntax the
  // native frontend cannot read. Silk makes the policy and export decisions.
  if (mode === "materialize") {
    const {ordinary, prune} = JSON.parse(readFileSync("trust-actions.json", "utf8"));
    if (ordinary.length) {
      try { book = validate(B, parsed, seen, new Set(ordinary)); }
      catch (error) { throw Error("ordinary validation of @unsafe bodies failed: " + error.message); }
    }
    for (const key of prune) delete book.tlds[key];
    book.order = book.order.filter(key => Object.hasOwn(book.tlds, key));
    exportComplete(Safe, book);
    return;
  }
  const origins = new Map();
  for (const [template, instances] of Object.entries(book.tmps)) {
    for (const key of instances.values()) origins.set(key, template);
  }

  const edges = new Map(), users = new Map(), promises = new Map();
  for (const [key, decl] of Object.entries(book.tlds)) {
    const refs = new Set();
    for (const member of decl.$ === "ADT" ? [decl, ...decl.c] : [decl]) {
      references(B.term_lower(member.T), refs);
    }
    if (decl.$ === "Def") {
      references(decl.e, refs);
      if (origins.has(key)) refs.add(origins.get(key));
      else if (decl.u) promises.set(key, "unsafe");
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
  const deployed = new Set(), specOnly = new Set();
  // These are the recursive folds underlying Map.sum in Tenet's staged
  // storage library. Ordinary imported wrappers inherit their restriction.
  const folds = new Map([
    [resolve("storage.bend"), ["Trie.node_sum", "Trie.sum"]],
    [resolve("surface.bend"), ["subtotal", "total", "sum"]],
  ]);
  const owned = (ns, name) => ns ? ns + ":" + name : name;
  for (const [file, ns] of seen) {
    for (const name of folds.get(file) ?? []) specOnly.add(owned(ns, name));
    const match = /^module(\d+)\.bend$/.exec(basename(file));
    if (!match) continue;
    const module = Number(match[1]);
    namespaces.set(ns, module);
    if (existsSync(file + ".spec")) {
      for (const name of readFileSync(file + ".spec", "utf8").trimEnd().split("\n")) {
        const key = owned(ns, name), decl = parsed.tlds[key];
        if (decl?.$ !== "Def" || decl.v === null || decl.i !== undefined || decl.u || decl.l) {
          throw Error("@spec requires a checked definition in " + basename(file) + ": " + name);
        }
        specOnly.add(key);
      }
    }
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
        deployed.add(key);
      }
    }
  }
  for (const [key, decl] of Object.entries(book.tlds)) {
    if (decl.l && !decl.b) roots.add(key);
    if (entry === "./comparison.bend" && !key.includes(":") && !decl.b) roots.add(key);
  }

  if (mode === "facts") {
    const keys = Object.keys(book.tlds).sort();
    const ids = new Map(keys.map((key,i) => [key,i]));
    const rows = keys.map(key => {
      const decl = book.tlds[key], sep = key.indexOf(":");
      const ns = sep < 0 ? "" : key.slice(0, sep);
      const kind = decl.l && !decl.b && !decl.i && parsed.tlds[key]?.v === null
        ? "unfilled law" : (promises.get(key) ?? "");
      return {
        key, name: key.slice(sep + 1), module: decl.b ? "Base" : (namespaces.get(ns) ?? ns),
        kind, root: roots.has(key), deployed: deployed.has(key), law: human.has(key),
        spec: specOnly.has(key), base: !!decl.b, impure: !!kind && (kind !== "unsafe" || decl.i !== undefined),
        concrete: kind === "unsafe" && namespaces.has(ns) && !decl.b && parsed.tlds[key]?.v != null,
        refs: [...edges.get(key)].filter(ref => ids.has(ref)).map(ref => ids.get(ref))
      };
    });
    writeFileSync("trust-graph.json", JSON.stringify(rows));
    return;
  }
  const live = closure(deployed, edges);
  for (const name of specOnly) {
    if (!live.has(name)) continue;
    const callers = closure([name], users);
    const methods = [...deployed].filter(key => callers.has(key));
    throw Error("deployed definition " + methods.join(", ") + " reaches @spec " + name);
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
  if (mode === "allow") {
    // A project annotation may opt out of Bend's decrease and quantity checks.
    // Remove just that permission from reached, concrete, pure declarations.
    // Re-elaborate before export so no relaxed body or instance is reused.
    const ordinary = new Set();
    const impure = closure([...promises].filter(([key, kind]) =>
      kind !== "unsafe" || parsed.tlds[key]?.i !== undefined).map(([key]) => key), users);
    for (const [key, kind] of promises) {
      if (kind !== "unsafe" || !reached.has(key)) continue;
      const decl = parsed.tlds[key];
      const ns = key.includes(":") ? key.slice(0, key.indexOf(":")) : "";
      if (namespaces.has(ns) && decl?.$ === "Def" && !decl.b && decl.v !== null && !impure.has(key)) {
        ordinary.add(key);
      }
    }
    if (ordinary.size) {
      try { book = validate(B, parsed, seen, ordinary); }
      catch (error) { throw Error("ordinary validation of @unsafe bodies failed: " + error.message); }
    }
  }
  // Only unreferenced declarations that depend on trust may be pruned.
  for (const key of affected) if (!reached.has(key) && !book.tlds[key]?.b) delete book.tlds[key];
  book.order = book.order.filter(key => Object.hasOwn(book.tlds, key));
  exportComplete(Safe, book);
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
