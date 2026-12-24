"""
Read PLFS unit-level data: fixed-width text, driven by the round's own layout.

PLFS arrives from MoSPI's microdata portal as plain text with no delimiters, no
header and no column names, plus a separate layout spreadsheet giving each
field's block, name, byte position and length. Nothing about the text file tells
you where a column starts. Everything here is therefore driven by the layout you
downloaded with your data, rather than by positions written into this script:
positions change between rounds, and a script that hardcodes them is a script
that quietly reads the wrong bytes a year later.

    from load_plfs import read_layout, read_fixed_width, apply_weight
    layout = read_layout("Data_LayoutPLFS_2022.csv")
    hh = read_fixed_width("CHHV1.txt", layout, block="household")
    hh = apply_weight(hh, kind="combined")

No data ships with this script. Register at microdata.gov.in and download the
round you want; see README.md.
"""

from __future__ import annotations

import argparse
import os
import sys

import numpy as np
import pandas as pd

# Field names in MoSPI's READMEs, matched without regard to case. The multiplier
# is MLTS in the 2021 release and MULT in the current files for 2022 to 2025.
# Byte positions move between rounds, which is why they are read from the layout
# rather than written here.
WEIGHT_FIELDS = ("MLTS", "MULT")
SUBSAMPLE_FSU_FIELD = "NSS"
COMBINED_FSU_FIELD = "NSC"
QUARTERS_FIELD = "NO_QTR"

# The common primary key, in the order MoSPI lists it. Lengths are taken from
# the layout at run time; these are the field names to look for.
KEY_FIELDS = ["Quarter", "FSU_Serial_No", "Hamlet_Group_Sub_Block_No",
              "Second_Stage_Stratum_No", "Sample_Household_No"]

# From January 2025 the key is month, visit, sector, FSU, second stage stratum
# and household, with no hamlet group. These are the names in the Field_Name
# column of MoSPI's own 2025 layout.
KEY_FIELDS_2025 = ["month", "visit", "sec", "mfsu", "sss", "ssu"]

LAYOUT_COLUMNS = ["block", "name", "start", "length", "decimals", "label"]


class PLFSError(Exception):
    """Raised when continuing would produce a wrong answer rather than no answer."""


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------

def read_layout(path: str, sheet=0) -> pd.DataFrame:
    """Read a layout into the canonical form and check that it is usable.

    Accepts a CSV or an Excel export of MoSPI's Data_Layout file. Column names
    are matched loosely, because the header wording varies between rounds
    ("Byte Position", "Start", "Position (From)" have all appeared).

    Positions in MoSPI layouts are 1-indexed and inclusive, which is the single
    most common source of a silently misread file: Python slices from 0, so a
    field at position 32 of length 5 is characters [31:36], not [32:37]. Reading
    one byte late produces numbers rather than an error.

    MoSPI's workbooks hold one sheet per data file, so pass `sheet` by name
    ("CHHV1") when reading the workbook directly.
    """
    if path.lower().endswith((".xlsx", ".xls")):
        raw = pd.read_excel(path, sheet_name=sheet)
    else:
        raw = pd.read_csv(path)

    keys = [str(c).strip().lower().replace("_", " ") for c in raw.columns]
    # The 2025 layout has both a Full Name (a description) and a Field_Name.
    full_name = "label" if "field name" in keys else "name"

    rename = {}
    for col in raw.columns:
        key = str(col).strip().lower().replace("_", " ")
        if key in ("block", "block no", "block number", "schedule block"):
            rename[col] = "block"
        elif key in ("name", "field name", "column name", "variable", "variable name"):
            rename[col] = "name"
        elif key == "full name":
            rename[col] = full_name
        elif key in ("start", "byte position", "byte position (start)", "position from",
                     "from", "start position"):
            rename[col] = "start"
        elif key in ("length", "size", "bytes", "field length"):
            rename[col] = "length"
        elif key in ("decimals", "decimal", "no of decimals", "decimal places"):
            rename[col] = "decimals"
        elif key in ("label", "description", "field description"):
            rename[col] = "label"
    layout = raw.rename(columns=rename)

    missing = [c for c in ("name", "start", "length") if c not in layout.columns]
    if missing:
        raise PLFSError(
            f"The layout is missing {', '.join(missing)}. Expected columns like "
            f"{LAYOUT_COLUMNS}. Rename the columns of your MoSPI layout export to match."
        )
    for col in ("block", "decimals", "label"):
        if col not in layout.columns:
            layout[col] = 0 if col == "decimals" else ""

    layout = layout[LAYOUT_COLUMNS].copy()
    layout["name"] = layout["name"].astype(str).str.strip()
    for col in ("start", "length", "decimals"):
        layout[col] = pd.to_numeric(layout[col], errors="coerce")
    layout["decimals"] = layout["decimals"].fillna(0)
    layout = layout.dropna(subset=["start", "length"])
    layout[["start", "length", "decimals"]] = layout[["start", "length", "decimals"]].astype(int)
    layout["end"] = layout["start"] + layout["length"] - 1

    validate_layout(layout)
    return layout.reset_index(drop=True)


