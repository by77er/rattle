# SPDX-License-Identifier: Apache-2.0
"""Bind the documented v1 forms to the examples checked by the project suites."""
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
    callback, scoped, change, review = blocks
    # Apply the two replacements described in the invoice walkthrough.
    combined = "\n\n".join([
        scoped[:scoped.index("fn subtotal")], change,
        scoped[scoped.index("fn invoice"):scoped.index("fn post")], review,
    ])
    for name, program in [("callback", callback), ("scoped", scoped), ("review", combined)]:
        path = HERE / "readme" / f"{name}.rt"
        if code(program) != code(path.read_text()):
            raise ValueError(f"README differs from checked fixture {path}")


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
    check_readme((HERE.parents[2] / "README.md").read_text())
    check(GUIDE.read_text())
    print("PASS three README programs, ten guide examples and the Tap policy match the project fixtures")
