# rattle-search

A small full-text index for [Rattle](https://github.com/anthropics/rattle), held
in memory: documents under a `u64` id, a few weighted fields, BM25 ranking in
whole numbers, `add`, `remove`, `replace`, `search` with a filter, and `explain`.

It does not split text. You give it terms, as strings, and it never looks
inside one. It has no dependency but Rattle's `std`, and it does no IO.

> **Status: experimental.** The library is proved total, and `search` carries
> five proved statements about its result, one of them that nothing is missed. That the scores are BM25 is tested,
> not proved. Nobody outside has reviewed it.

## Use

```starlark
bazel_dep(name = "rattle_search", version = "0.1.0")
```

```rattle
use rattle_search::{Everything, Field, Index, Term, Want};

// Two fields: a title that counts three times, and the text.
let mut index = Index::new(vec![
    Field { weight: 3, length: 3 },
    Field { weight: 1, length: 1 },
]);

index.add(7, vec![
    Term { text: String::from("lemon"), field: 0 },
    Term { text: String::from("a"), field: 1 },
    Term { text: String::from("lemon"), field: 1 },
    Term { text: String::from("tree"), field: 1 },
])?;                                  // Err(Refused::Present | NoField | Full)

let query = vec![
    Want { text: String::from("lemon"), required: true },
    Want { text: String::from("lemon-tree"), required: false },   // helps the score
];
let hits = index.search(query.as_slice(), 10, &Everything, true);
// Vec<Hit>: id, score in 65536ths, and `all`: it has every required term.

let why = index.explain(query.as_slice(), 7);   // per term: count, rarity, score
index.remove(7);                                // true if it was there
index.replace(7, vec![]);                       // remove, then add
```

The last argument of `search` puts the documents that have every required term
before the rest. With `false` only the score and the id decide, and `Hit::all`
still says which is which.

A filter is a type of yours with a `keep(&self, id) -> bool`, and beside it the
same test as a function for the contracts:

```rattle
struct Below { limit: u64 }

impl Filter for Below {
    ghost keeps = { λ self id. ltb id self.limit };
    fn keep(&self, id: u64) -> bool { id < self.limit }
}
```

`Everything` lets every document through.

## Ranking

**Fields are weighted the BM25F way.** When a document is added, each use of a
term counts as the weight of its field, and the document's length grows by the
`length` of that field. A term then has one weighted count per document, and one
saturation is applied to it. The other way, a BM25 score per field and a
weighted sum, lets a term that is in the title and in the text saturate twice,
so a document can outrank another by repeating one word across fields. The
weighted counts also cost nothing in the index: a posting is the same four bytes
however many fields there are. The price is that the weights are fixed when a
document is added.

The score of a term in a document, in 65536ths, rounded down:

    idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / avgdl))

- `tf` is the weighted count, at most 255. `dl` is the weighted length, `avgdl`
  the mean of the live documents.
- `idf = log2(2N + 2) - log2(2n + 1)`, with `N` live documents of which `n` have
  the term: the logarithm of `(N + 1) / (n + 0.5)`, which is never negative.
  `log2` is worked by repeated squaring in 16 fractional bits, and can come out
  one or two 65536ths below the true value.
- `k1` is 1.2 and `b` is 0.75. `set_ranking(k1, b)` takes them in thousandths;
  a `b` above 1000 is taken as 1000.
- A document's score is the sum over the different terms of the query. A term
  that is in the query twice counts once.

**The order of a result:** with `all_first`, documents with every required term
first; then the higher score; then the lower id. No two results tie.

**Whole numbers only.** There is no float in the library, so the order is the
same on every machine. The division is done once, in `u128`:

    floor(idf * tf * (k1 + 1000) * 1000 * L
          / (tf * 10^6 * L + k1 * ((1000 - b) * L + b * dl * N)))

with `L` the lengths of the live documents together (1 if that is 0).

## Limits, and what happens past them

| | limit | past it |
|---|---|---|
| documents | 16,777,216 slots | `add` gives `Refused::Full`; a removed document's slot is free again after the next `sweep` |
| weighted count of a term in a document | 255 | it stays at 255 |
| weighted length of a document | 4,294,967,295 | it stays there |
| the formula | exact while `(k1 + 1000) * L < 2^88`, so for every index with `k1` up to 16,000,000 thousandths | the numerator stays at `u128::MAX`, and the score is too low |
| sum of a document's scores | `u64::MAX` | it stays there |
| `log2` | arguments up to `2^32 - 1` | larger ones count as that; an index within its limits never asks |

Each of these is a saturating operation or a test in the code, not an
assumption: nothing overflows and nothing panics on any input.

A few tests in the code are never true, and are there so that no proof has to
rule them out: a posting whose slot is past the table of documents scores 0 and
marks nothing, an entry of the table whose slot is past the tally gives no hit
(the invariant below rules this one out), `remove` of a document whose slot has
no entry changes no length, and `add` whose new slot has no entry gives
`Refused::Full` after its postings went in.

`search` keeps its best `k` in a sorted list, so it costs the matching
documents times `k` at worst. That is meant for a `k` in the tens.

## Removing