def validate_layout(layout: pd.DataFrame) -> list[str]:
    """Refuse a layout that cannot describe a real file, and report the odd bits.

    Overlapping fields are fatal: two columns cannot occupy one byte, and the
    usual cause is a transcription slip that shifts everything after it. Gaps
    are not fatal, because MoSPI layouts do legitimately leave filler bytes, but
    they are worth seeing.
    """
    problems = []
    if (layout["start"] < 1).any():
        bad = layout.loc[layout["start"] < 1, "name"].tolist()
        raise PLFSError(f"Positions must be 1-indexed; these start below 1: {bad}")
    if (layout["length"] < 1).any():
        bad = layout.loc[layout["length"] < 1, "name"].tolist()
        raise PLFSError(f"These fields have a length below 1: {bad}")

    for block, chunk in layout.groupby(layout["block"].astype(str), sort=False):
        chunk = chunk.sort_values("start")
        prev_end, prev_name = 0, None
        for row in chunk.itertuples():
            if row.start <= prev_end:
                raise PLFSError(
                    f"In block {block!r}, {row.name} starts at byte {row.start} but "
                    f"{prev_name} already runs to byte {prev_end}. Overlapping fields "
                    "usually mean a shifted row in the layout, and every field after "
                    "it will read the wrong bytes."
                )
            if row.start > prev_end + 1 and prev_name is not None:
                problems.append(f"block {block}: bytes {prev_end + 1}-{row.start - 1} "
                                f"unused between {prev_name} and {row.name}")
            prev_end, prev_name = row.end, row.name
    return problems


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------

def read_fixed_width(path: str, layout: pd.DataFrame, block=None, columns=None,
                     apply_decimals: bool = True, quiet: bool = False) -> pd.DataFrame:
    """Read a PLFS text file using the layout.

    `block` selects one block of the schedule; `columns` selects field names.
    Reading only what you need matters: the person file for a single year runs
    to several hundred thousand records.
    """
    whole = spec = layout
    if block is not None:
        spec = spec[spec["block"].astype(str) == str(block)]
        if spec.empty:
            available = sorted(layout["block"].astype(str).unique())
            raise PLFSError(f"No block {block!r} in the layout. Available: {available}")
        whole = spec
    if columns is not None:
        wanted = list(columns)
        present = set(spec["name"])
        absent = [c for c in wanted if c not in present]
        if absent and not quiet:
            print(f"  not in this layout: {', '.join(absent)}", file=sys.stderr)
        spec = spec[spec["name"].isin(wanted)]
        if spec.empty:
            raise PLFSError("None of the requested fields exist in this layout.")

    spec = spec.sort_values("start")
    # MoSPI positions are 1-indexed and inclusive; pandas colspecs are 0-indexed
    # and half-open. This conversion is the whole ball game.
    colspecs = [(int(r.start) - 1, int(r.start) - 1 + int(r.length)) for r in spec.itertuples()]
    names = spec["name"].tolist()

    df = pd.read_fwf(path, colspecs=colspecs, names=names, dtype=str, header=None)
    check_record_length(path, whole, quiet=quiet)

    for col in names:
        df[col] = _numeric_or_text(df[col])

    if apply_decimals:
        df = apply_implied_decimals(df, spec, quiet=quiet)
    if not quiet:
        print(f"  {len(df):,} records, {len(names)} fields", file=sys.stderr)
    return df


