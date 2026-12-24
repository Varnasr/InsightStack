"""
Build two small synthetic PLFS-shaped fixtures, each a layout and two fixed-width
text files, one household and one person.

The first has the sub-sample design used up to December 2024. The second has the
design used from January 2025, at the byte positions MoSPI's 2025 layout gives
and under the column headings that layout uses.

MoSPI's terms do not allow the unit-level data to be passed on, and the real
files run to hundreds of thousands of records besides. These fixtures carry the
structure that matters and nothing else: 1-indexed inclusive byte positions,
implied decimal places on the multiplier, NSS and NSC that agree for some second
stage strata and differ for others, and a five-part household key whose parts
need zero padding, and a quarter stored as Q1 to Q4. Every value comes from a seeded generator and none of it is
data about anybody.

    python make_fixture.py --outdir fixtures
"""

from __future__ import annotations

import argparse
import csv
import os

import numpy as np

SEED = 20260908

# (block, name, length, decimals, label). Positions are derived, so the fixture
# cannot drift out of step with itself.
HOUSEHOLD_FIELDS = [
    ("household", "Quarter", 2, 0, "Quarter of the calendar year, Q1 to Q4"),
    ("household", "State", 2, 0, "State code"),
    ("household", "Sector", 1, 0, "1 rural, 2 urban"),
    ("household", "Stratum", 2, 0, "Stratum"),
    ("household", "Sub_Stratum", 2, 0, "Sub-stratum, rural only"),
    ("household", "Sub_Sample", 1, 0, "Sub-sample code"),
    ("household", "FSU_Serial_No", 5, 0, "First stage unit serial number"),
    ("household", "Hamlet_Group_Sub_Block_No", 1, 0, "Hamlet group or sub-block"),
    ("household", "Second_Stage_Stratum_No", 1, 0, "Second stage stratum"),
    ("household", "Sample_Household_No", 2, 0, "Sample household number"),
    ("household", "Household_Size", 2, 0, "Number of members"),
    ("household", "NSS", 3, 0, "FSUs surveyed in the sub-sample within the SSS"),
    ("household", "NSC", 3, 0, "FSUs surveyed in combined sub-samples within the SSS"),
    ("household", "MLTS", 10, 2, "Multiplier at second stage stratum level"),
]

PERSON_FIELDS = [
    ("person", "Quarter", 2, 0, "Quarter of the calendar year, Q1 to Q4"),
    ("person", "FSU_Serial_No", 5, 0, "First stage unit serial number"),
    ("person", "Hamlet_Group_Sub_Block_No", 1, 0, "Hamlet group or sub-block"),
    ("person", "Second_Stage_Stratum_No", 1, 0, "Second stage stratum"),
    ("person", "Sample_Household_No", 2, 0, "Sample household number"),
    ("person", "Person_Serial_No", 2, 0, "Person serial number in the household"),
    ("person", "Age", 3, 0, "Age in completed years"),
    ("person", "Sex", 1, 0, "1 male, 2 female, 3 transgender"),
    ("person", "Education", 2, 0, "General education level"),
    ("person", "Status_Code_UPS", 2, 0, "Usual principal status activity code"),
]


def _layout_rows():
    rows, pos = [], {}
    for block, fields in (("household", HOUSEHOLD_FIELDS), ("person", PERSON_FIELDS)):
        start = 1
        for blk, name, length, decimals, label in fields:
            rows.append({"block": blk, "name": name, "start": start,
                         "length": length, "decimals": decimals, "label": label})
            start += length
        pos[block] = start - 1
    return rows, pos


def _fmt(value, width: int) -> str:
    text = value if isinstance(value, str) else str(int(value))
    if len(text) > width:
        raise ValueError(f"{value} does not fit in {width} bytes")
    return text.zfill(width)


# The 2025 annual files, first visit. (full name, start, length, MoSPI's
# Field_Name), copied from the CHHV1 and CPERV1 sheets of the 2025 layout. Only
# the fields the loader needs are here, so the bytes between them are blank.
HOUSEHOLD_2025 = [
    ("Quarter", 9, 2, "qtr"), ("Month", 11, 2, "month"), ("Visit", 13, 2, "visit"),
    ("Sector", 15, 1, "sec"), ("State/Ut Code", 16, 2, "st"), ("Stratum", 27, 3, "strm"),
    ("FSU", 37, 5, "mfsu"), ("Second Stage Stratum No.", 42, 1, "sss"),
    ("Sample Household Number", 43, 2, "ssu"), ("Household Size", 50, 2, "hh_size"),
    ("Ns count (# of FSUs surveyed) for sector x stratum x group x substratum",
     185, 3, "nsc"),
    ("Multiplier", 188, 10, "mult"), ("Panel code", 217, 2, "panel"),
]
PERSON_2025 = [
    ("Quarter", 9, 2, "qtr"), ("Month", 11, 2, "month"), ("Visit", 13, 2, "visit"),
    ("Sector", 15, 1, "sec"), ("State/Ut Code", 16, 2, "st"), ("FSU", 37, 5, "mfsu"),
    ("Second Stage Stratum No.", 42, 1, "sss"), ("Sample Household Number", 43, 2, "ssu"),
    ("Person Serial No.", 45, 2, "srl"), ("Sex", 48, 1, "sex"), ("Age", 49, 3, "age"),
    ("Ns count (# of FSUs surveyed) for sector x stratum x group x substratum",
     338, 3, "nsc"),
    ("Multiplier", 341, 10, "mult"), ("Panel code", 370, 2, "panel"),
]


