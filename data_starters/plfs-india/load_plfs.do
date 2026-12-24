*! load_plfs.do  Starter routines for PLFS unit-level data
*! Part of InsightStack / data_starters. MIT licensed.
* ---------------------------------------------------------------------------
* Read PLFS unit-level data: fixed-width text, driven by the round's own layout.
*
* PLFS arrives from MoSPI's microdata portal as plain text with no delimiters,
* no header and no column names, plus a separate layout spreadsheet giving each
* field's block, name, byte position and length. Nothing in the text file tells
* you where a column starts, so everything here is driven by the layout you
* downloaded with your data. Positions change between rounds, and a do-file that
* hardcodes them quietly reads the wrong bytes a year later.
*
*   do load_plfs.do
*   plfs_load, layout("layout.csv") data("CHHV1.txt") block(household)
*   plfs_weight, kind(combined)
*   plfs_key
*
* The layout must be a CSV with columns: block, name, start, length, decimals.
* Export MoSPI's Data_Layout xlsx to CSV and rename the columns to match; the
* README explains which of MoSPI's headings map to which.
*
* MoSPI's own 2025 headings need the same renaming: Field_Name becomes name and
* "Byte Position (Start)" becomes start.
*
* Variable names are lowercased and passed through strtoname(), so
* FSU_Serial_No becomes fsu_serial_no.
*
* No data ships with this file. Register at microdata.gov.in and download the
* round you want; see README.md.
* ---------------------------------------------------------------------------

version 13
capture program drop plfs_makedict
capture program drop plfs_load
capture program drop plfs_weight
capture program drop plfs_key
capture program drop plfs_merge