def _numeric_or_text(raw: pd.Series) -> pd.Series:
    """Make a column numeric, unless that would throw away what is in it.

    Quarter is stored as Q1 to Q4 and visit as V1, so coercing every field to a
    number empties them without an error, and a household key built afterwards has
    no quarter in it. A column with any non-numeric entry is returned as text.
    """
    text = raw.str.strip()
    text = text.mask(text == "")
    number = pd.to_numeric(text, errors="coerce")
    if (number.isna() & text.notna()).any():
        return text
    return number


def _find_field(df: pd.DataFrame, *names):
    """The first column whose name matches one of `names`, ignoring case."""
    by_key = {str(c).strip().upper(): c for c in df.columns}
    for name in names:
        if name.upper() in by_key:
            return by_key[name.upper()]
    return None


def apply_implied_decimals(df: pd.DataFrame, spec: pd.DataFrame,
                           quiet: bool = False) -> pd.DataFrame:
    """Divide each field by ten to the power of its declared decimal places.

    The scale comes from the layout rather than from anything in this script.

    The multiplier is the exception and is always left as stored. It has two
    implied decimal places, and the division by 100 in MoSPI's weight rule is
    what restores them. Scaling it here as well would divide it by 100 twice and
    make every population total a hundred times too small.
    """
    df = df.copy()
    for row in spec.itertuples():
        if row.name.upper() in WEIGHT_FIELDS:
            if row.decimals and not quiet:
                print(f"  {row.name}: left as stored; apply_weight divides it by 100",
                      file=sys.stderr)
            continue
        if row.decimals and row.name in df.columns:
            df[row.name] = df[row.name] / (10 ** int(row.decimals))
            if not quiet:
                print(f"  {row.name}: {row.decimals} implied decimal place(s)", file=sys.stderr)
    return df


def check_record_length(path: str, layout: pd.DataFrame, quiet: bool = False) -> int:
    """Compare the file's line length against the last byte the layout describes."""
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        first = fh.readline().rstrip("\n").rstrip("\r")
    actual, declared = len(first), int(layout["end"].max())
    if actual != declared and not quiet:
        print(f"  record length is {actual} but the layout describes {declared} bytes. "
              "Check that the layout and the data are from the same round.",
              file=sys.stderr)
    return actual


# ---------------------------------------------------------------------------
# Weights
# ---------------------------------------------------------------------------