def _line(record: dict, fields) -> str:
    end = max(start + length for _n, start, length, _f in fields) - 1
    line = [" "] * end
    for _name, start, length, field in fields:
        line[start - 1:start - 1 + length] = _fmt(record[field], length)
    return "".join(line)


def build_2025(outdir: str) -> list[str]:
    os.makedirs(outdir, exist_ok=True)
    rng = np.random.default_rng(SEED + 2025)
    households, people = [], []
    for f in range(48):
        month = (f % 12) + 1
        base = {"qtr": f"Q{(month - 1) // 3 + 1}", "month": month, "visit": "V1",
                "sec": (f % 2) + 1, "st": int(rng.integers(1, 38)),
                "strm": int(rng.integers(1, 7)), "mfsu": 20000 + f * 11,
                "nsc": int(rng.integers(2, 12)), "panel": "P1"}
        for h in range(12):
            size = int(rng.integers(1, 9))
            hh = dict(base, sss=(h % 3) + 1, ssu=(h // 3) + 1, hh_size=size,
                      mult=int(rng.normal(9000000, 1500000)))
            households.append(hh)
            for m in range(size):
                people.append(dict(hh, srl=m + 1, sex=int(rng.integers(1, 3)),
                                   age=int(rng.integers(0, 90))))

    written = []
    for sheet, records, fields in (("CHHV1", households, HOUSEHOLD_2025),
                                   ("CPERV1", people, PERSON_2025)):
        layout_path = os.path.join(outdir, f"layout_2025_{sheet}.csv")
        with open(layout_path, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["Srl", "Full Name", "Block", "Item /Col.", "Field Length",
                        "Byte Position (Start)", "Byte Position (End)", "Field_Name",
                        "Remarks"])
            for i, (name, start, length, field) in enumerate(fields, 1):
                w.writerow([i, name, "", "", length, start, start + length - 1, field, ""])
        data_path = os.path.join(outdir, f"{sheet}_2025.txt")
        with open(data_path, "w") as fh:
            fh.writelines(_line(rec, fields) + "\n" for rec in records)
        written += [layout_path, data_path]
    return written


def build(outdir: str) -> list[str]:
    os.makedirs(outdir, exist_ok=True)
    rng = np.random.default_rng(SEED)
    rows, _ = _layout_rows()

    layout_path = os.path.join(outdir, "layout.csv")
    with open(layout_path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["block", "name", "start", "length",
                                           "decimals", "label"])
        w.writeheader()
        w.writerows(rows)

    n_fsu, hh_per_fsu = 60, 4
    households, people = [], []
    for f in range(n_fsu):
        fsu = 10000 + f * 7
        sector = 1 if f % 2 == 0 else 2
        sss = (f % 3) + 1
        # In half the second stage strata both sub-samples are present, so
        # NSS differs from NSC and the combined weight is MLTS/200.
        nsc = 8 if f % 2 == 0 else 4
        nss = 4 if f % 2 == 0 else 4
        for h in range(hh_per_fsu):
            size = int(rng.integers(1, 9))
            households.append({
                "Quarter": f"Q{(f % 4) + 1}", "State": int(rng.integers(1, 36)),
                "Sector": sector, "Stratum": int(rng.integers(1, 7)),
                "Sub_Stratum": int(rng.integers(1, 9)) if sector == 1 else 0,
                "Sub_Sample": (f % 2) + 1, "FSU_Serial_No": fsu,
                "Hamlet_Group_Sub_Block_No": 0, "Second_Stage_Stratum_No": sss,
                "Sample_Household_No": h + 1, "Household_Size": size,
                "NSS": nss, "NSC": nsc,
                # Stored with two implied decimal places.
                "MLTS": int(rng.normal(120000, 25000)),
            })
            for m in range(size):
                people.append({
                    "Quarter": f"Q{(f % 4) + 1}", "FSU_Serial_No": fsu,
                    "Hamlet_Group_Sub_Block_No": 0, "Second_Stage_Stratum_No": sss,
                    "Sample_Household_No": h + 1, "Person_Serial_No": m + 1,
                    "Age": int(rng.integers(0, 90)), "Sex": int(rng.integers(1, 3)),
                    "Education": int(rng.integers(1, 13)),
                    "Status_Code_UPS": int(rng.choice([11, 21, 31, 41, 51, 81, 91, 92])),
                })

    written = [layout_path]
    for block, records, fields in (("household", households, HOUSEHOLD_FIELDS),
                                   ("person", people, PERSON_FIELDS)):
        path = os.path.join(outdir, f"C{'HH' if block == 'household' else 'Per'}V1.txt")
        with open(path, "w") as fh:
            for rec in records:
                fh.write("".join(_fmt(rec[name], length)
                                 for _b, name, length, _d, _l in fields) + "\n")
        written.append(path)
    return written


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--outdir", default="fixtures")
    out = p.parse_args().outdir
    for path in build(out) + build_2025(out):
        print(f"wrote {path}")
