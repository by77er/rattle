"""Collect matching development inputs for the standalone library probes."""

load("//bazel:proofs.bzl", "ProofInfo")
load("//bazel:rules.bzl", "CrateInfo")

def _inputs(ctx):
    files = []
    contracts = []
    for dep in ctx.attr.libraries:
        files.extend([dep[CrateInfo].interface, dep[CrateInfo].codegen_interface])
        contracts.append(dep[ProofInfo].all_contracts)
    return [DefaultInfo(files = depset(files, transitive = contracts))]

benchmark_inputs = rule(
    implementation = _inputs,
    attrs = {"libraries": attr.label_list(providers = [CrateInfo, ProofInfo])},
)