def apply_weight(df: pd.DataFrame, kind: str = "combined", weight_field: str = None,
                 period: str = "annual", quiet: bool = False) -> pd.DataFrame:
    """Add the final weight, following the rule MoSPI gives for the round.

    kind="combined" and kind="subsample" are for data collected up to December
    2024, when the sample was drawn as two interpenetrating sub-samples:

        sub-sample estimate:  MULT/100
        combined estimate:    MULT/100 if NSS=NSC, MULT/200 otherwise

    NSS is the number of first stage units surveyed in the sub-sample within a
    second stage stratum; NSC is the same count for both sub-samples combined.
    Where they differ, both sub-samples are present and each carries half the
    weight. Dividing everything by 100 therefore doubles the estimated
    population exactly where the sub-samples differ, and does so silently: the
    ratios and rates barely move, so a labour force participation rate looks
    fine while every employment total is wrong.

    The READMEs for 2022 to 2024 also divide by NO_QTR, the number of quarters in
    which the stratum contributed a sample. That is applied when period="annual"
    and the field is present. Use period="quarter" for an estimate of one quarter
    from a July to June file.

    The READMEs for 2021 and 2023 give this weight for each half-yearly panel and
    say the calendar-year estimate is the simple average of the two panels'
    estimates. For those files estimate each panel and average the two.

    kind="full" is for data collected from January 2025. The redesigned survey
    has no sub-samples and no NSS, and the weight is MULT/100 for every record.

    The multiplier must be as stored in the file. A multiplier with a fractional
    part has already been divided by 100 and is refused.
    """
    if kind not in ("combined", "subsample", "full"):
        raise PLFSError("kind must be 'combined', 'subsample' or 'full'")
    if period not in ("annual", "quarter"):
        raise PLFSError("period must be 'annual' or 'quarter'")
    field = weight_field or _find_field(df, *WEIGHT_FIELDS)
    if field is None or field not in df.columns:
        raise PLFSError(
            f"{weight_field or ' or '.join(WEIGHT_FIELDS)} is not in the DataFrame, so "
            "no weighted estimate is possible. Include it in the fields you read."
        )

    df = df.copy()
    mult = pd.to_numeric(df[field], errors="coerce")
    if (mult.dropna() % 1 != 0).any():
        raise PLFSError(
            f"{field} has a fractional part, so it has been divided by 100 already. "
            "The rule below divides it by 100 itself; pass it as stored in the file."
        )

    nss_field = _find_field(df, SUBSAMPLE_FSU_FIELD)
    nsc_field = _find_field(df, COMBINED_FSU_FIELD)

    if kind == "full":
        if nss_field is not None:
            raise PLFSError(
                f"{nss_field} is in the data, so this file has sub-samples and dates "
                "from before January 2025. Use kind='combined' or kind='subsample'."
            )
        df["weight"] = mult / 100.0
        if not quiet:
            print(f"  full-sample weight: {field}/100", file=sys.stderr)
        return df

    if kind == "subsample":
        halved = pd.Series(False, index=df.index)
    else:
        if nss_field is None or nsc_field is None:
            absent = SUBSAMPLE_FSU_FIELD if nss_field is None else COMBINED_FSU_FIELD
            raise PLFSError(
                f"A combined estimate needs {SUBSAMPLE_FSU_FIELD} and "
                f"{COMBINED_FSU_FIELD} to decide between {field}/100 and {field}/200, "
                f"and {absent} is missing. Read it in. Data collected from January 2025 "
                f"has no {SUBSAMPLE_FSU_FIELD}: use kind='full' for that."
            )
        nss = pd.to_numeric(df[nss_field], errors="coerce")
        nsc = pd.to_numeric(df[nsc_field], errors="coerce")
        blank = int((nss.isna() | nsc.isna()).sum())
        if blank:
            raise PLFSError(f"{blank:,} records have no {nss_field} or {nsc_field}, so "
                            "the rule cannot be applied to them.")
        halved = nss.ne(nsc)
    df["weight"] = np.where(halved, mult / 200.0, mult / 100.0)

    note = ""
    if period == "annual":
        qtr_field = _find_field(df, QUARTERS_FIELD)
        if qtr_field is not None:
            quarters = pd.to_numeric(df[qtr_field], errors="coerce")
            if not quarters.between(1, 4).all():
                raise PLFSError(f"{qtr_field} should run from 1 to 4 and does not. "
                                "Check that the layout is from the same round.")
            df["weight"] = df["weight"] / quarters
            note = f", divided by {qtr_field}"
        else:
            note = (f". There is no {QUARTERS_FIELD} in the data; the READMEs for 2022 "
                    "to 2024 need it for an annual estimate")
    if not quiet:
        print(f"  {kind} weight: {field}/100 for {int((~halved).sum()):,} records, "
              f"{field}/200 for {int(halved.sum()):,} where NSS differs from NSC{note}",
              file=sys.stderr)
    return df


# ---------------------------------------------------------------------------
# Keys and merging
# ---------------------------------------------------------------------------

