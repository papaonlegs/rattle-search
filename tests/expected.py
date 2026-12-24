#!/usr/bin/env python3
"""Works out the numbers in cases/src/literal.rt, from BM25's formula in exact
fractions and logarithms rounded down from their exact values. It shares no
code with the library. Run it by hand: python3 tests/expected.py > tests/cases/src/literal.rt
"""
from fractions import Fraction


def log2(n):
    """floor(65536 * log2(n)), exactly: n^65536 has one more bit than that."""
    return (n**65536).bit_length() - 1


def scores(docs, query):
    fields, ranking, held = [(1, 1)], (1200, 750), {}
    for line in docs.split("\n"):
        if line.startswith("# fields:"):
            fields = [tuple(map(int, f.split("/"))) for f in line[9:].split()]
        elif line.startswith("# ranking:"):
            ranking = tuple(map(int, line[10:].split()))
        elif line:
            doc, _, terms = line.partition("\t")
            held[int(doc)] = [(int(f), t) for f, _, t in (x.partition(":") for x in terms.split())]
    k1, b = Fraction(ranking[0], 1000), Fraction(min(ranking[1], 1000), 1000)
    length = {d: sum(fields[f][1] for f, _ in terms) for d, terms in held.items()}
    mean = Fraction(sum(length.values()), len(held)) if held else 0
    top, _, words = query.partition("\t")
    wants = {}
    for word in words.split():
        text = word.removeprefix("?")
        wants[text] = wants.get(text, False) or not word.startswith("?")
    counts = {t: {d: min(255, sum(fields[f][0] for f, x in terms if x == t)) for d, terms in held.items()} for t in wants}
    rows = []
    for d in held:
        if not any(counts[t][d] for t in wants):
            continue
        score = 0
        for t in wants:
            tf = counts[t][d]
            if tf:
                n = sum(1 for c in counts[t].values() if c)
                idf = log2(2 * len(held) + 2) - log2(2 * n + 1)
                ratio = Fraction(length[d]) / mean if mean else 0
                score += int(idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * ratio)))
        complete = all(counts[t][d] for t, needed in wants.items() if needed)
        rows.append((not complete, -score, d))
    rows.sort()
    return " ".join(f"{d}={-s}{'~' if missing else ''}" for missing, s, d in rows[: int(top)])


CASES = [
    ("one field", "1\t0:lemon 0:tree\n2\t0:lemon 0:lemon 0:cake 0:with 0:lemon\n3\t0:tree 0:house",
     ["9\tlemon", "9\ttree", "9\tlemon tree", "9\t?lemon ?tree", "9\tlemon ?house", "2\t?tree ?lemon ?house", "9\tplum", "9\t"]),
    ("four fields",
     "# fields: 3/3 3/0 2/2 1/1\n"
     "10\t0:storm 0:lamp 3:the 3:lamp 3:went 3:out 3:in 3:the 3:storm\n"
     "7\t1:lamp 3:buy 3:a 3:lamp 3:and 3:oil\n"
     "99\t2:oil 2:lamp 3:oil 3:oil 3:oil\n"
     "3\t0:nothing 3:here\n"
     "18446744073709551615\t1:storm 1:oil",
     ["9\tlamp", "9\tlamp oil", "9\t?lamp ?oil ?storm", "9\tstorm lamp", "1\tstorm ?oil", "9\tthe ?the", "9\toil storm the"]),
    ("k1 0.9 and b 0.4", "# ranking: 900 400\n1\t0:a 0:b 0:c 0:a\n2\t0:a\n3\t0:b 0:b 0:b 0:b 0:b 0:b 0:b 0:b\n4\t0:c 0:d",
     ["9\ta", "9\tb", "9\ta b", "9\t?a ?b ?c ?d", "3\td ?a"]),
    ("k1 0", "# ranking: 0 750\n1\t0:a 0:b 0:c 0:a\n2\t0:a\n3\t0:b 0:b 0:b", ["9\ta", "9\t?a ?b", "9\ta b ?c"]),
    ("b 0", "# ranking: 1200 0\n1\t0:a 0:b 0:c 0:a\n2\t0:a\n3\t0:b 0:b 0:b 0:a", ["9\ta", "9\t?a ?b", "9\ta b ?c"]),
    ("b past 1000 is 1000", "# ranking: 1200 2500\n1\t0:a 0:b 0:c 0:a\n2\t0:a\n3\t0:b 0:b 0:b 0:a", ["9\ta", "9\t?a ?b"]),
    ("equal scores", "50\t0:x 0:y\n4\t0:x 0:y\n30\t0:y 0:x\n8\t0:x 0:z\n6\t0:w",
     ["9\tx", "3\tx", "9\tx y", "9\tx ?y", "9\ty ?z"]),
    ("a count past 255", "# fields: 3/1 1/1\n1\t" + "0:x " * 84 + "1:x 1:x\n2\t" + "0:x " * 85 + "1:q\n3\t" + "0:x " * 90 + "\n4\t1:y",
     ["9\tx", "9\tx ?q", "9\t?y ?q"]),
    ("no lengths at all", "# fields: 2/0\n1\t0:a 0:a\n2\t0:a 0:b\n3", ["9\ta", "9\ta b"]),
    ("one document", "5\t0:a 0:b 0:b", ["9\ta", "9\tb ?a", "0\ta"]),
]


def quoted(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\t", "\\t").replace("\n", "\\n") + '"'


print("//! Small documents and queries with the results worked out by `tests/expected.py`,")
print("//! which wrote this file. The formats are in `files.rt`; `~` is a missing required term.")
print()
print("/// What it is about, the documents, a query, and its result.")
rows = [(name, docs, q, scores(docs, q)) for name, docs, queries in CASES for q in queries]
print(f"pub const CASES: [(&str, &str, &str, &str); {len(rows)}] = [")
for row in rows:
    print("    (\n" + "".join(f"        {quoted(x)},\n" for x in row) + "    ),")
print("];")
