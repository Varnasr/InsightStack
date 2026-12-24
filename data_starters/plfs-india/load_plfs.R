# ---------------------------------------------------------------------------
# Read PLFS unit-level data: fixed-width text, driven by the round's own layout.
#
# PLFS arrives from MoSPI's microdata portal as plain text with no delimiters,
# no header and no column names, plus a separate layout spreadsheet giving each
# field's block, name, byte position and length. Nothing in the text file tells
# you where a column starts. Everything here is therefore driven by the layout
# you downloaded with your data: positions change between rounds, and a script
# that hardcodes them quietly reads the wrong bytes a year later.
#
#   source("load_plfs.R")
#   layout <- read_layout("Data_LayoutPLFS_2022.csv")
#   hh <- read_fixed_width("CHHV1.txt", layout, block = "household")
#   hh <- apply_weight(hh, kind = "combined")
#
# No data ships with this script. Register at microdata.gov.in and download the
# round you want; see README.md.
#
# Requires: readr
# ---------------------------------------------------------------------------

suppressPackageStartupMessages(library(readr))

# Field names in MoSPI's READMEs, matched without regard to case. The multiplier
# is MLTS in the 2021 release and MULT in the current files for 2022 to 2025.
# Byte positions move between rounds, which is why they are read from the layout
# rather than written here.
PLFS_WEIGHT_FIELDS <- c("MLTS", "MULT")
PLFS_SUBSAMPLE_FSU_FIELD <- "NSS"
PLFS_COMBINED_FSU_FIELD <- "NSC"
PLFS_QUARTERS_FIELD <- "NO_QTR"

PLFS_KEY_FIELDS <- c("Quarter", "FSU_Serial_No", "Hamlet_Group_Sub_Block_No",
                     "Second_Stage_Stratum_No", "Sample_Household_No")

# From January 2025 the key is month, visit, sector, FSU, second stage stratum
# and household, with no hamlet group. These are the names in the Field_Name
# column of MoSPI's own 2025 layout.
PLFS_KEY_FIELDS_2025 <- c("month", "visit", "sec", "mfsu", "sss", "ssu")


#' Read a layout into the canonical form and check that it is usable
#'
#' Column names are matched loosely, because the header wording varies between
#' rounds ("Byte Position", "Start", "Position (From)" have all appeared).
#'
#' Positions in MoSPI layouts are 1-indexed and inclusive. R happens to agree,
#' which removes one trap the Python version has to handle explicitly, but the
#' inclusive end still has to be computed as start + length - 1.
read_layout <- function(path) {
  raw <- utils::read.csv(path, stringsAsFactors = FALSE, check.names = FALSE)
  key <- tolower(gsub("_", " ", trimws(names(raw))))
  canon <- names(raw)
  canon[key %in% c("block", "block no", "block number", "schedule block")] <- "block"
  canon[key %in% c("name", "field name", "column name", "variable", "variable name")] <- "name"
  # The 2025 layout has both a Full Name (a description) and a Field_Name.
  canon[key == "full name"] <- if ("field name" %in% key) "label" else "name"
  canon[key %in% c("start", "byte position", "byte position (start)", "position from", "from", "start position")] <- "start"
  canon[key %in% c("length", "size", "bytes", "field length")] <- "length"
  canon[key %in% c("decimals", "decimal", "no of decimals", "decimal places")] <- "decimals"
  canon[key %in% c("label", "description", "field description")] <- "label"
  names(raw) <- canon

  missing <- setdiff(c("name", "start", "length"), names(raw))
  if (length(missing)) {
    stop("The layout is missing ", paste(missing, collapse = ", "),
         ". Rename the columns of your MoSPI layout export to match.", call. = FALSE)
  }
  if (!"block" %in% names(raw)) raw$block <- ""
  if (!"decimals" %in% names(raw)) raw$decimals <- 0
  if (!"label" %in% names(raw)) raw$label <- ""

  layout <- data.frame(
    block = as.character(raw$block),
    name = trimws(as.character(raw$name)),
    start = suppressWarnings(as.numeric(raw$start)),
    length = suppressWarnings(as.numeric(raw$length)),
    decimals = suppressWarnings(as.numeric(raw$decimals)),
    label = as.character(raw$label),
    stringsAsFactors = FALSE
  )
  layout$block[is.na(layout$block)] <- ""
  layout$decimals[is.na(layout$decimals)] <- 0
  layout <- layout[!is.na(layout$start) & !is.na(layout$length), , drop = FALSE]
  layout$start <- as.integer(layout$start)
  layout$length <- as.integer(layout$length)
  layout$decimals <- as.integer(layout$decimals)
  layout$end <- layout$start + layout$length - 1L

  validate_layout(layout)
  rownames(layout) <- NULL
  layout
}


