# Plan for rattle_search

An inverted index in memory, with weighted fields and BM25 ranking in whole
numbers. Pure Rattle, `#![total]`, no axioms.

## Data layout

```
Index {
    fields: Vec<Field>,                  // weight and length of one use, per field
    k1, b: u32,                          // in thousandths
    slots: BTreeMap<u64, u32>,           // id -> slot: the documents in the index
    docs:  Vec<Doc>,                     // by slot: weighted length, alive or not
    terms: BTreeMap<String, Vec<u32>>,   // term -> postings, each `slot << 8 | count`
    total: u64,                          // the lengths of the live documents together
    dead:  Vec<u32>,                     // removed slots whose postings are still there
    free:  Vec<u32>,                     // slots with no postings, to use again
}
```

- A posting is 4 bytes, not 8: 24 bits of slot (16,777,216 documents) and a
  weighted count that stops at 255. Counts are weighted when the document is
  added (BM25F: one count per term and document, one saturation), so fields
  cost nothing in the index.
- `slots` is the only record of which ids are in the index. `search` walks it
  for its candidates, so "in the index" and "no id twice" rest on the B-tree's
  own contract and not on an invariant of mine.
- `remove` takes the id out of `slots`, lowers the count and the total length,
  and marks the slot dead: O(log n). How many live documents hold a term is
  counted from live slots at search time, so rarity is right at once. The dead
  postings are swept out in one pass when a quarter of the slots are dead.

## Order of results

Documents with every required term first (unless turned off), then the higher
score, then the lower id. That is a strict total order, so ties are settled.

## Arithmetic

Score of one term in one document, in 65536ths, with `tf` the weighted count,
`dl` the weighted length, `N` live documents, `L` their lengths together:

    floor(idf * tf * (k1 + 1000) * 1000 * L
          / (tf * 10^6 * L + k1 * ((1000 - b) * L + b * dl * N)))

worked in `u128` with saturating operations, which cannot saturate inside the
index's own limits. `idf = log2(2N + 2) - log2(2n + 1)` in 65536ths. A sum of scores saturates at `u64::MAX`.

## Theorems, as contracts on the public `search`

As they came out (the README has them in full):

1. `length result <= k`; `Sorted result`; ids distinct; every hit is
   indexed, passes the filter, and has a posting under a query term.
2. The best `k`: there is one list of candidates, with one hit for every
   indexed id that passes the filter and has a posting under a query term and
   none other; each has the score and the `all` that the tally gives its
   document, where the tally is a function in `specs/`; and the result is the
   best `k` of that list.
3. `remove`: the id is no longer indexed (so by 1 in no later result) and
   every other id keeps its slot. The full "as if never added" is tested
   against a naive model; proving it needs the whole representation invariant.

## How

- Each loop mirrors a small recursive function in `specs/`: marking the slots
  that postings name, gathering candidates from `slots`, and keeping the best
  `k`. The loop invariant is "what is done, then the function on the rest, is
  the function on all". The theorems are then lemmas about lists, proved by
  induction in `proofs/`, and applied at `search`'s return.
- Filters are a trait with a ghost member `keeps : Self -> id -> Bool`, so the
  contract can say "passes the filter".
- Scores are specified by mirror too: `specs.tallied` is the tally, down to the
  logarithm. That the formula is BM25 is tested, and read.

## What could fail

- `u128` division missing or slow: fall back to `u64` with stated bounds.
- The B-tree iterator's contract may be awkward in a `for` loop: fall back to
  collecting the entries first.
- Theorem 2 needs every slot in `slots` to be inside the tally, an invariant
  of `Index`. If keeping it through `add` costs too much, 2 is given up.
- Build turnaround of minutes limits how many proof attempts fit.
