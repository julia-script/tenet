// Inspect the pinned frontend's resolved law signatures when native elaboration
// defers. A carrier is a definition of Type with the signature as its body.
// No proof term is supplied for an open obligation.
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

async function main() {
  const [checker, entry] = process.argv.slice(2);
  const load = file => import(pathToFileURL(join(dirname(checker), file)).href);
  const Bend = await load("bend.ts"), Safe = await load("safe.ts");
  const book = Bend.book_nil();
  function diagnostic(error) {
    if (error?.$ !== "Err") return error;
    const hint = expr => typeof expr === "string" ? expr.slice(0, 400) : expr?.k ?? expr?.$;
    return Error([error.def, hint(error.exp), hint(error.obs), error.nte].filter(Boolean).join(" | "));
  }
  try { await Bend.book_load(book, resolve(entry), "", new Map()); }
  catch (error) { throw diagnostic(error); }

  const kernelName = key => key.replace(/_|[^A-Za-z0-9.]|^[.0-9]/gu, c =>
    c === "_" ? "__" : "_" + c.codePointAt(0).toString(16) + "_");
  const obligations = [];
  const authored = new Set();
  for (const [key, decl] of Object.entries(book.tlds)) {
    // Inspection checks the real body of a pure annotated helper. Foreign
    // promises retain their status and never obtain an implementation here.
    const namespace = key.includes(":") ? key.split(":", 1)[0] : "";
    const project = !decl.b && (namespace === "" || /^module[0-9]+$/.test(namespace));
    if (project) authored.add(kernelName(key));
    if (project && decl.$ === "Def" && decl.u && decl.v !== null && !decl.i) decl.u = false;
    if (decl.$ !== "Def" || decl.b || !decl.l) continue;
    // The staged project namespaces are moduleN. Library laws are part of
    // authenticated dependencies, never obligations authored by the project.
    if (!project) continue;
    const carrier = key + ".inspection";
    if (Object.hasOwn(book.tlds, carrier)) throw Error("conflicting inspection name " + carrier);
    if (decl.v === null) {
      // No reference to the missing proof may resolve to a type carrier.
      delete book.tlds[key];
      book.order = book.order.filter(name => name !== key);
    }
    book.order.push(carrier);
    book.tlds[carrier] = { $: "Def", m: decl.m, n: 0, x: 0, T: Bend.Typ(Bend.Qua(Bend.Lone())), v: decl.T };
    obligations.push([kernelName(key), kernelName(carrier)]);
  }
  try { Bend.book_valid(book); } catch (error) { throw diagnostic(error); }
  if (book.hols) throw Error("unresolved declaration in the statement dependencies");
  const excluded = Safe.safe_emit(book, "statements.bendtt");
  // The pinned exporter excludes every declaration transitively dependent on
  // an unsupported term. An unrelated foreign declaration may be out of scope.

  function blocks(path) {
    return new Map(readFileSync(path, "utf8").trim().split("\n\n").map(block =>
      [block.split(" : ", 1)[0].replace(/^opaque /, ""), block]));
  }
  const exported = blocks("statements.bendtt"), pinned = blocks("library.bendtt");
  for (const [_, carrier] of obligations)
    if (!exported.has(carrier)) throw Error("cannot export kernel statement " + carrier + "\n" + excluded.join(""));

  // A definition can be omitted only when its exact pinned type, body, opacity
  // and transitive dependencies are identical. Changed library specializations
  // still appear, including ones whose names resemble generated library names.
  function projectDefinition(k) {
    if (/^module[0-9]+_3a_/.test(k)) return true;
    // Generated eliminators and specialized roots inherit their source's namespace.
    let prefix = k;
    while (prefix) {
      if (authored.has(prefix)) return true;
      const end = prefix.lastIndexOf(".");
      if (end < 0) break;
      prefix = prefix.slice(0, end);
    }
    return false;
  }
  const same = new Set([...exported.keys()].filter(k => !projectDefinition(k) && exported.get(k) === pinned.get(k)));
  const references = new Map([...same].map(k => [k, new Set(
    exported.get(k).slice(exported.get(k).indexOf(" : ")+3).match(/[A-Za-z_][A-Za-z0-9_.]*/g) ?? [])]));
  let previous;
  do {
    previous = same.size;
    for (const k of same)
      for (const ref of references.get(k)) if (exported.has(ref) && !same.has(ref)) {same.delete(k); break;}
  } while (same.size !== previous);
  writeFileSync("statements.meta", [...obligations.map(([k,c]) => "law " + k + " " + c),
    ...[...same].map(k => "base " + k)].join("\n") + "\n");
}

main().catch(error => {
  console.error(error.message ?? String(error));
  process.exitCode = 1;
});
