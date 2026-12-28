# SPDX-License-Identifier: Apache-2.0
"""Compare actual linked bytes, including the specialized application code."""
import hashlib
import subprocess


def code(path):
    image = path.read_bytes()
    table = subprocess.check_output(["objdump", "-h", path], text=True)
    section, = [line.split() for line in table.splitlines() if line.split()[1:2] == [".text"]]
    size, base, offset = (int(section[i], 16) for i in (2, 3, 5))
    text = image[offset:offset + size]
    names = subprocess.check_output(["nm", "-S", "--defined-only", path], text=True)
    symbol, = [line.split() for line in names.splitlines() if line.endswith(" T app::main")]
    start = int(symbol[0], 16) - base
    end = start + int(symbol[1], 16)
    if len(text) != size or not 0 <= start < end <= size:
        raise ValueError(f"invalid application symbol or .text section in {path}")
    return {"executable": image, ".text": text, "app::main": text[start:end]}


def compare(paths):
    parts = {label: code(path) for label, path in paths.items()}
    report = {
        label: {key: {"bytes": len(value), "sha256": hashlib.sha256(value).hexdigest()}
                for key, value in sections.items()}
        for label, sections in parts.items()
    }
    report["identical_bytes"] = {
        key: value == parts["explicit"][key] for key, value in parts["scoped"].items()
    }
    return report
