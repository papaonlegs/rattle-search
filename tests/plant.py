"""Plants one bug at a time in src/lib.rt and sees whether the tests notice.

Called by plant.sh, from the repository's top folder. Each bug is a line of
the source and what to put in its place. The source has to have the line
exactly once, or this stops.
"""
import subprocess
import sys
import time

SOURCE = "src/lib.rt"
CASES = "bazel-bin/tests/cases/cases"

BUGS = [
    ("remove leaves the total length as it was",
     "self.total = self.total.saturating_sub(length as u64);", "self.total = self.total.saturating_sub(0);"),
    ("add leaves the total length as it was",
     "self.total = self.total.saturating_add(length as u64);", "self.total = self.total.saturating_add(0);"),
    ("rarity counts the postings of removed documents",
     "if is_live(&self.docs, *posting) {", "if is_live(&self.docs, *posting) || true {"),
    ("rarity adds 1 and not 2",
     "let above = documents.saturating_mul(2).saturating_add(2);", "let above = documents.saturating_mul(2).saturating_add(1);"),
    ("a score lacks the factor k1 + 1",
     ".saturating_mul(k1.saturating_add(1000))", ".saturating_mul(1000)"),
    ("a score's length isn't offset by 1 - b",
     "let flat = 1000u128.saturating_sub(b).saturating_mul(total);", "let flat = 1000u128.saturating_mul(total);"),
    ("b isn't capped at 1000",
     "self.b = if b > 1000 { 1000 } else { b };", "self.b = b;"),
    ("having every required term takes one more than all",
     "all: cell.found >= needed });", "all: cell.found > needed });"),
    ("equal scores go by the higher id",
     "one.id < other.id", "one.id > other.id"),
    ("all_first is ignored",
     "if all_first && one.all != other.all {", "if false && one.all != other.all {"),
    ("a count loses its highest bit",
     "posting & 0xff\n", "posting & 0x7f\n"),
    ("a count past 255 isn't capped",
     "let count = if count > MAX_COUNT { MAX_COUNT } else { count };", "let count = count;"),
    ("a document's length sums weights",
     "length = length.saturating_add(long);", "length = length.saturating_add(weight);"),
    ("sweep frees slots but keeps their postings",
     "list.retain(|posting| is_live(docs, *posting));", "list.retain(|posting| is_live(docs, *posting) || true);"),
    ("sweep keeps terms with no postings",
     "if list.is_empty() {", "if false {"),
    ("sweep comes at an eighth",
     "if self.dead.len().saturating_mul(4) >= self.dead.len().saturating_add(self.slots.len()) {",
     "if self.dead.len().saturating_mul(8) >= self.dead.len().saturating_add(self.slots.len()) {"),
    ("replace doesn't take the old one out",
     "let had = self.remove(id);", "let had = self.contains(id);"),
    ("the filter is ignored",
     "if cell.hit && filter.keep(*id) {", "if cell.hit && (filter.keep(*id) || true) {"),
    ("a term twice in the query counts twice",
     "let first = !is_named(query, want.text.as_str(), at);", "let first = true;"),
    ("a helping term is taken as required",
     "if want.required && want.text.as_str() == text {", "if want.text.as_str() == text {"),
    ("one hit too few",
     "if best.len() > k {", "if best.len() >= k {"),
    ("the worst k are kept, not the best",
     """    if at == 0 && best.len() >= k {
        return;
    }
    best.insert(at, hit);
    if best.len() > k {
        best.remove(0);
    }
""",
     """    best.insert(at, hit);
    if best.len() > k {
        best.pop();
    }
"""),
    ("explain wants the helping terms too",
     "if required && part.count == 0 {", "if part.count == 0 {"),
]


def build():
    done = subprocess.run(["bazel", "build", "-j", "2", "//..."], capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr


def failures():
    """The labels that fail, and how the program ended."""
    try:
        done = subprocess.run([CASES], capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return ["(it doesn't end)"], "no end"
    labels = [line[5:].strip() for line in done.stdout.split("\n") if line.startswith("FAIL ") and "---" not in line]
    if done.returncode not in (0, 1):
        labels.append(f"(it dies with {done.returncode})")
    return labels, done.returncode


def main():
    with open(SOURCE) as file:
        good = file.read()
    for name, old, new in BUGS:
        if good.count(old) != 1:
            sys.exit(f"plant: '{name}': the source has its line {good.count(old)} times: {old.strip()}")
    status, log = build()
    if status:
        sys.exit("plant: the source as it is doesn't build\n" + log[-3000:])
    known, _ = failures()
    print(f"as it is: {len(known)} cases fail" + "".join(f"\n    {label}" for label in known), flush=True)
    survived = []
    try:
        for name, old, new in BUGS:
            started = time.time()
            with open(SOURCE, "w") as file:
                file.write(good.replace(old, new))
            status, log = build()
            if status:
                # Say what the build said, so that a bug that only fails to compile is seen.
                said = [line for line in log.split("\n") if line.startswith(("error", "ERROR")) or "open goal" in line]
                print(f"caught by the BUILD | {name} | {(said or ['?'])[0][:200]} | {(said or ['?'])[-1][:200]}", flush=True)
                continue
            labels, _ = failures()
            new_ones = [label for label in labels if label not in known]
            if new_ones:
                print(f"caught by the tests | {name} | {len(new_ones)} cases, first: {new_ones[0]} | {time.time() - started:.0f} s", flush=True)
            else:
                survived.append(name)
                print(f"SURVIVED | {name}", flush=True)
    finally:
        with open(SOURCE, "w") as file:
            file.write(good)
    print(f"{len(BUGS) - len(survived)} of {len(BUGS)} planted bugs caught")
    return 1 if survived else 0


sys.exit(main())
