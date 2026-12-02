// Embedded with its lock in the Tenet executable. Also usable by release CI.
import { createHash } from "node:crypto";
import { mkdir, mkdtemp, readFile, rename, rm, writeFile } from "node:fs/promises";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { spawnSync } from "node:child_process";

async function main() {
  const [book] = process.argv.slice(2);
  if (!book) throw new Error("expected a BendTT book or --install");

  const lock = JSON.parse(await readFile(new URL("./verifiers.json", import.meta.url), "utf8"));
  const arch = { arm64: "aarch64", x64: "x86_64" }[process.arch];
  const platform = `${arch}-${process.platform}`;
  const digest = lock.sha256[platform];
  if (!digest) throw new Error(`no pinned BendTT verifier for ${platform}`);

  const cache = join(process.env.XDG_CACHE_HOME || join(homedir(), ".cache"), "tenet", "verifiers", digest);
  const file = process.env.TENET_BENDTT || join(cache, "bendtt");
  const verified = bytes => {
    if (createHash("sha256").update(bytes).digest("hex") !== digest)
      throw new Error(`BendTT SHA-256 mismatch for ${platform}; expected ${digest}`);
    return bytes;
  };

  let bytes;
  try {
    bytes = verified(await readFile(file));
  } catch (error) {
    if (error.code !== "ENOENT" || process.env.TENET_BENDTT) throw error;
    const url = `https://github.com/julia-script/tenet/releases/download/${lock.release}/bendtt-${platform}`;
    const response = await fetch(url);
    if (!response.ok) throw new Error(`could not download ${url} (HTTP ${response.status})`);
    bytes = verified(Buffer.from(await response.arrayBuffer()));
    await mkdir(cache, { recursive: true, mode: 0o700 });
    const dir = await mkdtemp(join(cache, ".install-"));
    try {
      const temporary = join(dir, "bendtt");
      await writeFile(temporary, bytes, { mode: 0o700 });
      await rename(temporary, file);
    } finally {
      await rm(dir, { recursive: true, force: true });
    }
  }

  if (book === "--install") {
    console.log(file);
    return;
  }
  // Execute the exact bytes checked above inside the private proof directory.
  // This also allows an offline binary supplied without an executable mode.
  const dir = await mkdtemp(join(dirname(book), ".verifier-"));
  try {
    const executable = join(dir, "bendtt");
    await writeFile(executable, bytes, { mode: 0o700 });
    const run = spawnSync(executable, [book], {
      env: { ...process.env, LEAN_STACK_SIZE_KB: "4194304" }, stdio: "inherit",
    });
    if (run.error) throw run.error;
    process.exitCode = run.status ?? 1;
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

main().catch(error => { console.error(`BendTT verifier: ${error.message}`); process.exitCode = 1; });
