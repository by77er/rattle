# Cache forwarding at the source

Run `python3 -B source.py --mutations` here. The [native AnTT run](source-native.txt)
checks the two program texts, the results below and nine negative controls.

[SourceText](SourceText.antt) describes a closed fragment of
[forward.rt](../../../resumable/forward.rt). The three keys, cached key
and answer are literals from 1, 2 and 20. The helper calls, handler bodies
and tests in `main` have fixed syntax. The witness must reproduce the
entire original file and the code emitted by `LocalProgram`, including
the borrowed action at each call. In the inner adapter, `Err(None)`
stops at the cache. `Err(Some(e))` propagates an outer refusal.

[SourceExecution](SourceExecution.antt) evaluates that same syntax with
the [continuation semantics](../../../semantics/src/Continuations.antt).
The request key is the input and the state records hits and outer
calls. Both counters start at zero. The three byte replies fit in the
16-bit sum. Every event sequence holds for any ambient reply function.

| Stop | Miss | Result | Hits | Outer calls | Publications |
|---|---|---|---:|---:|---:|
| No | No | `Some(Some(42))` | 2 | 1 | 3 |
| Yes | Either | `Some(None)` | 1 | 0 | 2 |
| No | Yes | `None` | 1 | 1 | 2 |

The cache answers the first request. Passing the second request to
the outer handler adds a relay event without another publication.
An outer reply reinstates the cache for the third request. A refusal
at either layer skips that third request.

This check ties the source interpretation to the exact emitted text.
It covers this synchronous client. Establishing the corresponding
execution of the linked MIR requires a separate machine proof.
