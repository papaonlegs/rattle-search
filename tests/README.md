# Tests

```
bazel build //... && bazel-bin/tests/cases/cases
```

prints a line for each case and `PASS --- N cases` at the end, or exits with 1.
A score is checked against numbers from `expected.py` (exact fractions, run by
hand), against a slow model with its own arithmetic (exactly), and against the
textbook's formula in floats (to within what whole 65536ths allow).

- `cases --full` fills an index with the 16,777,216 documents that it takes.
  It takes about 700 MB and two seconds.
- `cases --bench [MEGABYTES]` times made-up notes, 8 MiB by default.
- `sh tests/plant.sh` plants bugs in `src/lib.rt` one at a time, and checks
  that each is noticed.

## Documents and queries from files

```
cases --docs FILE --queries FILE [--expect FILE] [--by-score]
```

**Documents**, one a line: the id, a tab, and `field:term` with spaces between.
A field is a number, from 0. A term is anything without white space. Lines that
start with `#` come first; without them there is one field, `1/1`.

```
# fields: 3/3 3/3 2/2 1/1
# ranking: 1200 750
7<TAB>0:lemon 3:a 3:lemon 3:tree
```

`fields` has the weight and the length of each field, and `ranking` has k1 and
b in thousandths.

**Queries**, one a line: how many hits, a tab, and the terms. A plain term is
required, and `?term` only helps.

```
10<TAB>lemon ?tree
```

**Expected**: line N has the ids for query N, best first, with spaces between.
An empty line expects no hits.

It prints a line for each query: its number, a tab, and `id=score` for each
hit, with `~` after it if a required term is missing. Scores are in 65536ths.
Documents with every required term come first, unless `--by-score` is given. It
exits with 1 if a result isn't as expected, and with 2 if a file is no good.
