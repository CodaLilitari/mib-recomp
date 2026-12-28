"""Independently check the owner and return path of each selected secondary entry.

The published toolkit is used as installed. Only ephemeral, locally lifted input
can supply a wrapper or a containing function. No expected CPU result is used
to construct the lifted side of a comparison.
"""
import argparse
from pathlib import Path
import re
import sys
import tempfile

ALIAS = re.compile(r"^void sub_([0-9A-F]{8})\(void\) \{ g_alias_entry = 0x\1u; "
                   r"sub_([0-9A-F]{8})\(\); \}$", re.M)
RET = re.compile(r"/\* 0x[0-9A-F]{8}: ret\s*(0x[0-9a-fA-F]+|[0-9]+)?\s*\*/")


def entries(folder, wanted):
    found = {}
    for path in sorted(folder.glob("recomp_*.c")):
        for match in ALIAS.finditer(path.read_text(encoding="utf-8")):
            va, owner = (int(s, 16) for s in match.groups())
            if va in wanted:
                if va in found or va == owner:
                    raise ValueError("ambiguous generated entry")
                found[va] = (owner, match[0])
    return found


def unit(va, owner, wrapper, body):
    """Run the original alias and shared body in the single-function harness."""
    entry = ALIAS.fullmatch(wrapper)
    if (not body.startswith(f"void sub_{owner:08X}(void) ") or not entry or
            entry.groups() != (f"{va:08X}", f"{owner:08X}")):
        raise ValueError("missing or malformed alias owner")
    # A secondary entry can unwind an existing frame. The outer tester
    # assumes a fixed caller sentinel on every C return. Observe the actual
    # saved x86 return address on a verified single-cleanup return instead.
    returns = {int(n or "0", 0) for n in RET.findall(body)}
    if len(returns) != 1 or next(iter(returns)) > 0xffff:
        raise ValueError("alias needs a unique return cleanup")
    pop = next(iter(returns)) + 4
    target = f"sub_{owner:08X}"
    # PCRecomp stubs every sub_XXXXXXXX other than the tested function. Give
    # its owning definition and the call site one private, non-stubbed name.
    body = body.replace(target, "qa_shared_body")
    wrapper = wrapper.replace(target, "qa_shared_body").replace(f"sub_{va:08X}", "qa_alias")
    prelude = "void dt_stop(uint32_t);\n"
    reset = ""
    if "RECOMP_EH_FRAME(" in body:
        # Only one lifted function runs per vector. Preserve its local EH
        # bookkeeping instead of treating entry/leave as guest calls. An
        # external call ends the vector before any nested function can run.
        prelude += """
static recomp_ehframe_t *qa_frame;
void recomp_eh_push(recomp_ehframe_t *f) {
    if (qa_frame) abort();
    f->prev = NULL;
    qa_frame = f;
}
void recomp_eh_pop(recomp_ehframe_t *f) {
    if (f != qa_frame) abort();
    qa_frame = NULL;
}
"""
        reset = "qa_frame = NULL;"
    return (prelude + body + "\n" + wrapper + "\n" +
            f"void sub_{va:08X}(void) {{ {reset} qa_alias(); dt_stop(MEM32(g_esp - {pop}u)); }}\n")


def run(args):
    sys.path.insert(0, str(args.toolkit.resolve(strict=True)))
    from tools.lift import difftest as dt

    aliases = entries(args.gen, set(args.va))
    base, img = dt.pe_image(str(args.pe))
    bodies = dt.gen_bodies(str(args.gen))
    cases = dt.fn_cases(args.seed, args.cases)
    header = args.gen / "recomp_funcs.h"
    failed = 0
    for va in args.va:
        owner, wrapper = aliases[va]
        body = bodies[owner]
        instructions = dt.body_insns(body)
        if va in bodies or va not in instructions:
            raise ValueError("alias is not an entry in the owner")
        source = unit(va, owner, wrapper, body)
        real = [dt.uc_function(base, img, va, instructions, case) for case in cases]
        skips = [entry["stop"] in ("fault", "hang") for entry in real]
        if all(skips):
            raise ValueError(f"no completed CPU vectors at {va:08X}")
        with tempfile.TemporaryDirectory(prefix="mib-alias-") as work:
            exe = dt.build_harness(source, f"sub_{va:08X}", work, ["RECOMP_LOCAL_REGS"],
                                   str(header.resolve()) if header.exists() else None, base, len(img))
            got = dt.run_harness(exe, work, img, cases, skips)
        if set(got) != set(range(len(cases))) or any(
                (got[i]["stop"] == "skip") != skip for i, skip in enumerate(skips)):
            raise ValueError("incomplete alias vector results")
        bad = sum(bool(dt.fn_diff(got[i], ref)) for i, ref in enumerate(real))
        count = len(cases) - sum(skips)
        print(f"{'DIFF' if bad else 'ok'} sub_{va:08X} {count-bad}/{count} cases match "
              f"(owner {owner:08X}, {sum(skips)} CPU fault/hang skips)")
        failed |= int(bool(bad))
    return failed


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--pe", type=Path, required=True)
    cli.add_argument("--gen", type=Path, required=True)
    cli.add_argument("--toolkit", type=Path, required=True)
    cli.add_argument("--seed", type=int, required=True)
    cli.add_argument("--cases", type=int, required=True)
    cli.add_argument("va", type=lambda address: int(address, 16), nargs="+")
    raise SystemExit(run(cli.parse_args()))
