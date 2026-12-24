# PLFS, India

Starter code in Stata, R and Python for the Periodic Labour Force Survey
unit-level data published by MoSPI.

This folder does not contain data and cannot. You register at
[microdata.gov.in](https://microdata.gov.in/) and download your own copy.

## What you are dealing with

PLFS arrives as plain text with no delimiters, no header and no column names,
alongside a layout spreadsheet that gives every field's block, name and byte
position. The survey was redesigned in January 2025, so the first thing to know
is which design your file has.

| Release | Household file | Person file | Multiplier | Weight rule in its README |
|---|---|---|---|---|
| January to December 2021 | `CHHV1.txt`, 101,373 | `CPerV1.txt`, 421,142 | `MLTS` | 100 or 200, for each half-yearly panel |
| January to December 2022 | `CHHV1.txt`, 102,030 | `CPerV1.txt`, 424,926 | `MULT` | 100 or 200, and `NO_QTR` |
| January to December 2023 | `CHHV1.txt`, 101,430 | `CPerV1.txt`, 416,332 | `MULT` | 100 or 200, and `NO_QTR`, for each half-yearly panel |
| July 2023 to June 2024 | `HHV1.txt`, 101,920 | `PERV1.txt`, 418,159 | `MULT` | 100 or 200, and `NO_QTR` for the year |
| January to December 2024 | `CHHV1`, 101,957 | `CPERV1`, 415,549 | `MULT` | 100 or 200, and `NO_QTR` |
| January to December 2025 | `CHHV1.txt`, 270,472 | `CPERV1.txt`, 1,148,634 | `MULT` | 100 for every record |
| April to December 2025, monthly | `MHH_04_12_2025.txt`, 804,145 | `MPER_04_12_2025.txt`, 3,394,123 | `MULT` | 100 for every record |
| April to December 2025, quarterly | `MHH_Q2_Q4_2025.txt`, 401,928 | `MPER_Q2_Q4_2025.txt`, 1,696,741 | `MULT` | 100 for every record |

The figures are record counts. The annual files hold first visits; the July to
June release also has separate revisit files. MoSPI reissues releases: the 2022
README read for an earlier version of this page gave 101,934 and 424,521
records, a multiplier called `MLTS` and no `NO_QTR`. Use the README that came
with your copy.

Nothing in the text file tells
you where a column begins. Everything in this folder is therefore driven by the
layout you downloaded with your data, because byte positions change between
rounds and code that hardcodes them reads the wrong bytes a year later without
complaining.

## The weight, up to December 2024

MoSPI's README for January to December 2024 says:

> For generating combined estimate for the Calendar Year (taking both the
> subsamples together), weights may be applied as follows:
>      Final weight = MULT /(NO_QTR*100) if NSS=NSC
>                   = MULT /(NO_QTR*200) otherwise.

`NSS` is the number of first stage units surveyed in the sub-sample within a
second stage stratum, and `NSC` is the same count for both sub-samples combined.
Where they differ, both interpenetrating sub-samples are present in that second
stage stratum and each record carries half the weight. Dividing everything by
100 therefore inflates the estimated population wherever they differ, and does
it silently, because ratios are almost unaffected. A labour force participation
rate computed the wrong way looks entirely normal while every employment level,
every count of workers, every total is too large. On the synthetic fixture here,
where half the second stage strata have `NSS` different from `NSC`, the naive
rule inflates the population by a factor of 1.34.

`NO_QTR` is the number of quarters, from 1 to 4, in which the stratum
contributed a sample. `apply_weight` divides by it when the file has it and the
estimate is annual. For one quarter of a July to June file pass
`period="quarter"`.

The READMEs for 2021 and 2023 give the rule for each half-yearly panel, and add
that the "simple average of the estimates of the two panels" is the estimate for
the calendar year. For those two files, estimate each panel and average them.

`apply_weight(df, kind="combined")` implements the rule and refuses to run when
`NSS` or `NSC` is absent.

## The weight, from January 2025

The redesigned survey has "no provision for independent sub-samples", in the
words of MoSPI's note on the changes, so the files have no `NSS` and there is
nothing to choose between. The 2025 README says:

> Since the weight (MULT) is calculated at two places of decimal, the final
> weight will be: Final Weight = MULT /100

Use `apply_weight(df, kind="full")`. It refuses a file that has `NSS`, and the
combined rule refuses a file that does not, so neither can be applied to the
wrong design.

## The division by 100 is the implied decimal

The multiplier is ten bytes holding a number with two implied decimal places, so
`0000123456` means 1234.56. The division by 100 in every rule above is what
restores the decimals. The loaders therefore leave the multiplier as stored,
whatever the layout's decimals column says, and `apply_weight` refuses one that
has a fractional part already.

Versions of this folder before 24 December 2026 divided it twice, once on
reading and once in the rule, when the layout declared two decimals as this page
then advised. Every weighted total came out a hundred times too small. Rates and
means were not affected. If you used an earlier copy for totals, run them again.

Any other field with a declared number of decimal places is scaled on reading.

## Text fields

Some fields hold letters: the quarter is `Q1` to `Q8`, the visit `V1`, the panel
`P1`. A field with any non-numeric entry is kept as text and everything else is
made numeric. The earlier version made every field numeric, which emptied the
quarter without an error and left it out of the household key.

## The key, and why padding matters

Up to December 2024 MoSPI gives the common primary key for the calendar-year
files as:

> Quarter =11(2) (i.e., offset 8th byte, length 2 bytes)
> FSU Serial No. = 32(5)
> Hamlet group/sub-block no. = 37(1)
> Second Stage Stratum No. = 38(1)
> Sample Household No. = 39(2)

The parenthetical for Quarter does not agree with the `11(2)` notation used for
the rest; take positions from the layout file.

From January 2025 the key is month, visit, sector, FSU, second stage stratum and
sample household number, with no hamlet group. Under the names in MoSPI's own
layout that is `month visit sec mfsu sss ssu`, which the Python and R loaders
hold as `KEY_FIELDS_2025` and `PLFS_KEY_FIELDS_2025`.

Build the key by zero-padding each part to its declared width. Concatenating the
parts unpadded collapses distinct households onto one key: FSU 1234 with
household 5 and FSU 12345 with household nothing both become `12345`. The merge
then succeeds and is wrong. `build_key` pads from the layout, and
`merge_person_household` refuses to merge when the household key is not unique,
because a merge that multiplies rows inflates every weighted total.

## The design

**From January 2025**, from MoSPI's note *PLFS: Changes in 2025* and its press
note on the 2025 annual report:

- Each selected household is visited four times in four consecutive months, in
  rural and urban areas alike. Three quarters of the sample is common to one
  month and the next, and half to one quarter and the next.
- The district is the basic stratum for most areas.
- First stage units are drawn by simple random sampling without replacement,
  with no independent sub-samples.
- 22,692 first stage units are planned a year, 12,504 rural and 10,188 urban,
  with 12 households in each. The 2025 annual file covers 22,594 units, 2,70,472
  households and 11,48,634 persons.
- The survey year is January to December. There are monthly bulletins from April
  2025, and quarterly estimates cover rural areas as well as urban.
- MoSPI cautions that estimates from 2025 may not be strictly comparable with
  those of earlier years.

**Up to December 2024**, from the note on sample design and estimation procedure:

- **Urban was a rotational panel.** Each selected household was visited four
  times in consecutive quarters, giving 75 percent matching between them.
- **Rural had no revisit.** A quarter of the annual allocation was covered each
  quarter, in interpenetrating sub-samples.
- **Quarterly estimates were urban and CWS.** Annual estimates covered both
  sectors in usual status and CWS.
- **Strata.** Urban strata were formed within each NSS region by town size class
  per Census 2011: stratum 1 is towns under 50,000, stratum 2 is 50,000 to under
  3 lakh, stratum 3 is 3 lakh to under 15 lakh, and strata 4 upward are one per
  city of 15 lakh or more. The rural areas of each NSS region form a rural
  stratum, with a special stratum in rural Nagaland for villages that are
  difficult to access. Rural sub-strata are formed by population.
- **Second stage strata** were formed by the number of household members with
  general education of secondary standard or above: three in rural, four in
  urban. Households were then selected within each by simple random sampling
  without replacement.
- **Size.** 12,800 first stage units a year at the all-India level, with 8
  households in each.

For design-based standard errors from a 2025 file, MoSPI's README says to use
the `ZST`, `NSC`, `Caph` and `smallh` fields. For earlier files the usual
approximation is the FSU as the primary sampling unit and state by sector by
stratum by sub-stratum as the strata. Treat a generic `svyset` as an
approximation in both cases: the published figures come from the estimator set
out in MoSPI's own note.

## Quick start

Stata:

```stata
do load_plfs.do
plfs_load, layout("layout.csv") data("CHHV1.txt") block(household)
plfs_weight, kind(combined)      // kind(full) from January 2025
plfs_key
```

R:

```r
source("load_plfs.R")
layout <- read_layout("layout.csv")
hh <- read_fixed_width("CHHV1.txt", layout, block = "household")
hh <- build_key(apply_weight(hh, "combined"), layout)

# January 2025 onward
hh <- build_key(apply_weight(hh, "full"), layout, fields = PLFS_KEY_FIELDS_2025)
```

Python:

```python
from load_plfs import read_layout, read_fixed_width, apply_weight, build_key
layout = read_layout("layout.csv")
hh = build_key(apply_weight(read_fixed_width("CHHV1.txt", layout, block="household")), layout)

# January 2025 onward, straight from MoSPI's workbook
from load_plfs import KEY_FIELDS_2025
layout = read_layout("Data_LayoutPLFS_2025.xlsx", sheet="CHHV1")
hh = apply_weight(read_fixed_width("CHHV1.txt", layout), kind="full")
hh = build_key(hh, layout, fields=KEY_FIELDS_2025)
```

Or from the shell:

```
python load_plfs.py layout.csv CHHV1.txt --block household --out households.csv
python load_plfs.py Data_LayoutPLFS_2025.xlsx CHHV1.txt --sheet CHHV1 --weight full
```

## Preparing the layout

The loaders want a CSV with columns `block`, `name`, `start`, `length`,
`decimals` and `label`. The Python loader also reads the workbook itself.

The 2025 layout has a `Field_Name` column and separate start and end positions,
and the Python and R loaders accept its headings as they are. The layouts for
2022 and 2024 describe each field under "Full Name" and give short names only
for a few, in the Remarks column. Add a `name` column to those and fill in at
least the key fields, `NSS`, `NSC`, `MULT` and `NO_QTR`. MoSPI's Block column is
the block of the questionnaire, so leave `block` out when a sheet describes a
single file. Header wording varies between rounds, so several
spellings are accepted for each: `start` also matches "Byte Position",
"Position (From)" and "From"; `length` also matches "Size" and "Bytes";
`decimals` also matches "No. of Decimals" and "Decimal Places".

`read_layout` refuses a layout with overlapping fields, since two columns cannot
occupy one byte and the usual cause is a shifted row that makes every field
after it read the wrong bytes. It also refuses positions below 1, which is what
a layout looks like after someone has helpfully converted it to 0-indexing. Gaps
are reported but allowed, because MoSPI layouts do leave filler bytes.

## Files here

| File | What it is |
|---|---|
| `load_plfs.do` | Stata: `plfs_makedict`, `plfs_load`, `plfs_weight`, `plfs_key`, `plfs_merge` |
| `load_plfs.R` | R equivalents, built on `readr::read_fwf` |
| `load_plfs.py` | Python equivalents, usable as a library or from the shell |
| `make_fixture.py` | Builds synthetic layouts and fixed-width files in both designs for testing |
| `test_load_plfs.py` | 38 checks against those fixtures |
| `test_load_plfs.R` | The same 38 checks in R |

## Testing

No real data is needed, and none was used: the loaders have been checked against
MoSPI's published layouts and READMEs and not against a real file. The first
fixture carries the design up to December 2024: 1-indexed inclusive positions,
implied decimals on the multiplier, a quarter stored as text, `NSS` and `NSC`
that agree in some second stage strata and differ in others, and a five-part key
whose parts need padding. The second has the 2025 design, with the headings and
byte positions of MoSPI's 2025 layout. Every value comes from a seeded
generator and none of it is data about anybody.

```
python make_fixture.py --outdir fixtures
python test_load_plfs.py     # 38 checks
Rscript test_load_plfs.R     # the same 38
```

Both suites were run on 24 December 2026 and both pass, and they return identical
numbers from the first fixture: 240 households, 1,099 persons, mean `MLTS` of
121,771.5 as stored, and a correct sum of weights of 219,044.5 against the naive
rule's 292,251.7.

Household size is written into one file and the members into another, so the
last check passes only if the byte positions, the zero padding and the merge
are all correct.

Stata has no free runtime, so `load_plfs.do` is the one file here that has not
been executed. The fixture check at the bottom of it takes about a minute and
names the number to look for.

## Sources

- File names, record counts, field names, weight rules and primary keys: the
  README and data layout under Downloads on each release's page at
  microdata.gov.in, read on 24 December 2026:
  [2021](https://microdata.gov.in/NADA/index.php/catalog/209),
  [2022](https://microdata.gov.in/NADA/index.php/catalog/211),
  [2023](https://microdata.gov.in/NADA/index.php/catalog/208),
  [July 2023 to June 2024](https://microdata.gov.in/NADA/index.php/catalog/213),
  [2024](https://microdata.gov.in/NADA/index.php/catalog/254),
  [2025](https://microdata.gov.in/NADA/index.php/catalog/284),
  [2025 monthly](https://microdata.gov.in/NADA/index.php/catalog/291) and
  [2025 quarterly](https://microdata.gov.in/NADA/index.php/catalog/292).
- The 2025 design: [*PLFS: Changes in 2025*](https://www.mospi.gov.in/sites/default/files/publication_reports/PLFS_changes_in_2025_Final.pdf)
  and the [press note on the 2025 annual report](https://www.mospi.gov.in/uploads/latestReleases/latest_release_1774607827733_3e8964a9-268b-4cc9-ad65-cfc8a9e32f08_Press_note_AR_PLFS_2025_23032025_V2.1_26032026_final.pdf),
  26 March 2026, read on 24 December 2026.
- The design up to December 2024: *Note on Sample Design and Estimation
  Procedure*, MoSPI, read on 8 September 2026.

Where this page and the documents shipped with your round disagree, your round
is right.