`remove` takes the id out of the table of documents, lowers the count and the
total length, and marks the slot dead. How many documents hold a term is counted
from the live ones at each search, so counts, lengths and rarity are right at
once. The dead postings are swept out in one pass over the index when a quarter
of the slots are dead, or when you call `sweep`.

## What is proved

`bazel build //...` checks all of it. There is no axiom, no `proved = False`, no
`dialect(Rust)` and no FFI.

**Totality.** The whole library is `#![total]`: on every input each function
returns, without a panic, an overflow or an index out of range. Running out of
memory is outside that.

**Five statements about `search`**, as `ensures` clauses on the public function
in `src/lib.rt`. What they speak of is defined in `specs/Lib.antt`, which is
200 lines and is the thing to read.

| clause | in one sentence | what it does not say |
|---|---|---|
| `at_most` | The result has at most `k` hits. | |
| `sorted` | No hit is better than one before it, by the order above. | That a score is BM25: the order is by whatever score the hit carries. |
| `distinct` | No two hits have one id. | |
| `found` | Every hit's id is indexed (`contains` would say so), the filter keeps it, and a term of the query has a posting for its document. | That the posting was put there by `add` for that document: no invariant ties the posting lists to the calls that built them. A helping term counts as a term of the query. |
| `none_missed` | For every indexed id that the filter keeps and for whose document a term of the query has a posting, a hit with that id is in the result, or the result has `k` hits and that hit is better than none of them. | Which score the hit has. |

`found` returns nothing wrong; `none_missed` is why returning nothing would not
pass.

**Four about the table of documents:**

- An invariant of `Index`, kept by every function: each indexed document's
  slot is one of the slots. `none_missed` needs it.

- `contains(id)` is the look-up of `id` in that table (`specs.indexed`).
- `add`: if it returns `Ok`, the id is indexed.
- `remove(id)`: it returns whether the id was indexed, afterwards the id is not
  indexed, and every other id has the slot it had. With `found`, a removed
  document is in no later result.

**Not proved**, and tested instead:

- that the scores are BM25 as written above;
- that after `remove` the index answers as if the document had never been added
  (the statement above is only about the id);
- that `replace` is `remove` and `add`, that `explain` agrees with `search`, and
  everything about `sweep` but that it leaves the table of documents alone.

How the proofs go: each loop mirrors a small function of lists in
`specs/Lib.antt` (`kept`, `marked`, `gathered`), a loop invariant in
`proofs/Invariants.antt` says so, and the statements are then facts about those
functions, proved by induction in `proofs/Order.antt`, `Top.antt`, `Found.antt`
`Missed.antt` and `Inside.antt`. About 1,600 lines of proof for 680 of code.

## What is tested

`tests/cases` is a program in plain Rattle that checks itself: 118 cases.

- Scores against exact fractions from a separate script (`tests/expected.py`),
  against a slow model with its own arithmetic, exactly, and against the
  textbook formula in floats, to within what 65536ths allow.
- 25,000 made-up `add`, `remove`, `replace`, `sweep` and `set_ranking` calls in
  five runs from fixed seeds, with `search` and `explain` compared with the
  model after each.
- Ties, filters, required and helping terms, a term twice in a query, `k` of 0
  and of more than there is, empty documents and queries, fields that are not
  there, counts past 255, and with `--full` an index at its 16,777,216
  documents.

`sh tests/plant.sh` puts 22 bugs into `src/lib.rt` one at a time and checks
that each is noticed. All 22 are: five stop the build, because a contract no
longer holds (a hit too few, the filter ignored, ties the other way round,
`all_first` ignored, `>` for `>=` in "has every required term"), and the tests
catch the other 17. Before the contracts were written the tests caught all 22.

The program also reads documents, queries and expected ids from files, for a
comparison with another engine: see `tests/README.md`.

## What is assumed

- Rattle's compiler and proof checker, and the contracts of `std`'s `Vec`,
  `BTreeMap` and `String`, which `std` proves.
- That the caller's `Filter` meets its contract. In a total crate the build
  checks that; elsewhere it is on the caller.

## Speed and memory

Made-up notes with words as common as in English text, one thread, one run, on
a DigitalOcean `s-4vcpu-8gb` droplet (shared vCPUs, 8 GB), `cases --bench N`:

| notes | documents | words | build | search, k = 10: median / 95% / most | index |
|---|---|---|---|---|---|
| 1 MiB | 1,317 | 196 k | 0.08 s | 0.05 / 0.13 / 0.19 ms | 5.3 MiB |
| 4 MiB | 5,257 | 781 k | 0.30 s | 0.20 / 0.50 / 0.81 ms | 9.2 MiB |
| 8 MiB | 10,490 | 1.56 M | 0.69 s | 0.43 / 1.02 / 1.99 ms | 12.2 MiB |

A second run of the 8 MiB gave 0.53 / 1.22 / 2.28 ms: the machine is shared.

The index is what the process grew by while building it. A posting is four
bytes: 24 bits of slot and 8 of count. Removing 1,000 documents of the 8 MiB
takes 0.09 ms, and adding them again 70 ms.

## Layout

```
src/lib.rt               the library
specs/Lib.antt           what the contracts speak of
proofs/Invariants.antt   the loops' invariants
proofs/*.antt            the proofs
tests/cases/             the test program
tests/plant.sh           the planted bugs
```

## Licence

MIT.
