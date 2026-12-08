#!/usr/bin/env python3
"""Predict Solana's lowest price in USD over the next 24 hours.

Reads an embedded market snapshot (no network, no clock, no randomness),
derives one predicted low from it with a small documented rule, and writes
exactly one line to ``$MAKEFUN_OUTPUT_DIR/entry.txt``.

Snapshot (CoinGecko hourly SOL/USD, fetched 8 Dec 2026 ~21:35 WIB):
  now          $59.83   last hourly close
  24h low      $58.98
  24h high     $61.37
  7d low       $53.95
  7d high      $73.65
  Dec 6 low    $56.49   Dec 6 intraday low, the level the live field anchors
                        on (112 of 461 entries cite it; the hourly series
                        sampled $56.57, the exchange low printed $56.49)
  weekly slide about -17% into the 9 Dec FOMC decision

Derivation rule (FOMC-day flush):
  The call is that the flush sweeps *below* the Dec 6 anchor instead of
  holding it. The sweep depth is a fixed fraction of the gap between the
  current price and that anchor -- an event-day wick typically extends
  about a third of the distance the market has already travelled toward
  the level:

      predicted = DEC6_LOW - (NOW - DEC6_LOW) * FLUSH_FRACTION

  With FLUSH_FRACTION = 0.34:
      56.49 - (59.83 - 56.49) * 0.34 = 56.49 - 1.1356 = 55.3544 -> $55.35

  Sanity bounds enforced in code: the prediction must sit below the
  Dec 6 anchor (the call is a break of the low), below the 24h low, and
  above the 7d low ($53.95) -- a flush, not a crash to new weekly lows.

Gate (from the kit's RULES.txt): entry.txt is UTF-8 text of 1 to 180
characters, not only white space. The program validates the line against
that gate before writing, then reads the file back and verifies the bytes.
"""

import os
import re
import sys
from decimal import Decimal, ROUND_HALF_UP

# --- Embedded market snapshot (USD) -------------------------------------
NOW = Decimal("59.83")
LOW_24H = Decimal("58.98")
HIGH_24H = Decimal("61.37")
LOW_7D = Decimal("53.95")
HIGH_7D = Decimal("73.65")
DEC6_LOW = Decimal("56.49")

# --- Derivation rule ----------------------------------------------------
FLUSH_FRACTION = Decimal("0.34")  # about one third of the now-to-anchor gap
CENT = Decimal("0.01")

# --- Output gate (kit RULES.txt) ----------------------------------------
MIN_CHARS = 1
MAX_CHARS = 180

PRICE_RE = re.compile(r"^\$(\d+)\.(\d{2})\b")


def derive_low() -> Decimal:
    """Apply the FOMC-day flush rule to the snapshot; returns $55.35."""
    slide = weekly_slide_pct()
    if not Decimal("-30") < slide < 0:
        raise ValueError(f"weekly slide {slide}% is not a slide; re-check data")
    gap = NOW - DEC6_LOW
    raw = DEC6_LOW - gap * FLUSH_FRACTION
    predicted = raw.quantize(CENT, rounding=ROUND_HALF_UP)
    if not LOW_7D < predicted < DEC6_LOW:
        raise ValueError(
            f"predicted low {predicted} outside bounds "
            f"({LOW_7D}, {DEC6_LOW})"
        )
    if not predicted < LOW_24H:
        raise ValueError(f"predicted low {predicted} not below 24h low")
    return predicted


def weekly_slide_pct() -> Decimal:
    """7d slide from the snapshot's high to now, in percent (-18.76)."""
    slide = (NOW - HIGH_7D) / HIGH_7D * Decimal("100")
    return slide.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def compose_line(price: Decimal) -> str:
    """Assemble the single prediction line from the derived price."""
    head = f"${price:.2f}"
    sweep = "FOMC-day flush sweeps the Dec 6"
    anchor = f"${DEC6_LOW:.2f} low"
    tail = "as the -17% weekly slide holds."
    return f"{head} \u2014 {sweep} {anchor} {tail}"


