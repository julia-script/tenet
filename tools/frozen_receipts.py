"""Check exact generated receipt propositions against source proofs and their mutations."""
from pathlib import Path
import shutil
import subprocess
import tempfile


def check(tool, contract_file, original, methods, mutations, modules=(), additional_claims=()):
    independent = subprocess.check_output([tool, "verifier", "--install"], text=True).strip()
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp)
        env = dict(PATH="/nonexistent", HOME=tmp, TENET_BENDTT=independent)
        contract = project / contract_file.name
        laws = project / "LAWS.tenet"
        shutil.copy(contract_file, contract)
        for module in modules:
            shutil.copyfile(module, project / module.name)
        laws.write_text(original)
        book = project / "open.bendtt"
        command = [tool, "laws", "--core", contract, "-o", book]
        subprocess.run(command, cwd=project, env=env, stdout=subprocess.DEVNULL, check=True, timeout=240)
        # Bind every author's proof to both exact statement aliases emitted by
        # the compiler, including the universal raw input and selection premise.
        checked = book.read_text()
        claims = [(f"{goal}.{name}", f"{proof}__{name}")
                  for name in methods for goal, proof in (("row", "row"), ("ensures", "raw"))]
        for claim, proof in [*claims, *additional_claims]:
            statement = f"{claim}_7e_statement"
            if statement + " :" not in checked:
                raise ValueError(f"missing frozen receipt claim {statement}")
            checked += f"\nverified__{claim} : {statement} =\n  {proof}\n"
        book.write_text(checked)
        for verifier in ([tool, "kernel", "--native", book], [independent, book]):
            subprocess.run(verifier, cwd=project, env=env, check=True, timeout=900)
        for old, new, method in mutations:
            assert original.count(old) == 1
            laws.write_text(original.replace(old, new))
            failure = subprocess.run(command, cwd=project, env=env, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.PIPE, timeout=240)
            assert failure.returncode and method.encode() in failure.stderr, (method, failure.stderr)
            assert book.read_text() == checked
