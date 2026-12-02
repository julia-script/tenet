// Export fixed-arity pattern metadata from the same Bend declarations as the
// checked library. The kernel checks the generated projections at each use.
import {resolve} from "node:path";
import {writeFileSync} from "node:fs";
const [frontend, root, namesFile] = process.argv.slice(2);
const B = await import(resolve(frontend, "bend.ts"));
const book = B.book_nil();
await B.book_load(book, resolve(root), "", new Map());
const encode = name => name.replace(/_|[^A-Za-z0-9.]|^[.0-9]/gu,
  c => c === "_" ? "__" : "_" + c.codePointAt(0).toString(16) + "_");
// book_load resolves declarations and imports before generated kernel
// specialization names and datatype eliminators are added by the exporter.
const names = Object.keys(book.tlds).filter(k => /^[A-Za-z_][A-Za-z0-9_]*:[A-Za-z_][A-Za-z0-9_.]*$/.test(k));
writeFileSync(namesFile, names.map(encode).sort().join("\n") + "\n");
for (const [key, ctor] of Object.entries(book.ctrs).sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0)) {
  if (!key.includes(":")) continue;
  const arity = book.tlds[ctor.f].n;
  const quantities = [];
  let type = ctor.T;
  for (let i = 0; type.$ === "All"; i++) {
    quantities.push({None: "0", Lone: "1", Many: "2"}[type.q.$]);
    type = type.B(B.Var("x", i));
  }
  if (quantities.length !== arity + ctor.n || arity > 9 ||
      quantities.some(q => q === undefined) || quantities.slice(0, arity).some(q => q !== "0")) {
    throw Error("unsupported constructor signature " + key);
  }
  console.log(encode(ctor.f), arity, encode(key), quantities.slice(arity).join("") || "-");
}