def check_line(line: str) -> None:
    """Enforce the kit gate; raise ValueError on the first violation."""
    if not isinstance(line, str) or line == "":
        raise ValueError("line is empty")
    if line.strip() == "":
        raise ValueError("line is only white space")
    if line != line.strip():
        raise ValueError("line has leading or trailing white space")
    if len(line) < MIN_CHARS or len(line) > MAX_CHARS:
        raise ValueError(
            f"line is {len(line)} chars, gate is {MIN_CHARS}-{MAX_CHARS}"
        )
    if "\n" in line or "\r" in line:
        raise ValueError("line must be a single line")
    if any(ord(ch) < 32 for ch in line):
        raise ValueError("line contains control characters")
    if not any(ch.isalpha() for ch in line):
        raise ValueError("line has no letters")
    match = PRICE_RE.match(line)
    if match is None:
        raise ValueError("line must start with a $ price with 2 decimals")
    if Decimal(f"{match.group(1)}.{match.group(2)}") != derive_low():
        raise ValueError("line price does not match the derived low")


def output_path() -> str:
    """Resolve the output file from MAKEFUN_OUTPUT_DIR (grade: /output)."""
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "output"
    return os.path.join(out_dir, "entry.txt")


def run() -> str:
    """Derive, validate, write entry.txt, verify the bytes, return line."""
    price = derive_low()
    line = compose_line(price)
    check_line(line)
    path = output_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    data = line.encode("utf-8")
    with open(path, "wb") as handle:
        handle.write(data)
    with open(path, "rb") as handle:
        written = handle.read()
    if written != data:
        raise ValueError("read-back bytes differ from the written line")
    if written.decode("utf-8") != line:
        raise ValueError("read-back text differs from the line")
    return line


def self_test() -> int:
    """Gate edge cases; prints PASS/FAIL per case, exits non-zero on fail."""
    cases = []

    def expect(name, ok):
        cases.append((name, bool(ok)))
        print(f"{'PASS' if ok else 'FAIL'}  {name}")

    expect("derived low is $55.35", derive_low() == Decimal("55.35"))
    expect("weekly slide is -18.76%", weekly_slide_pct() == Decimal("-18.76"))
    expect("predicted below Dec 6 anchor", derive_low() < DEC6_LOW)
    expect("predicted above 7d low", derive_low() > LOW_7D)
    expect("predicted below 24h low", derive_low() < LOW_24H)
    expect("derive is deterministic", derive_low() == derive_low())
    line = compose_line(derive_low())
    try:
        check_line(line)
        expect("composed line passes the gate", True)
    except ValueError:
        expect("composed line passes the gate", False)
    expect("line is 83 chars", len(line) == 83)
    expect("line is one line", "\n" not in line)

    def rejects(name, bad):
        try:
            check_line(bad)
            expect(name, False)
        except ValueError:
            expect(name, True)

    rejects("empty line rejected", "")
    rejects("white-space-only rejected", "   ")
    rejects("over-long line rejected", "$55.35 " + "x" * 200)
    rejects("multi-line rejected", "$55.35 line one\nline two")
    rejects("leading space rejected", " $55.35 FOMC flush")
    rejects("trailing space rejected", "$55.35 FOMC flush ")
    rejects("control char rejected", "$55.35 FOMC\x07 flush")
    rejects("wrong price rejected", "$55.36 \u2014 FOMC-day flush sweeps "
            f"the Dec 6 ${DEC6_LOW:.2f} low as the -17% weekly slide holds.")
    rejects("one-decimal price rejected", "$55.3 \u2014 FOMC-day flush")
    rejects("no-letters rejected", "$55.35 123456")

    failed = [name for name, ok in cases if not ok]
    print(f"self-test: {len(cases) - len(failed)}/{len(cases)} passed")
    return 1 if failed else 0


def main(argv) -> int:
    if "--self-test" in argv:
        return self_test()
    try:
        line = run()
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
