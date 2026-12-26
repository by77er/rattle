# Experimental request diagnostics

The requests binary reuses the compiler front end through Session.check. It reads ordinary Rattle and writes a projection of resolved MIR, before optimization. It does not change contracts, generated code or AnTT. The policy checker is a Python 3 script. Neither component has a correctness proof.

## Try the clock example

From rattle/ run the following commands with the development compiler already installed at build/effects as in tests/native_effects/README.md. The two Bazel builds use different compilers, so run them in this order.

```bash
bazel build //compiler/cli/requests
bazel build --//bazel:rattle=//:native_effects //tests/native_effects/adapters:adapters.dev
bash compiler/cli/requests/test.sh
```

The tool accepts the mir step's arguments. The output is a diagnostic file, unsuitable as input to the compiler's MIR consumer. Each rule selects an operation by the declaring trait's full path. The bound applies to one invocation of the named root. An optional via filter selects a parameter or simple field access. Rules live separately from the functions so a library needs no new annotations. Generated paths may change when code is reorganized.

## Interpretation

* The checker counts requests along each explored path. It takes the maximum across branches and adds sequential requests. It follows local free functions and inherent methods relevant to the selected request. Trait calls are observed at dispatch and form the edge of this analysis. The checker does not inspect the handler's own calls or analyze unavailable external bodies. This is a scoped check, never a whole-program exclusion.
* A requires entry asks for an earlier branch observation at every counted call. For example, a field tested as false has value 0. A function name followed by #1 identifies the first call result tested along that path. A switch records a numeric MIR variant index. Check the type before interpreting 0 or 1. An observed value is historical. It does not establish that a mutable field retained its value or an acquired resource is still live.
* Receiver names describe where an argument came from. They cannot prove that two references do not alias. This prototype follows simple operand copies, single field projections, parameter passing and some discriminant reads. It is not a borrow or alias analysis. Unknown origins with a receiver filter, missing roots, recursion, opaque control flow such as loops and analysis limits can produce INCOMPLETE. Unknown branch inputs can cause extra paths. A missing required branch fact raises a flag.
* A PASS reports a path bound in the extracted model. A FLAG identifies a path to review, which may be infeasible. INCOMPLETE means the tool could not answer. Exit codes are 0, 1 and 2 respectively. An at-most-one bound allows zero. It does not establish completion, consumption or pairing.