#' Refuse a layout that cannot describe a real file, and report the odd bits
#'
#' Overlapping fields are fatal: two columns cannot occupy one byte, and the
#' usual cause is a transcription slip that shifts everything after it. Gaps are
#' not fatal, because MoSPI layouts do legitimately leave filler bytes.
validate_layout <- function(layout) {
  if (any(layout$start < 1)) {
    stop("Positions must be 1-indexed; these start below 1: ",
         paste(layout$name[layout$start < 1], collapse = ", "), call. = FALSE)
  }
  if (any(layout$length < 1)) {
    stop("These fields have a length below 1: ",
         paste(layout$name[layout$length < 1], collapse = ", "), call. = FALSE)
  }
  problems <- character(0)
  for (blk in unique(layout$block)) {
    chunk <- layout[layout$block == blk, , drop = FALSE]
    chunk <- chunk[order(chunk$start), , drop = FALSE]
    prev_end <- 0L
    prev_name <- NULL
    for (i in seq_len(nrow(chunk))) {
      if (chunk$start[i] <= prev_end) {
        stop("In block '", blk, "', ", chunk$name[i], " starts at byte ",
             chunk$start[i], " but ", prev_name, " already runs to byte ", prev_end,
             ". Overlapping fields usually mean a shifted row in the layout, and ",
             "every field after it will read the wrong bytes.", call. = FALSE)
      }
      if (!is.null(prev_name) && chunk$start[i] > prev_end + 1L) {
        problems <- c(problems, sprintf("block %s: bytes %d-%d unused between %s and %s",
                                        blk, prev_end + 1L, chunk$start[i] - 1L,
                                        prev_name, chunk$name[i]))
      }
      prev_end <- chunk$end[i]
      prev_name <- chunk$name[i]
    }
  }
  invisible(problems)
}


#' Read a PLFS text file using the layout
#'
#' `block` selects one block of the schedule and `columns` selects field names.
#' Reading only what you need matters: the person file for a single year runs to
#' several hundred thousand records.
read_fixed_width <- function(path, layout, block = NULL, columns = NULL,
                             apply_decimals = TRUE, quiet = FALSE) {
  whole <- spec <- layout
  if (!is.null(block)) {
    spec <- spec[as.character(spec$block) == as.character(block), , drop = FALSE]
    if (!nrow(spec)) {
      stop("No block '", block, "' in the layout. Available: ",
           paste(sort(unique(layout$block)), collapse = ", "), call. = FALSE)
    }
    whole <- spec
  }
  if (!is.null(columns)) {
    absent <- setdiff(columns, spec$name)
    if (length(absent) && !quiet) {
      message("  not in this layout: ", paste(absent, collapse = ", "))
    }
    spec <- spec[spec$name %in% columns, , drop = FALSE]
    if (!nrow(spec)) stop("None of the requested fields exist in this layout.", call. = FALSE)
  }
  spec <- spec[order(spec$start), , drop = FALSE]

  df <- as.data.frame(readr::read_fwf(
    path,
    readr::fwf_positions(spec$start, spec$end, col_names = spec$name),
    col_types = readr::cols(.default = readr::col_character()),
    progress = FALSE
  ), stringsAsFactors = FALSE)

  check_record_length(path, whole, quiet = quiet)
  for (nm in spec$name) df[[nm]] <- numeric_or_text(df[[nm]])
  if (apply_decimals) df <- apply_implied_decimals(df, spec, quiet = quiet)
  if (!quiet) message(sprintf("  %s records, %d fields",
                              format(nrow(df), big.mark = ","), ncol(df)))
  df
}


#' Make a column numeric, unless that would throw away what is in it
#'
#' Quarter is stored as Q1 to Q4 and visit as V1, so coercing every field to a
#' number empties them without an error, and a household key built afterwards has
#' no quarter in it. A column with any non-numeric entry is returned as text.
numeric_or_text <- function(raw) {
  text <- trimws(raw)
  text[!is.na(text) & text == ""] <- NA_character_
  number <- suppressWarnings(as.numeric(text))
  if (any(is.na(number) & !is.na(text))) text else number
}


# The first column whose name matches one of `candidates`, ignoring case.
find_field <- function(df, candidates) {
  hit <- match(toupper(candidates), toupper(names(df)))
  hit <- hit[!is.na(hit)]
  if (length(hit)) names(df)[hit[1]] else NULL
}


