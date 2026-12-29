# SPDX-License-Identifier: Apache-2.0
"""Bind the documented v1 forms to the examples checked by the project suites."""
import argparse
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
GUIDE = HERE.parents[2] / "docs/effect-design/COMPOSABLE-GUIDE.md"
# A complete program must match the whole fixture. Three excerpts depend on
# their surroundings, so compare them with a contiguous part of the fixture.
EXAMPLES = (
    ("scoped/clock.rt", True),
    ("scoped/instances.rt", True),
    ("scoped/higher.rt", True),
    ("scoped/provider.rt", True),
    ("scoped/client.rt", True),
    ("scoped/mixed.rt", True),
    ("refinement/main.rt", False),
    ("resumable/generator.rt", True),
    ("resumable/forward.rt", False),
    ("resumable/capture.rt", False),
)


def code(text):
    # These examples use line comments and contain no string literals.
    if '"' in text or '/*' in text:
        raise ValueError("review guide comparison before adding strings or block comments")
    return ' ' + ' '.join(re.sub('//.*', '', text).split()) + ' '


def check_readme(text):
    blocks = re.findall(r'^```rattle\n(.*?)\n```$', text, re.M | re.S)
    clock, read, main, counter, provider, client, combine, test, exits, reply, reserve = blocks
    for path, snippet, whole in [
        ("scoped/clock.rt", "\n".join([clock, read, main]), True),
        ("scoped/forward.rt", counter, False),
        ("scoped/provider.rt", provider, True),
        ("scoped/client.rt", client, True),
        ("resumable/nested.rt", combine + "\n" + test, False),
        ("refinement/main.rt", reserve, False),
    ]:
        original, sample = code((HERE / path).read_text()), code(snippet)
        if not sample.strip() or (sample != original if whole else sample not in original):
            raise ValueError(f"README differs from checked fixture {path}")
    check_policy(text)

    # Compile the alternate gate clauses in the same context as the
    # original. Include a negative reply to distinguish it from refusal.
    gate = "Gate.enter(n) => if stop { None } else { Some(n != 0) },"
    if test.count(gate) != 1:
        raise ValueError("expected one gate in the README example")
    flat = test.replace("fn test(", "fn flatten(").replace("Option<Option<u16>>", "Option<u16>")
    flat = flat.replace(gate, gate + "\n" + exits)
    mandatory = test.replace("fn test(stop: bool)", "fn answer()").replace(gate, reply)
    deny = test.replace("fn test(", "fn deny(").replace("Gate.enter(n)", "Gate.enter(_n)")
    deny = deny.replace("Some(n != 0)", "Some(false)")
    main = """
fn main() -> u8 {
    match deny(false) { (Some(Some(0)), 2, 2) => (), _ => return 1, }
    match flatten(true) { (Some(0), 7, 1) => (), _ => return 2, }
    match answer() { (Some(Some(42)), 2, 2) => 0, _ => 3, }
}
"""
    return "\n".join((combine, flat, mandatory, deny, main))


def check(guide):
    blocks = re.findall(r'^```rattle\n(.*?)\n```$', guide, re.M | re.S)
    for (path, whole), block in zip(EXAMPLES, blocks, strict=True):
        original = code((HERE / path).read_text())
        sample = code(block)
        if not sample.strip() or (sample != original if whole else sample not in original):
            raise ValueError(f"guide differs from checked fixture {path}")
    check_policy(guide)


def check_policy(guide):
    [policy] = re.findall(r'^```json\n(.*?)\n```$', guide, re.M | re.S)
    if json.loads(policy) != json.loads((HERE / 'scoped/observe.json').read_text()):
        raise ValueError("guide differs from the checked Tap policy")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gates", type=Path, help="write the runnable README gate variants")
    args = parser.parse_args()
    gates = check_readme((HERE.parents[2] / "README.md").read_text())
    if args.gates:
        with args.gates.open("x") as output:
            output.write(gates)
    check(GUIDE.read_text())
    print("PASS README excerpts, ten guide examples and the Tap policy match the project fixtures")