def _key_part(col: pd.Series, width: int) -> pd.Series:
    if pd.api.types.is_numeric_dtype(col):
        text = col.astype("Int64").astype("string")
    else:
        text = col.astype("string").str.strip()
    if (text.str.len() > width).any():
        raise PLFSError(f"{col.name} has values longer than the {width} bytes the "
                        "layout gives it.")
    return text.str.zfill(width).fillna("_" * width)


def build_key(df: pd.DataFrame, layout: pd.DataFrame, fields=None,
              name: str = "hhid") -> pd.DataFrame:
    """Build the household key by zero-padding each part to its layout length.

    Up to December 2024 MoSPI's common primary key is Quarter, FSU serial number,
    hamlet group or sub-block, second stage stratum and sample household number.
    From January 2025 it is KEY_FIELDS_2025. Concatenating
    them without padding to the declared field width collapses distinct
    households onto one key: FSU 1234 with household 5 and FSU 12345 with
    household nothing both read as "12345". The merge then succeeds and is wrong.

    A blank part is written as underscores, so it stays visible in the key.
    """
    fields = list(fields or KEY_FIELDS)
    widths = dict(zip(layout["name"], layout["length"]))
    missing = [f for f in fields if f not in df.columns]
    if missing:
        raise PLFSError(f"Key fields absent from the data: {missing}")

    parts = []
    for field in fields:
        width = int(widths.get(field, 0))
        if width < 1:
            raise PLFSError(f"No length for key field {field!r} in the layout.")
        parts.append(_key_part(df[field], width))
    out = df.copy()
    out[name] = parts[0]
    for part in parts[1:]:
        out[name] = out[name] + part
    return out


def merge_person_household(person: pd.DataFrame, household: pd.DataFrame,
                           on: str = "hhid", quiet: bool = False) -> pd.DataFrame:
    """Attach household fields to person records, and refuse a merge that inflates.

    A many-to-many merge on a key that is not unique in the household file
    multiplies rows and inflates every weighted total. This checks first.
    """
    dupes = int(household[on].duplicated().sum())
    if dupes:
        raise PLFSError(
            f"{dupes:,} duplicated {on} values in the household file, so the merge "
            "would multiply person records. Check the key fields and the visit or "
            "quarter selection before merging."
        )
    before = len(person)
    merged = person.merge(household, on=on, how="left", suffixes=("", "_hh"))
    if len(merged) != before:
        raise PLFSError(f"The merge changed the row count from {before:,} to {len(merged):,}.")
    unmatched = int(merged[household.columns.difference([on])[0]].isna().sum()) \
        if len(household.columns) > 1 else 0
    if unmatched and not quiet:
        print(f"  {unmatched:,} of {before:,} person records matched no household",
              file=sys.stderr)
    return merged


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("layout", help="MoSPI Data_Layout file (.csv or .xlsx)")
    p.add_argument("data", help="PLFS fixed-width text file, e.g. CHHV1.txt")
    p.add_argument("--block", default=None, help="Block of the schedule to read")
    p.add_argument("--fields", nargs="*", default=None, help="Field names to read")
    p.add_argument("--sheet", default=0, help="Sheet of the layout workbook, e.g. CHHV1")
    p.add_argument("--weight", choices=["combined", "subsample", "full", "none"],
                   default="combined",
                   help="combined or subsample up to December 2024, full from January 2025")
    p.add_argument("--period", choices=["annual", "quarter"], default="annual")
    p.add_argument("--out", default=None, help="Write the result to this CSV")
    a = p.parse_args(argv)

    try:
        layout = read_layout(a.layout, sheet=a.sheet)
        print(f"  layout: {len(layout)} fields, {layout['end'].max()} bytes", file=sys.stderr)
        df = read_fixed_width(a.data, layout, block=a.block, columns=a.fields)
        if a.weight != "none":
            df = apply_weight(df, kind=a.weight, period=a.period)
    except PLFSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if "weight" in df.columns:
        print(f"  sum of weights: {df['weight'].sum():,.0f}", file=sys.stderr)
    if a.out:
        df.to_csv(a.out, index=False)
        print(f"  written to {a.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