#' Divide each field by ten to the power of its declared decimal places
#'
#' The scale comes from the layout rather than from anything in this script.
#'
#' The multiplier is the exception and is always left as stored. It has two
#' implied decimal places, and the division by 100 in MoSPI's weight rule is
#' what restores them. Scaling it here as well would divide it by 100 twice and
#' make every population total a hundred times too small.
apply_implied_decimals <- function(df, spec, quiet = FALSE) {
  for (i in seq_len(nrow(spec))) {
    nm <- spec$name[i]
    d <- spec$decimals[i]
    if (toupper(nm) %in% PLFS_WEIGHT_FIELDS) {
      if (!is.na(d) && d > 0 && !quiet) {
        message(sprintf("  %s: left as stored; apply_weight divides it by 100", nm))
      }
      next
    }
    if (!is.na(d) && d > 0 && nm %in% names(df)) {
      df[[nm]] <- df[[nm]] / (10 ^ d)
      if (!quiet) message(sprintf("  %s: %d implied decimal place(s)", nm, d))
    }
  }
  df
}


#' Compare the file's line length against the last byte the layout describes
check_record_length <- function(path, layout, quiet = FALSE) {
  con <- file(path, "r")
  on.exit(close(con))
  first <- readLines(con, n = 1L, warn = FALSE)
  actual <- nchar(sub("\r$", "", first))
  declared <- max(layout$end)
  if (actual != declared && !quiet) {
    message(sprintf(paste0("  record length is %d but the layout describes %d bytes. ",
                           "Check that the layout and the data are from the same round."),
                    actual, declared))
  }
  actual
}


#' Add the final weight, following the rule MoSPI gives for the round
#'
#' kind = "combined" and "subsample" are for data collected up to December 2024,
#' when the sample was drawn as two interpenetrating sub-samples:
#'
#'   sub-sample estimate:  MULT/100
#'   combined estimate:    MULT/100 if NSS=NSC, MULT/200 otherwise
#'
#' NSS is the number of first stage units surveyed in the sub-sample within a
#' second stage stratum; NSC is the same count for both sub-samples combined.
#' Where they differ, both sub-samples are present and each carries half the
#' weight. Dividing everything by 100 therefore doubles the estimated population
#' exactly where the sub-samples differ, and does so silently: rates barely move,
#' so a participation rate looks fine while every employment total is wrong.
#'
#' The READMEs for 2022 to 2024 also divide by NO_QTR, the number of quarters in
#' which the stratum contributed a sample. That is applied when period = "annual"
#' and the field is present. Use period = "quarter" for an estimate of one
#' quarter from a July to June file.
#'
#' The READMEs for 2021 and 2023 give this weight for each half-yearly panel and
#' say the calendar-year estimate is the simple average of the two panels'
#' estimates. For those files estimate each panel and average the two.
#'
#' kind = "full" is for data collected from January 2025. The redesigned survey
#' has no sub-samples and no NSS, and the weight is MULT/100 for every record.
#'
#' The multiplier must be as stored in the file. A multiplier with a fractional
#' part has already been divided by 100 and is refused.
apply_weight <- function(df, kind = c("combined", "subsample", "full"),
                         weight_field = NULL, period = c("annual", "quarter"),
                         quiet = FALSE) {
  kind <- match.arg(kind)
  period <- match.arg(period)
  field <- if (is.null(weight_field)) find_field(df, PLFS_WEIGHT_FIELDS) else weight_field
  if (is.null(field) || !field %in% names(df)) {
    stop(if (is.null(weight_field)) paste(PLFS_WEIGHT_FIELDS, collapse = " or ") else weight_field,
         " is not in the data, so no weighted estimate is possible. ",
         "Include it in the fields you read.", call. = FALSE)
  }
  mult <- as.numeric(df[[field]])
  if (any(mult %% 1 != 0, na.rm = TRUE)) {
    stop(field, " has a fractional part, so it has been divided by 100 already. ",
         "The rule below divides it by 100 itself; pass it as stored in the file.",
         call. = FALSE)
  }
  nss_field <- find_field(df, PLFS_SUBSAMPLE_FSU_FIELD)
  nsc_field <- find_field(df, PLFS_COMBINED_FSU_FIELD)

  if (kind == "full") {
    if (!is.null(nss_field)) {
      stop(nss_field, " is in the data, so this file has sub-samples and dates from ",
           "before January 2025. Use kind = 'combined' or kind = 'subsample'.",
           call. = FALSE)
    }
    df$weight <- mult / 100
    if (!quiet) message(sprintf("  full-sample weight: %s/100", field))
    return(df)
  }

  if (kind == "subsample") {
    halved <- rep(FALSE, nrow(df))
  } else {
    if (is.null(nss_field) || is.null(nsc_field)) {
      stop("A combined estimate needs ", PLFS_SUBSAMPLE_FSU_FIELD, " and ",
           PLFS_COMBINED_FSU_FIELD, " to decide between ", field, "/100 and ", field,
           "/200, and ",
           if (is.null(nss_field)) PLFS_SUBSAMPLE_FSU_FIELD else PLFS_COMBINED_FSU_FIELD,
           " is missing. Read it in. Data collected from January 2025 has no ",
           PLFS_SUBSAMPLE_FSU_FIELD, ": use kind = 'full' for that.", call. = FALSE)
    }
    nss <- as.numeric(df[[nss_field]])
    nsc <- as.numeric(df[[nsc_field]])
    blank <- sum(is.na(nss) | is.na(nsc))
    if (blank > 0) {
      stop(format(blank, big.mark = ","), " records have no ", nss_field, " or ",
           nsc_field, ", so the rule cannot be applied to them.", call. = FALSE)
    }
    halved <- nss != nsc
  }
  df$weight <- ifelse(halved, mult / 200, mult / 100)

  note <- ""
  if (period == "annual") {
    qtr_field <- find_field(df, PLFS_QUARTERS_FIELD)
    if (!is.null(qtr_field)) {
      quarters <- as.numeric(df[[qtr_field]])
      if (anyNA(quarters) || any(quarters < 1 | quarters > 4)) {
        stop(qtr_field, " should run from 1 to 4 and does not. Check that the layout ",
             "is from the same round.", call. = FALSE)
      }
      df$weight <- df$weight / quarters
      note <- paste0(", divided by ", qtr_field)
    } else {
      note <- paste0(". There is no ", PLFS_QUARTERS_FIELD, " in the data; the READMEs ",
                     "for 2022 to 2024 need it for an annual estimate")
    }
  }
  if (!quiet) {
    message(sprintf(paste0("  %s weight: %s/100 for %s records, %s/200 for %s where ",
                           "NSS differs from NSC%s"),
                    kind, field, format(sum(!halved), big.mark = ","), field,
                    format(sum(halved), big.mark = ","), note))
  }
  df
}