* ---------------------------------------------------------------------------
* Write an infix dictionary from the layout, and remember each field's width
* and decimal places in global macros for the routines that follow.
*
* MoSPI positions are 1-indexed and inclusive, which is exactly what infix
* expects, so no conversion is needed here. That is not true in every language:
* the Python version has to subtract one.
* ---------------------------------------------------------------------------
program define plfs_makedict, rclass
    syntax , Layout(string) Data(string) [Block(string) Dict(string)]
    if "`dict'" == "" local dict "plfs_dict.dct"

    preserve
    import delimited "`layout'", varnames(1) clear stringcols(_all)
    foreach need in block name start length {
        capture confirm variable `need'
        if _rc {
            display as error "The layout needs a '`need'' column. Rename your MoSPI"
            display as error "layout export's columns to: block name start length decimals"
            restore
            exit 111
        }
    }
    capture confirm variable decimals
    if _rc quietly generate decimals = "0"

    if "`block'" != "" quietly keep if lower(block) == lower("`block'")
    quietly destring start length decimals, replace force
    quietly drop if missing(start) | missing(length)
    quietly sort start
    if _N == 0 {
        display as error "No fields left in the layout for block '`block''."
        restore
        exit 111
    }

    * Overlapping fields mean a shifted row, and every field after it reads the
    * wrong bytes. Refuse rather than produce plausible nonsense.
    quietly generate long endpos = start + length - 1
    quietly generate long prevend = endpos[_n-1]
    quietly count if _n > 1 & start <= prevend
    if r(N) > 0 {
        display as error "`r(N)' overlapping field(s) in the layout. Two columns cannot"
        display as error "occupy one byte; check for a shifted row."
        restore
        exit 459
    }
    quietly count if start < 1
    if r(N) > 0 {
        display as error "Positions must be 1-indexed; `r(N)' field(s) start below 1."
        restore
        exit 459
    }

    local nfields = _N
    local reclen = endpos[`nfields']
    tempname fh
    file open `fh' using "`dict'", write replace text
    file write `fh' `"infix dictionary using "`data'" {"' _n
    forvalues i = 1/`nfields' {
        local nm = strtoname(lower(name[`i']))
        local s  = start[`i']
        local e  = endpos[`i']
        local d  = decimals[`i']
        local w  = length[`i']
        * Every field is read as text and made numeric afterwards where it can be.
        * Reading Q1 or V1 as a number gives a missing value and no error.
        file write `fh' "    str`w' `nm' `s'-`e'" _n
        global PLFS_W_`nm'   = `w'
        global PLFS_DEC_`nm' = `d'
        local names "`names' `nm'"
    }
    file write `fh' "}" _n
    file close `fh'
    restore

    display as text "  dictionary: `nfields' fields, `reclen' bytes -> `dict'"
    return local dict    "`dict'"
    return local names   "`names'"
    return local reclen  "`reclen'"
end

* ---------------------------------------------------------------------------
* Read a PLFS text file, make each field numeric where that loses nothing, and
* apply any decimal places the layout declares.
*
* A field with any non-numeric entry, such as the quarter (Q1 to Q4), stays text.
*
* The multiplier, mlts or mult, is always left as stored. It has two implied
* decimal places, and the division by 100 in MoSPI's weight rule is what
* restores them. Scaling it here as well would divide it by 100 twice and make
* every population total a hundred times too small.
* ---------------------------------------------------------------------------
program define plfs_load
    syntax , Layout(string) Data(string) [Block(string) Dict(string) NODECimals]
    plfs_makedict, layout("`layout'") data("`data'") block("`block'") dict("`dict'")
    local dictfile "`r(dict)'"
    local names    "`r(names)'"

    infix using "`dictfile'", clear
    foreach v of local names {
        quietly replace `v' = trim(`v')
    }
    quietly destring `names', replace

    if "`nodecimals'" == "" {
        foreach v of local names {
            local d = "${PLFS_DEC_`v'}"
            if inlist("`v'", "mlts", "mult") {
                display as text "  `v': left as stored; plfs_weight divides it by 100"
                continue
            }
            if "`d'" != "" & "`d'" != "0" & "`d'" != "." {
                quietly replace `v' = `v' / (10^`d')
                display as text "  `v': `d' implied decimal place(s)"
            }
        }
    }
    display as text "  observations: " %12.0fc `=_N'
end

* ---------------------------------------------------------------------------
* Add the final weight, following the rule MoSPI gives for the round.
*
* kind(combined) and kind(subsample) are for data collected up to December 2024,
* when the sample was drawn as two interpenetrating sub-samples:
*
*     sub-sample estimate:  mult/100
*     combined estimate:    mult/100 if nss==nsc, mult/200 otherwise
*
* nss is the number of first stage units surveyed in the sub-sample within a
* second stage stratum; nsc is the same count for both sub-samples combined.
* Where they differ, both sub-samples are present and each carries half the
* weight. Dividing everything by 100 doubles the estimated population exactly
* where the sub-samples differ, and does so silently: rates barely move, so a
* participation rate looks fine while every employment total is wrong.
*
* The READMEs for 2022 to 2024 also divide by no_qtr, the number of quarters in
* which the stratum contributed a sample. That is applied when period(annual)
* and the variable is present. Use period(quarter) for one quarter from a July
* to June file.
*
* The READMEs for 2021 and 2023 give this weight for each half-yearly panel and
* say the calendar-year estimate is the simple average of the two panels'
* estimates. For those files estimate each panel and average the two.
*
* kind(full) is for data collected from January 2025. The redesigned survey has
* no sub-samples and no nss, and the weight is mult/100 for every record.
* ---------------------------------------------------------------------------
program define plfs_weight
    syntax , [Kind(string) Weightvar(string) Period(string)]
    if "`kind'" == "" local kind "combined"
    if "`period'" == "" local period "annual"
    if !inlist("`kind'", "combined", "subsample", "full") {
        display as error "kind() must be combined, subsample or full"
        exit 198
    }
    if !inlist("`period'", "annual", "quarter") {
        display as error "period() must be annual or quarter"
        exit 198
    }
    if "`weightvar'" == "" {
        foreach v in mult mlts {
            capture confirm variable `v', exact
            if !_rc local weightvar "`v'"
        }
    }
    capture confirm numeric variable `weightvar'
    if _rc | "`weightvar'" == "" {
        display as error "No multiplier (mlts or mult) in the data, so no weighted"
        display as error "estimate is possible. Include it in the fields you read."
        exit 111
    }
    quietly count if !missing(`weightvar') & `weightvar' != floor(`weightvar')
    if r(N) > 0 {
        display as error "`weightvar' has a fractional part, so it has been divided by 100"
        display as error "already. This rule divides it by 100; pass it as stored."
        exit 459
    }
    capture confirm variable nss, exact
    local has_nss = !_rc
    capture confirm variable nsc, exact
    local has_nsc = !_rc

    if "`kind'" == "full" {
        if `has_nss' {
            display as error "nss is in the data, so this file has sub-samples and dates from"
            display as error "before January 2025. Use kind(combined) or kind(subsample)."
            exit 459
        }
        quietly generate double weight = `weightvar' / 100
        display as text "  full-sample weight: `weightvar'/100"
    }
    else if "`kind'" == "subsample" {
        quietly generate double weight = `weightvar' / 100
        display as text "  sub-sample weight: `weightvar'/100"
    }
    else {
        if !`has_nss' | !`has_nsc' {
            display as error "A combined estimate needs nss and nsc to choose between"
            display as error "`weightvar'/100 and `weightvar'/200. Read both in. Data collected"
            display as error "from January 2025 has no nss: use kind(full) for that."
            exit 111
        }
        quietly count if missing(nss, nsc)
        if r(N) > 0 {
            display as error "`r(N)' record(s) have no nss or nsc, so the rule cannot be applied."
            exit 459
        }
        quietly generate double weight = cond(nss != nsc, `weightvar'/200, `weightvar'/100)
        quietly count if nss != nsc
        local halved = r(N)
        display as text "  combined weight: `weightvar'/100 for " %9.0fc `=_N - `halved'' ///
            " records, `weightvar'/200 for " %9.0fc `halved' " where nss differs from nsc"
    }

    if "`kind'" != "full" & "`period'" == "annual" {
        capture confirm variable no_qtr, exact
        if _rc {
            display as text "  no no_qtr in the data; the READMEs for 2022 to 2024 need it for"
            display as text "  an annual estimate"
        }
        else {
            quietly count if !inrange(no_qtr, 1, 4)
            if r(N) > 0 {
                display as error "no_qtr should run from 1 to 4 and does not. Check that the"
                display as error "layout is from the same round."
                exit 459
            }
            quietly replace weight = weight / no_qtr
            display as text "  divided by no_qtr"
        }
    }
    label variable weight "PLFS final weight (`kind')"
    quietly summarize weight
    display as text "  sum of weights: " %14.0fc r(sum)
end

* ---------------------------------------------------------------------------
* Build the household key, zero-padding each part to its layout width.
*
* Up to December 2024 MoSPI's common primary key is quarter, FSU serial number,
* hamlet group or sub-block, second stage stratum and sample household number.
* From January 2025, with the names in MoSPI's own layout, use
* fields(month visit sec mfsu sss ssu). Concatenating
* them without padding collapses distinct households onto one key: FSU 1234
* with household 5 and FSU 12345 with household nothing both read as "12345".
* The merge then succeeds and is wrong.
*
* A blank part is written as underscores, so it stays visible in the key.
* Widths come from the globals plfs_makedict set while reading the layout.
* ---------------------------------------------------------------------------
program define plfs_key
    syntax , [Fields(string) Name(string)]
    if "`fields'" == "" ///
        local fields "quarter fsu_serial_no hamlet_group_sub_block_no second_stage_stratum_no sample_household_no"
    if "`name'" == "" local name "hhid"

    tempvar part
    quietly generate str `name' = ""
    foreach f of local fields {
        capture confirm variable `f'
        if _rc {
            display as error "Key field `f' is not in the data."
            exit 111
        }
        local w = "${PLFS_W_`f'}"
        if "`w'" == "" | "`w'" == "." {
            display as error "No width recorded for `f'. Run plfs_load first so the"
            display as error "layout widths are read."
            exit 198
        }
        capture confirm string variable `f'
        if _rc quietly generate str `part' = string(`f', "%0`w'.0f") if !missing(`f')
        else   quietly generate str `part' = substr("0" * `w', 1, `w' - length(`f')) + `f' if `f' != ""
        quietly replace `part' = "_" * `w' if `part' == ""
        quietly count if length(`part') > `w'
        if r(N) > 0 {
            display as error "`f' has values longer than the `w' bytes the layout gives it."
            exit 459
        }
        quietly replace `name' = `name' + `part'
        drop `part'
    }
    label variable `name' "Household key, zero-padded to the layout widths"

    quietly duplicates report `name'
    display as text "  `name': " %9.0fc `=_N' " records"
end

* ---------------------------------------------------------------------------
* Merge household fields onto person records, refusing a merge that inflates.
*
* A merge on a key that is not unique in the household file multiplies rows and
* inflates every weighted total.
* ---------------------------------------------------------------------------
program define plfs_merge
    syntax , Using(string) [Key(string)]
    if "`key'" == "" local key "hhid"
    local before = _N
    merge m:1 `key' using "`using'", generate(_plfs_merge)
    quietly count if _plfs_merge == 2
    local hh_only = r(N)
    quietly drop if _plfs_merge == 2
    quietly count if _plfs_merge == 1
    local unmatched = r(N)
    if `unmatched' > 0 {
        display as result "  " %9.0fc `unmatched' " person record(s) matched no household"
    }
    if _N != `before' {
        display as error "The merge changed the person row count from `before' to " _N "."
        display as error "The household key is not unique; check the visit or quarter selection."
        exit 459
    }
    display as text "  merged; " %9.0fc `hh_only' " household record(s) had no persons"
end

* ---------------------------------------------------------------------------
* Check these routines against the synthetic fixtures, which carry the structure
* but no data about anybody:
*
*   python make_fixture.py --outdir fixtures
*   do load_plfs.do
*   plfs_load, layout("fixtures/layout.csv") data("fixtures/CHHV1.txt") block(household)
*   plfs_weight, kind(combined)
*
* Expect 240 observations, mean mlts of about 121771.5, and a sum of weights of
* about 219,045. If the sum comes out near 292,252 the combined rule was not
* applied and every population total is inflated. If it comes out near 2,190 the
* multiplier was divided by 100 twice.
* ---------------------------------------------------------------------------
