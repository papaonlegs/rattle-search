# rattle-search

A small full-text index for [Rattle](https://github.com/anthropics/rattle), held
in memory: documents under a `u64` id, a few weighted fields, BM25 ranking in
whole numbers, `add`, `remove`, `replace`, `search` with a filter, and `explain`.

It does not split text. You give it terms, as strings, and it never looks
inside one. It has no dependency but Rattle's `std`, and it does no IO.

> **Status: experimental.** The library is proved total, and `search` is proved
> to return the best `k`, in order, of the documents that match, each with the
> score that a written-out function of the index's tables gives it. That those
> tables hold what was added, and that the function is BM25, is tested, not
> proved. Nobody outside has reviewed it.

## Use

```starlark
bazel_dep(name = "rattle_search", version = "0.1.0")
```

It comes from the Rattle registry and needs a Rattle checkout: the two lines
for that are under [Building](#building).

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

Also there: `len`, `is_empty`, `contains(id)`, `set_ranking(k1, b)`, `sweep`,
and two views of the terms. `vocabulary()` gives the terms that at least one
document in the index has, in the order of their bytes: what to choose from
when a query matches nothing and you want to offer the nearest words. It walks
every posting of the index, so keep what it gives if you ask often.
`term_count()` is how many terms have postings, and until the next sweep that
counts the terms that only removed documents have.

`log2` and `rarity` are public so that the tests can reach them. Their values
may change in a later version; don't build on them.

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
no entry changes no length, a free slot past the table of documents isn't given
out, and `add` whose new slot has no entry gives `Refused::Full` (the proof of
`add` rules this one out).

The library builds for x86-64 Linux only, as its `targets` line says.

## What things cost

A `search` does four things, and none of them is clever:

- It makes one cell of 16 bytes for every slot of the table of documents, dead
  ones included, and throws them away at the end.
- For each different term of the query it walks the term's postings twice:
  once to count the documents that are still there, once to score.
- It then walks the whole table of documents, every id in the index, to pick
  up those whose cell was marked.
- It keeps its best `k` in a sorted list, which costs the matching documents
  times `k` at worst. That is meant for a `k` in the tens.

To know whether a term came earlier in the query, and whether it is required
anywhere in it, each term is compared with the others: the cost grows with the
square of the query's length. Ten terms are at most 150 comparisons of strings
and ten thousand are 150 million, so cap the queries you take from outside.

`add` sorts the document's terms, and looks each different one up among the
terms of the index. `remove` costs a look-up, and now and then a sweep: see
below.

## Removing

`remove` takes the id out of the table of documents, lowers the count and the
total length, and marks the slot dead. How many documents hold a term is counted
from the live ones at each search, so counts, lengths and rarity are right at
once. The dead postings are swept out when a quarter of the slots in use are
dead (the dead ones against the dead and the live together, however many slots
the table once had), or when you call `sweep`.

A sweep is one pass over every posting of the index: 3.5 ms for the 8 MiB
of notes below. So a `remove` is a look-up, and removing a quarter of the
documents costs one sweep on top. Until it comes, a search still makes a cell
for each dead slot and steps over its postings.

## What is proved

`bazel build //...` checks all of it. There is no axiom, no `proved = False`, no
`dialect(Rust)` and no FFI.

**Totality.** The whole library is `#![total]`: on every input each function
returns, without a panic, an overflow or an index out of range. Running out of
memory is outside that.

**Five statements about `search`**, as `ensures` clauses on the public function
in `src/lib.rt`. What they speak of is defined in `specs/Lib.antt`, which is
400 lines and is the thing to read.

| clause | in one sentence | what it does not say |
|---|---|---|
| `at_most` | The result has at most `k` hits. | |
| `sorted` | No hit is better than one before it, by the order above. | |
| `distinct` | No two hits have one id. | |
| `found` | Every hit's id is indexed (`contains` would say so), the filter keeps it, and a term of the query has a posting for its document. | That the posting was put there by `add` for that document. A helping term counts as a term of the query. |
| `best` | There is one list of candidates, and the result is its best `k`. | See below. |

`best` in full. There is a list of hits, the candidates, such that:

1. **Who is in it.** It has a hit for every indexed id that the filter keeps
   and for whose document a term of the query has a posting, and no other hit,
   and its ids rise, so it has one hit for each.
2. **What they score.** Each candidate's `score` and `all` are the ones that
   the tally gives its document. The tally is `specs.tallied` and
   `specs.needed`: functions of the query, the posting lists, the table of
   lengths, the total length, the number of documents, `k1` and `b`, written out
   down to the logarithm (`specs.logarithm`, `rarity`, `share`). For each
   different term of the query, in order, each posting of the term adds its
   share to its document's score, and the score stops at `u64::MAX`. `all` is
   true when the required terms' postings for the document are at least as many
   as the different required terms of the query.
3. **Which are returned.** Every hit of the result is a candidate. Every
   candidate is in the result, or the result has `k` hits and the candidate is
   better than none of them.

With `sorted` and `distinct` that pins the result down: the `k` best candidates,
best first. A search that returned the worst `k`, or `k` hits with made-up
scores, would not pass.

What `best` does not say:

- That the tables are right. The tally is a function of the posting lists, the
  lengths and the total as they are in the index. No invariant says that they
  are those of the documents that were added and not removed. The tests say
  so, against a model.
- That the function is BM25. It is the whole-number formula above, and reading
  `specs/Lib.antt` is how you check that. The tests compare it with exact
  fractions and with the textbook formula in floats.
- That `all` means "has every required term". It counts postings, which is the
  same thing if no posting list names a document twice. `add` writes one
  posting per term and document, and that is tested, not proved.

**Four about the table of documents:**

- An invariant of `Index`, kept by every function: each indexed document's
  slot is one of the slots. `best` needs it.

- `contains(id)` is the look-up of `id` in that table (`specs.indexed`).
- `add`: if it returns `Ok`, the id is indexed. If it refuses, the whole index is
  as it was, not only this table.
- `remove(id)`: it returns whether the id was indexed, afterwards the id is not
  indexed, and every other id has the slot it had. With `found`, a removed
  document is in no later result.

**Not proved**, and tested instead:

- that the posting lists, the lengths and the total are those of the documents
  in the index, and with that, that after `remove` the index answers as if the
  document had never been added (the statement above is only about the id);
- that the tally's formula is BM25 as written above;
- that `replace` is `remove` and `add`, that `explain` agrees with `search`,
  what `vocabulary` and `term_count` give, and everything about `sweep` but
  that it leaves the table of documents alone.

How the proofs go: each loop mirrors a small function of lists in
`specs/Lib.antt` (`kept`, `marked`, `marked_cells`, `tallied_from`, `gathered`,
`shifted` and `squared` for the logarithm), a loop invariant in
`proofs/Invariants.antt` says so, and the statements are then facts about those
functions, proved by induction in `proofs/Order.antt`, `Top.antt`, `Found.antt`,
`Missed.antt`, `Inside.antt` and `Score.antt`. About 2,300 lines of proof
for 740 of code and 400 of specification.

Two things follow from proving by mirror, and you should know them. The part of
the specification that says what a score is has the same shape as the code, so
it shows that the code computes that function, and it is for you to read the
function. And a bug planted in the arithmetic now stops the build, because the
code no longer matches, before any test runs.

## What is tested

`tests/cases` is a program in plain Rattle that checks itself: 122 cases.

- Scores against exact fractions from a separate script (`tests/expected.py`),
  against a slow model with its own arithmetic, exactly, and against the
  textbook formula in floats, to within what 65536ths allow.
- About 25,000 made-up `add`, `remove`, `replace`, `sweep` and `set_ranking` calls in
  five runs from fixed seeds. Each call's answer and the sizes are compared with
  the model's, and after every third call so are `search` and `explain`.
- Ties, filters, required and helping terms, a term twice in a query, `k` of 0
  and of more than there is, empty documents and queries, fields that are not
  there, counts past 255, and with `--full` an index at its 16,777,216
  documents.

`sh tests/plant.sh` puts 23 bugs into `src/lib.rt` one at a time and checks
that each is noticed. All 23 are. Thirteen stop the build, because a contract
no longer holds: the worst `k` kept in place of the best, a hit too few, the
filter ignored, ties the other way round, `all_first` ignored, `>` for `>=` in
"has every required term", a term that is twice in the query counted twice, a
helping term taken as required, and five in the arithmetic of a score. The
tests catch the other ten, which are in `add`, `remove`, `replace`, `sweep`,
`set_ranking` and `explain`, where nothing is proved but the table of documents
and that a refused `add` changes nothing. A bug that stops the build never
reaches the tests; before the contracts were written, the tests alone caught
the 22 that there were then.

The program also reads documents, queries and expected ids from files, for a
comparison with another engine: see `tests/README.md`.

## What is assumed

- Rattle's compiler and proof checker, and the contracts of `std`'s `Vec`,
  `BTreeMap` and `String`, which `std` proves.
- That the caller's `Filter` meets its contract. In a total crate the build
  checks that; elsewhere it is on the caller.

## Speed and memory

Made-up notes with words as common as in English text, one thread, one run, on
a Google Cloud `n4-standard-8` machine (8 vCPUs, 32 GB), `cases --bench N`:

| notes | documents | words | build | search, k = 10: median / 95% / most | index | one sweep |
|---|---|---|---|---|---|---|
| 1 MiB | 1,317 | 196 k | 0.05 s | 0.03 / 0.06 / 0.09 ms | 5.3 MiB | 0.6 ms |
| 4 MiB | 5,257 | 781 k | 0.20 s | 0.10 / 0.22 / 0.36 ms | 9.2 MiB | 2.3 ms |
| 8 MiB | 10,490 | 1.56 M | 0.40 s | 0.20 / 0.43 / 0.69 ms | 12.2 MiB | 3.5 ms |

A second run of the 8 MiB gave 0.20 / 0.44 / 0.70 ms. On a shared 4-vCPU
DigitalOcean droplet, measured before the last changes to the code, each of
these took about twice as long.

"Build" is from the text to the index, with splitting the text into terms. The
index is what the process grew by while building it. A posting is four bytes:
24 bits of slot and 8 of count. Removing 1,000 documents of the 8 MiB takes
0.07 ms, since that is not yet a quarter, and adding them again 35 ms. Removing
1,000 of the 1 MiB's 1,317 takes 4.4 ms, because it sweeps on the way.

## Layout

```
src/lib.rt               the library
specs/Lib.antt           what the contracts speak of
proofs/Invariants.antt   the loops' invariants
proofs/*.antt            the proofs
tests/cases/             the test program
tests/plant.sh           the planted bugs
```

## Building

The module depends on `rattle` alone. Point it at a bootstrapped Rattle checkout,
for example with `--override_module=rattle=/path/to/rattle/rattle` or a
`local_path_override` in your root module, and include the registry:

```
common --registry=https://rattle.onle.gs
common --registry=https://bcr.bazel.build
```

`bazel build //...` builds the library and the test program and checks every
proof. It builds for x86-64 Linux only.

## Licence

MIT.
