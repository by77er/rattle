# Preview a warehouse delivery

A supplier still uses old product numbers. A receiving clerk needs an
estimate of the delivery's value and a list of codes to correct. The
warehouse will accept a final total only when every code is current.

The catalog lists bolts under code 10 at 25¢ each and nuts under code 20
at 10¢ each. Preview recognizes two old codes, 91 for bolts and 92 for
nuts. Strict mode refuses any code outside the catalog.

| Delivery row | Units | Supplier code | Preview value |
|---|---:|---:|---:|
| Bolts | 4 | 91 | 100¢ |
| Nuts | 5 | 20 | 50¢ |
| Nuts | 8 | 92 | 80¢ |

## Try the same delivery twice

Use the development compiler and libraries built by the root README's
setup commands. From `rattle/`, build both native programs and try
[demo.csv](demo.csv) under each policy.

```sh
bash tests/native_effects/importer/check.sh
cd tests/native_effects/importer
python3 import.py preview demo.csv
python3 import.py preview demo.csv --explicit
python3 import.py strict demo.csv
```

The first two commands after `cd` run the same delivery through both
implementations. Each should print $2.30 and substitutions 91, 92.
[Compare their code and executable sizes](COMPARISON.md).

The strict run should refuse the batch. Exit status 0 means a total was
computed, 1 means the policy refused the batch and 2 means invalid input.

To try your own file, use the header `code,units` followed by exactly
three rows. Each field is a decimal integer from 0 through 255. Keep
the quantities fixed and change just the codes to reproduce these cases.

| Mode | Codes in order | Total | Codes replaced, in order |
|---|---|---:|---|
| Preview | 91, 20, 92 | 230¢ | 91, 92 |
| Strict | 91, 20, 92 | No total | None |
| Preview | 91, 20, 99 | No total | 91 |
| Strict | 10, 20, 20 | 230¢ | None |

In the third run, preview has already accepted 91 and valued the first
two rows at 150¢ when it encounters 99. The clerk gets no partial total.
The report keeps 91 because cancellation doesn't undo earlier writes.
It omits 99 because the audit records only successful substitutions.

## Where the policy lives

In [ordinary Rattle](explicit.rt), an `Import` holds both the policy and
the report. A row can fail, so `value` and `batch` propagate `None` with
`?`. Both methods need mutable access to the importer so that a product
lookup can update the report.

In [the effects version](effects.rt), follow the first row from
`batch` through `value` to `normalize`. Code 91 triggers
`perform UnknownProduct.resolve(code)`. The handler in `preview` supplies
a bolt, so execution continues on the next line. There,
`perform Audit.substituted(code)` reaches the outer handler in `run`,
which records 91. Under `strict`, the first handler declines to resume,
so the audit line never runs.

Compare `self.value(a)?` with `value(a)`. In the effects version,
`batch` adds three numbers. The possibility of getting no total first
appears in the return types of `preview` and `strict`.

## Adding a supplier

Suppose a second supplier also uses 91, but for nuts. Changing the shared
lookup would silently misprice the first supplier's deliveries. The
explicit version can add a case to `Policy::substitute`. The effects
version can install a different `UnknownProduct` handler around the
same `batch` call. Both need a way to select the new policy.

If that's the only variation, the explicit version keeps failure visible
at each call. Effects help when reporting changes independently. A caller
could install a counter in place of `Report` and reuse both pricing policies
unchanged. The existing `Import` would need to generalize its report field
or collect all the codes just to count them.