# One part of a key: text as it is, a number zero-padded, a blank as underscores.
key_part <- function(col, width, label) {
  text <- if (is.numeric(col)) format(col, scientific = FALSE, trim = TRUE, nsmall = 0) else trimws(col)
  text[is.na(col)] <- ""
  if (any(nchar(text) > width)) {
    stop(label, " has values longer than the ", width, " bytes the layout gives it.",
         call. = FALSE)
  }
  pad <- strrep(ifelse(text == "", "_", "0"), width - nchar(text))
  paste0(pad, text)
}


#' Build the household key by zero-padding each part to its layout length
#'
#' Up to December 2024 MoSPI's common primary key is Quarter, FSU serial number,
#' hamlet group or sub-block, second stage stratum and sample household number.
#' From January 2025 it is PLFS_KEY_FIELDS_2025. Concatenating
#' them without padding to the declared field width collapses distinct
#' households onto one key: FSU 1234 with household 5 and FSU 12345 with
#' household nothing both read as "12345". The merge then succeeds and is wrong.
#'
#' A blank part is written as underscores, so it stays visible in the key.
build_key <- function(df, layout, fields = PLFS_KEY_FIELDS, name = "hhid") {
  missing <- setdiff(fields, names(df))
  if (length(missing)) {
    stop("Key fields absent from the data: ", paste(missing, collapse = ", "),
         call. = FALSE)
  }
  widths <- stats::setNames(layout$length, layout$name)
  parts <- lapply(fields, function(f) {
    w <- widths[[f]]
    if (is.null(w) || is.na(w) || w < 1) {
      stop("No length for key field '", f, "' in the layout.", call. = FALSE)
    }
    key_part(df[[f]], w, f)
  })
  df[[name]] <- do.call(paste0, parts)
  df
}


#' Attach household fields to person records, refusing a merge that inflates
#'
#' A many-to-many merge on a key that is not unique in the household file
#' multiplies rows and inflates every weighted total. This checks first.
merge_person_household <- function(person, household, on = "hhid", quiet = FALSE) {
  dupes <- sum(duplicated(household[[on]]))
  if (dupes > 0) {
    stop(format(dupes, big.mark = ","), " duplicated ", on, " values in the household ",
         "file, so the merge would multiply person records. Check the key fields and ",
         "the visit or quarter selection before merging.", call. = FALSE)
  }
  before <- nrow(person)
  shared <- setdiff(intersect(names(person), names(household)), on)
  merged <- merge(person, household[, setdiff(names(household), shared), drop = FALSE],
                  by = on, all.x = TRUE, sort = FALSE)
  if (nrow(merged) != before) {
    stop("The merge changed the row count from ", before, " to ", nrow(merged),
         ".", call. = FALSE)
  }
  merged
}
