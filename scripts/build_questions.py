#!/usr/bin/env python3
"""Build the Exam Studio question bank from the course materials.

Run from the repository root:  python3 scripts/build_questions.py

Reads the case files in ../materials (outside the repository, because they
include solution files) and writes:
  public/data/datasets.json     downloadable data files per dataset
  public/data/questions.json    data manipulation questions with computed answers
  public/data/exams.json        data manipulation exams (3 Excel + 3 SQL questions)
  public/data/regression.json   data interpretation exams (4 regression questions)

Every answer is computed from the data, so the reference answers used by the
oral examiner can be regenerated whenever a file changes.
"""
import json
import math
import random
import re
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
MAT = ROOT.parent / "materials"
OUT = ROOT / "public" / "data"

ETL = MAT / "1. Excel part 2/ETL Assignment/data"
PAY = MAT / "1. Excel part 3/IntegrateCo Assignment"
SQL1 = MAT / "2. SQL part 1/Assignments"

FILES = {
    "nyc": MAT / "1. Excel Part 1/PWC Excel Assignment/NYC_Film_Permits.txt",
    "balance": ETL / "case 1/Analytics_mindset_case_studies_ETL_Case1.csv",
    "plant": ETL / "case 2/Analytics_mindset_case_studies_ETL_Case2_Excel.xlsx",
    "plant_messy": ETL / "case 3/Analytics_mindset_case_studies_ETL_Case3_Excel.xlsx",
    "journal": ETL / "case 4/Analytics_mindset_case_studies_ETL_Case4_Excel.xlsx",
    "pay15": PAY / "Analytics_mindset_case_studies_IntegrateCo_2015payroll.csv",
    "pay16": PAY / "Analytics_mindset_case_studies_IntegrateCo_2016payroll.csv",
    "jobcodes": PAY / "Analytics_mindset_case_studies_IntegrateCo_jobcodes.csv",
    "locations": PAY / "Analytics_mindset_case_studies_IntegrateCo_locations.csv",
    "songs": SQL1 / "cs50 assignment/songs/songs.db",
    "movies": SQL1 / "cs50 assignment/movies/movies.db",
    "chinook": SQL1 / "pwc assignment/Chinook_Sqlite.sqlite",
    "pcards": MAT / "2. SQL part 2/Pcards Assignment/pcards.db",
}

# Datasets students download. "files" are (download name, key in FILES).
DATASETS = {
    "nyc": dict(label="NYC film permits", subject="Excel", case="Excel Part 1 · PwC",
                files=[("NYC_Film_Permits.csv", "nyc")],
                description="33,502 film permits issued in New York City (comma-separated). "
                            "Columns: EventID, EventType, StartDateTime, EndDateTime, EnteredOn, EventAgency, "
                            "ParkingHeld, Borough, CommunityBoard(s), PolicePrecinct(s), Category, "
                            "SubCategoryName, Country, ZipCode."),
    "balance": dict(label="Balance sheet extract", subject="Excel", case="Excel Part 2 · ETL Case 1",
                    files=[("ETL_Case1_balance_sheets.csv", "balance")],
                    description="Messy comma-separated balance sheet extract: Ticker, Name, Year, Cash, "
                                "Accounts Receivables, Inventories, Total Current Assets, Total Depreciation."),
    "plant": dict(label="Plant codes", subject="Excel", case="Excel Part 2 · ETL Case 2",
                  files=[("ETL_Case2_plant_codes.xlsx", "plant")],
                  description="597 employees. EmployeeCode combines Location (3 letters), EmpID (4 digits), "
                              "PlantID (after the hyphen) and PayPeriod (W or M), e.g. JAP1080-19M."),
    "plant_messy": dict(label="Plant codes (messy)", subject="Excel", case="Excel Part 2 · ETL Case 3",
                        files=[("ETL_Case3_plant_codes_messy.xlsx", "plant_messy")],
                        description="597 employees with inconsistent codes, e.g. Japan177-3Mo. Location has "
                                    "variable length, PayPeriod is W/We (weekly) or M/Mo (monthly)."),
    "journal": dict(label="Journal entries", subject="Excel", case="Excel Part 2 · ETL Case 4",
                    files=[("ETL_Case4_journal_entries.xlsx", "journal")],
                    description="789 journal entry lines for a hotel and conference center (JELineItems) plus "
                                "BusinessUnits, ChartOfAccounts, PreparerInfo and Source tables. PreparerID is only "
                                "unique together with BusinessUnitID."),
    "pay15": dict(label="2015 payroll", subject="Excel", case="Excel Part 3 · IntegrateCo",
                  files=[("IntegrateCo_2015payroll.csv", "pay15"), ("IntegrateCo_jobcodes.csv", "jobcodes"),
                         ("IntegrateCo_locations.csv", "locations")],
                  description="Pipe-delimited payroll for January to June 2015, one row per employee, pay date "
                              "and Job. The three-digit job code is embedded in Job (e.g. 14H002 → 002). Plus job "
                              "code descriptions and employee locations."),
    "pay16": dict(label="2016 payroll", subject="Excel", case="Excel Part 3 · IntegrateCo",
                  files=[("IntegrateCo_2016payroll.csv", "pay16"), ("IntegrateCo_2015payroll.csv", "pay15"),
                         ("IntegrateCo_jobcodes.csv", "jobcodes"), ("IntegrateCo_locations.csv", "locations")],
                  description="Pipe-delimited payroll for January to June 2016 from a new system: no dates, one row "
                              "per employee and Project. Gross_Wages = Reg_Pay + OT_Pay in the 2015 file. The 2015 "
                              "file, job codes and locations are included for comparisons."),
    "songs": dict(label="Songs", subject="SQL", case="SQL Part 1 · CS50",
                  files=[("songs.db", "songs")],
                  description="Tables: songs(id, name, artist_id, danceability, energy, key, loudness, speechiness, "
                              "valence, tempo, duration_ms) and artists(id, name)."),
    "movies": dict(label="Movies", subject="SQL", case="SQL Part 1 · CS50",
                   files=[("movies.db", "movies")],
                   description="Tables: movies(id, title, year), people(id, name, birth), stars(movie_id, person_id), "
                               "directors(movie_id, person_id), ratings(movie_id, rating, votes)."),
    "chinook": dict(label="Chinook", subject="SQL", case="SQL Part 1 · PwC",
                    files=[("Chinook_Sqlite.sqlite", "chinook")],
                    description="Digital music store: Customer, Employee, Invoice, InvoiceLine, Track, Album, Artist, "
                                "Genre, MediaType, Playlist, PlaylistTrack."),
    "pcards": dict(label="Purchasing cards", subject="SQL", case="SQL Part 2 · P-card",
                   files=[("pcards.db", "pcards")],
                   description="Table pcards: Year, Month, FullName, ID, AgencyNumber, AgencyName, CardholderLastName, "
                               "CardholderFirstInitial, Description, Amount, Vendor, TransactionDate, PostedDate, MCC. "
                               "Oklahoma State University P-card transactions 2010–2014. Negative amounts are returns."),
}

# Files larger than Cloudflare's 25 MiB static-file limit.
#  - zipped: served from the site as a .zip (pcards.db: 90 MiB -> 21 MiB)
#  - external: too large even zipped; uploaded by hand to a GitHub Release and linked from here.
ZIPPED = {"pcards"}
EXTERNAL = {
    # Fill in when the GitHub repository exists, e.g.
    # "movies": "https://github.com/<user>/<repo>/releases/download/data-v1/movies.db",
    "movies": None,
}
FILES_OUT = ROOT / "public" / "files"


# --------------------------------------------------------------------------
# Follow-up probes for the oral examiner: (question, key points of a good answer)
FU = {
    "import": ("How did you make sure the import split the columns correctly?",
               "Choose the correct delimiter, keep text qualifiers (\") so delimiters inside a field stay in the field, "
               "and set column types before loading (e.g. codes as text)."),
    "pipe": ("Why might a company export data with a pipe (|) delimiter instead of commas?",
             "Pipes rarely occur in business text, so fields containing commas (names, amounts like 42,000) are not "
             "split by mistake. The AICPA Audit Data Standards recommend the pipe."),
    "pivot": ("Why did you use a PivotTable, and how would you do it with formulas instead?",
              "A PivotTable groups and aggregates by category in one step and refreshes when data changes; the same "
              "numbers can be produced with COUNTIFS/SUMIFS/AVERAGEIFS per category."),
    "countifs": ("Explain how your COUNTIFS/SUMIFS works.",
                 "Each criteria range is paired with a condition; a row is included only if every condition is met. "
                 "SUMIFS adds the sum range for those rows."),
    "dates": ("How does Excel store dates and times, and how did you calculate the difference?",
              "As serial numbers: whole days since 1 January 1900 with the time as a fraction of a day. End minus start "
              "gives days; multiply by 24 for hours."),
    "weekday": ("How did you turn a date into a weekday name?",
                "TEXT(date,\"dddd\") or WEEKDAY(date) and a lookup; the date itself stays a number."),
    "text_funcs": ("Walk me through your text formula. What do LEFT, MID, RIGHT and FIND each do here?",
                   "FIND returns the position of a character such as the hyphen; LEFT takes characters from the start, "
                   "MID takes characters from a given position, RIGHT takes characters from the end. Positions from "
                   "FIND make the formula work when parts have different lengths."),
    "text_numbers": ("Should this code be stored as a number or as text? Why?",
                     "As text: stored as a number, 002 becomes 2 and no longer matches the job code table, and leading "
                     "zeros are lost."),
    "lookup": ("Why use INDEX/MATCH or XLOOKUP rather than VLOOKUP here?",
               "VLOOKUP only looks to the right of the key column and breaks if columns move; INDEX/MATCH and XLOOKUP "
               "look in any direction and can match on several criteria."),
    "composite_key": ("Why is PreparerID alone not enough to find the preparer?",
                      "Numbering restarts in each business unit, so PreparerID 101 exists in several units. The "
                      "combination PreparerID + BusinessUnitID is unique, so the lookup must match on both."),
    "unique_id": ("What is the unique identifier in this data, and how did you check it?",
                  "A field (or combination of fields) that identifies exactly one row. Check by counting distinct "
                  "values against the number of rows, or with COUNTIFS on the combination."),
    "aggregation": ("Are the 2015 and 2016 files aggregated at the same level? What does that mean for the comparison?",
                    "No. 2015 has one row per employee, pay date and job; 2016 has no dates and one row per employee and "
                    "project. Both must be summed to a common level, e.g. job code or employee, before comparing."),
    "messy": ("Which data quality problems did you find, and how did you fix them?",
              "Typical issues: inconsistent units or codes, numbers stored as text, missing values, duplicates, "
              "delimiters inside fields. Fix with clear, documented transformations in new columns."),
    "duplicates": ("How did you find duplicates, and should you always delete them?",
                   "Compare full rows or the unique identifier (e.g. COUNTIFS > 1 or Remove Duplicates on a copy). Not "
                   "always: identical rows can be legitimate, so investigate before removing."),
    "debit_credit": ("Why should debits and credits balance, and what would it mean if they did not?",
                     "Double-entry bookkeeping records every entry with equal debits and credits. An imbalance points to "
                     "an incomplete extract or an error in the journal."),
    "outlier_avg": ("Is the average a good summary here? What could distort it?",
                    "Extreme values or data errors pull the mean; a median or a check of the distribution shows whether "
                    "a few records drive the result."),
    "group_by": ("What does GROUP BY do to the rows?",
                 "It collapses rows with the same value(s) into one row per group, so aggregate functions such as COUNT "
                 "and SUM are calculated per group. Every selected column must be grouped or aggregated."),
    "where_having": ("Why did you use HAVING here and not WHERE?",
                     "WHERE filters individual rows before grouping; HAVING filters groups after aggregation, so a "
                     "condition on COUNT or SUM must go in HAVING."),
    "join": ("Which join did you use, which columns link the tables, and what happens to rows without a match?",
             "An INNER JOIN on the foreign key keeps only rows with a match in both tables; a LEFT JOIN keeps every row "
             "of the left table and fills missing matches with NULL."),
    "left_join": ("Why does an INNER JOIN give a different answer here?",
                  "An INNER JOIN drops rows without a match, so items with zero activity disappear; a LEFT JOIN keeps them."),
    "like": ("How does your text condition work, and is it case-sensitive?",
             "LIKE with % matches any characters before or after the text; in SQLite LIKE ignores case for ASCII letters, "
             "whereas = does not."),
    "distinct": ("Why do you need DISTINCT here?",
                 "Without it the same person or value appears once per matching row, so the list repeats and counts are "
                 "inflated."),
    "null": ("How does your query treat missing values?",
             "NULL is not equal to anything, so use IS NULL / IS NOT NULL. COUNT(column) skips NULLs while COUNT(*) "
             "counts every row; AVG ignores NULLs."),
    "order_limit": ("How did you get only the top rows, and what happens with ties?",
                    "ORDER BY ... DESC followed by LIMIT n; rows tied at the cut-off are dropped arbitrarily unless the "
                    "query handles ties."),
    "subquery": ("Why did you need a subquery?",
                 "The condition depends on a value that must be calculated first, such as an average or an id; the inner "
                 "query calculates it and the outer query uses it."),
    "case_when": ("How does your CASE expression work?",
                  "CASE checks the conditions from top to bottom and returns the value of the first true condition; ELSE "
                  "catches everything else. The order of conditions matters."),
    "returns": ("How are returns recorded in this data, and how did that affect your query?",
                "As negative amounts. Filters such as 'returns over 1,000' must use Amount < -1000, and sums of returns "
                "are negative."),
    "control_split": ("What is a split purchase, and why would someone do it?",
                      "Dividing one purchase into several transactions to stay below the 5,000 single-transaction limit "
                      "and avoid approval or bidding. Flagged rows are only potential violations needing follow-up."),
    "benford": ("What does Benford's law say, and how would you read your result?",
                "In many natural financial data sets about 30.1% of amounts start with 1, falling to 4.6% for 9. Large "
                "deviations suggest the amounts may be manipulated and deserve testing, not proof of fraud."),
    "round_numbers": ("Why might round-number transactions be a fraud indicator?",
                      "Genuine purchases rarely total exactly 1,000 or 3,000; invented or estimated amounts often do. It is "
                      "a risk indicator for follow-up, not evidence on its own."),
    "date_text": ("How are dates stored in this table, and how does that affect your query?",
                  "TransactionDate is text, so the query relies on the Year and Month columns, or must convert the text "
                  "before comparing dates."),
    "rounding": ("Why round in the query rather than when presenting the result?",
                 "Rounding is a presentation choice; rounding too early can make totals not add up. ROUND(x, 2) in the "
                 "final output keeps the calculation precise."),
}


QUESTIONS = []


def tolist_value(v):
    if v is None:
        return None
    if isinstance(v, pd.Timestamp):
        return v.strftime("%Y-%m-%d %H:%M") if (v.hour or v.minute) else v.strftime("%Y-%m-%d")
    if isinstance(v, float):
        if v != v:  # NaN
            return None
        return round(v, 2)
    if hasattr(v, "item"):
        v = v.item()
        return round(v, 2) if isinstance(v, float) else v
    if isinstance(v, pd.Timestamp):
        return v.strftime("%Y-%m-%d %H:%M") if (v.hour or v.minute) else v.strftime("%Y-%m-%d")
    return v


def table(df, n=8):
    df = df.reset_index(drop=True)
    return {
        "columns": [str(c) for c in df.columns],
        "rows": [[tolist_value(v) for v in row] for row in df.head(n).itertuples(index=False)],
        "totalRows": int(len(df)),
    }


def fmt(v, d=2):
    if isinstance(v, (int,)) or (isinstance(v, float) and float(v).is_integer() and d == 0):
        return f"{int(v):,}"
    return f"{v:,.{d}f}"


def add(subject, dataset, skills, prompt, minutes, answer, method=None, sql=None, result=None, fu=(), custom_fu=()):
    followups = [{"question": FU[k][0], "keyPoints": FU[k][1]} for k in fu]
    followups += [{"question": q, "keyPoints": a} for q, a in custom_fu]
    QUESTIONS.append({
        "subject": subject,
        "dataset": dataset,
        "skills": skills,
        "prompt": prompt,
        "minutes": minutes,
        "answer": answer,
        "method": method,
        "sql": sql.strip() if sql else None,
        "result": table(result) if result is not None else None,
        "followups": followups,
    })


# ==========================================================================
# EXCEL: NYC film permits
def excel_nyc():
    d = pd.read_csv(FILES["nyc"])
    for c in ["StartDateTime", "EndDateTime", "EnteredOn"]:
        d[c] = pd.to_datetime(d[c], format="%m/%d/%Y %H:%M")
    shoot = d[d.EventType == "Shooting Permit"].copy()
    shoot["Hours"] = (shoot.EndDateTime - shoot.StartDateTime).dt.total_seconds() / 3600
    shoot["LeadDays"] = (shoot.StartDateTime - shoot.EnteredOn).dt.total_seconds() / 86400
    ds = "nyc"

    add("Excel", ds, ["import"], "Import the NYC film permit file into Excel. How many records and columns does it contain?",
        1.5, f"{len(d):,} records and {d.shape[1]} columns.",
        method="Data > From Text/CSV, comma delimiter with \" as text qualifier (EventAgency and ParkingHeld contain "
               "commas). Check the row count in the status bar or with COUNTA on EventID, and the columns in the header row.",
        fu=["import", "dates"])

    miss = int(d.ZipCode.isna().sum())
    add("Excel", ds, ["missing values", "count"], "How many records have a missing ZipCode?", 1,
        f"{miss} records.", method="=COUNTBLANK(N:N) on the ZipCode column (exclude the header), or filter on (Blanks).",
        fu=["unique_id"], custom_fu=[("Why does it matter whether a value is blank or zero?",
                                       "A blank means unknown; a zero is a value. COUNT, AVERAGE and lookups treat them "
                                       "differently, so blanks must be handled explicitly.")])

    const = [c for c in d.columns if d[c].nunique(dropna=False) == 1]
    add("Excel", ds, ["data profiling"], "Which column has the same value in every record?", 1,
        f"{', '.join(const)}.", method="Filter each column and look at the distinct values, or use =COUNTA(UNIQUE(F2:F33503)) per column.",
        custom_fu=[("Why would you remove a column like this before analysis?",
                    "It carries no information for comparing records, adds file size and can be dropped to reduce the data "
                    "to what the analysis needs.")])

    add("Excel", ds, ["dates", "min/max"], "Find the oldest and the newest EnteredOn values (date and time).", 1,
        f"Oldest {d.EnteredOn.min():%Y-%m-%d %H:%M}, newest {d.EnteredOn.max():%Y-%m-%d %H:%M}.",
        method="=MIN(E:E) and =MAX(E:E) formatted as date and time (the import must have converted EnteredOn to real dates).",
        fu=["dates"])

    r = d.EventType.value_counts().rename_axis("EventType").reset_index(name="Permits")
    add("Excel", ds, ["summary", "count"], "Show the number of permits by EventType, largest first.", 1,
        f"{r.iloc[0].EventType} is most common with {r.iloc[0].Permits:,} permits.", result=r,
        method="PivotTable: EventType in Rows, Count of EventID in Values, sort descending.", fu=["pivot"])

    multi = shoot["CommunityBoard(s)"].astype(str).str.contains(",").mean()
    add("Excel", ds, ["text filter", "percentage"],
        "What percentage of shooting permits list more than one community board?", 1.5,
        f"{multi:.2%} of shooting permits.",
        method="Helper column =ISNUMBER(SEARCH(\",\",I2)) on CommunityBoard(s), then COUNTIFS for TRUE and shooting "
               "permits divided by all shooting permits.", fu=["countifs"],
        custom_fu=[("How did you detect more than one board in a single cell?",
                    "Several boards are listed in one cell separated by commas, so a comma in the cell means more than one.")])

    for b in ["Brooklyn", "Manhattan"]:
        s = shoot[shoot.Borough == b]
        add("Excel", ds, ["conditional count"], f"How many shooting permits are there in {b}?", 1,
            f"{len(s):,} shooting permits.",
            method=f"=COUNTIFS(B:B,\"Shooting Permit\",H:H,\"{b}\") or a filter on EventType and Borough.", fu=["countifs"])
        r = s.Category.value_counts().rename_axis("Category").reset_index(name="Permits")
        add("Excel", ds, ["summary", "filter"], f"Show shooting-permit counts by Category for {b}, largest first.", 1.5,
            f"{r.iloc[0].Category} is the largest category with {r.iloc[0].Permits:,} permits.", result=r,
            method="PivotTable with EventType and Borough as filters, Category in Rows, Count of EventID, sorted descending.",
            fu=["pivot"])
        add("Excel", ds, ["date arithmetic", "average"],
            f"Find the average duration in hours of shooting permits in {b}. Round to one decimal.", 1.5,
            f"{s.Hours.mean():.1f} hours.",
            method="Helper column =(D2-C2)*24 for hours, then =AVERAGEIFS(helper,B:B,\"Shooting Permit\",H:H,\"" + b + "\").",
            fu=["dates", "outlier_avg"])
        wd = s.StartDateTime.dt.day_name().value_counts()
        add("Excel", ds, ["dates", "summary"], f"On which weekday do most shooting permits in {b} start?", 1.5,
            f"{wd.index[0]} ({wd.iloc[0]:,} permits).",
            method="Helper column =TEXT(C2,\"dddd\"), then a PivotTable or COUNTIFS by weekday for the borough.",
            fu=["weekday", "pivot"])

    for y in [2014, 2015, 2016]:
        s = shoot[shoot.StartDateTime.dt.year == y]
        add("Excel", ds, ["date filter", "count"], f"How many shooting permits started in {y}?", 1,
            f"{len(s):,} shooting permits.",
            method=f"Helper column =YEAR(C2), then =COUNTIFS(B:B,\"Shooting Permit\",helper,{y}).", fu=["dates", "countifs"])
        add("Excel", ds, ["date arithmetic", "average"],
            f"Find the average lead time in days between EnteredOn and StartDateTime for shooting permits starting in {y}. "
            "Round to one decimal.", 1.5,
            f"{s.LeadDays.mean():.1f} days.",
            method="Helper column =C2-E2 (days), then AVERAGEIFS on shooting permits and the start year.",
            fu=["dates", "outlier_avg"])
        r = s.Borough.value_counts().rename_axis("Borough").reset_index(name="Permits")
        add("Excel", ds, ["summary", "ranking"], f"Rank the boroughs by the number of shooting permits starting in {y}.",
            1.5, f"{r.iloc[0].Borough} first with {r.iloc[0].Permits:,}, then {r.iloc[1].Borough} with {r.iloc[1].Permits:,}.",
            result=r, method="PivotTable: Borough in Rows, start year and EventType as filters, Count of EventID sorted descending.",
            fu=["pivot"])


# ==========================================================================
# EXCEL: ETL case 1, messy balance sheet extract
def excel_balance():
    raw = FILES["balance"].read_text(encoding="utf-8-sig").splitlines()
    rows = raw[1:]
    dup = len(rows) - len(set(rows))
    ds = "balance"
    add("Excel", ds, ["data quality", "ETL"],
        "Open the balance sheet extract. List the data problems you would fix before analysing it.", 2,
        "Missing tickers (Armada Hoffler); tickers with spaces (A M Z N, AM ZN); Apple, Inc. contains an unquoted comma "
        "so its rows split into an extra column; Cash uses K and M suffixes; numbers stored as text with thousands "
        "separators; negatives in parentheses for some rows and with a minus sign for others; '-' and blanks for "
        "inventories; Total Current Assets appears to be in different units than the other columns (millions); "
        "one duplicated row (APVO 2018).",
        method="Open the file in a text editor first to see the delimiter and quoting, then inspect each column for "
               "units, formats and blanks.", fu=["messy", "import"])
    add("Excel", ds, ["duplicates"], "How many exact duplicate rows does the extract contain, and which?", 1,
        f"{dup} duplicate row: APVO (Aptevo Therapeutics) 2018 appears twice.",
        method="Concatenate the fields in a helper column and use =COUNTIF(helper,helper2)>1, or Data > Remove Duplicates on a copy.",
        fu=["duplicates", "unique_id"])
    add("Excel", ds, ["text to number"],
        "Convert the Cash values with K or M suffixes to plain numbers in dollars. What is Aehr Test Systems' cash in 2017?",
        1.5, "17,800,000 dollars (17800 K × 1,000).",
        method="=IF(RIGHT(TRIM(D2))=\"K\",VALUE(LEFT(D2,LEN(D2)-2))*1000,IF(RIGHT(TRIM(D2))=\"M\","
               "VALUE(LEFT(D2,LEN(D2)-2))*1000000,VALUE(D2)))", fu=["messy", "text_numbers"])
    add("Excel", ds, ["import", "delimiters"],
        "Which rows break the column structure when the file is split on commas, and how would you fix it?", 1.5,
        "The three Apple, Inc. rows: the comma inside the company name is not enclosed in quotes, so the name splits into "
        "two columns and every later value shifts one column right. Fix by wrapping the name in a text qualifier (\"Apple, "
        "Inc.\") or by merging the two columns for those rows.",
        method="Import with Text to Columns / Power Query and check rows where the last column is filled.",
        fu=["import"])
    add("Excel", ds, ["number formats"],
        "Total Depreciation is written as (14200000000) in some rows and -23000000 in others. Convert the column to numbers.",
        1.5, "Parentheses mean negative: (14200000000) becomes -14,200,000,000.",
        method="=IF(LEFT(H2)=\"(\",-VALUE(SUBSTITUTE(SUBSTITUTE(H2,\"(\",\"\"),\")\",\"\")),VALUE(H2))",
        fu=["messy"])


# ==========================================================================
# EXCEL: plant codes (ETL cases 2 and 3)
def excel_plant():
    d = pd.read_excel(FILES["plant"], sheet_name="Case 2")
    m = d.EmployeeCode.str.extract(r"^([A-Z]{3})(\d{4})-(\d+)([WM])$")
    assert m.notna().all().all()
    d["Location"], d["EmpID"], d["PlantID"], d["PayPeriod"] = m[0], m[1].astype(int), m[2].astype(int), m[3]
    d["LocationPlantID"] = d.Location + "-" + d.PlantID.astype(str)
    ds = "plant"
    first = d.iloc[0]
    method = ("Location =LEFT(A2,3); EmpID =MID(A2,4,4); PlantID =MID(A2,FIND(\"-\",A2)+1,LEN(A2)-FIND(\"-\",A2)-1); "
              "PayPeriod =RIGHT(A2,1); LocationPlantID =B&\"-\"&C (or CONCATENATE).")
    add("Excel", ds, ["text extraction"],
        f"Split EmployeeCode into Location, EmpID, PlantID and PayPeriod using formulas. What are the parts of {first.EmployeeCode}?",
        2, f"Location {first.Location}, EmpID {first.EmpID}, PlantID {first.PlantID}, PayPeriod {first.PayPeriod}.",
        method=method, fu=["text_funcs", "unique_id"])
    r = d.Location.value_counts().rename_axis("Location").reset_index(name="Employees")
    add("Excel", ds, ["text extraction", "summary"], "Show the number of employees by Location, largest first.", 1.5,
        f"{r.iloc[0].Location} has the most employees ({r.iloc[0].Employees}).", result=r,
        method="Extract Location with =LEFT(A2,3), then a PivotTable or COUNTIF per location.", fu=["text_funcs", "pivot"])
    r = d.PayPeriod.map({"W": "Weekly", "M": "Monthly"}).value_counts()
    add("Excel", ds, ["text extraction", "count"], "How many employees are paid weekly and how many monthly?", 1,
        f"Weekly {r.get('Weekly', 0)}, monthly {r.get('Monthly', 0)}.",
        method="=RIGHT(A2,1) for PayPeriod, then =COUNTIF(range,\"W\") and =COUNTIF(range,\"M\").", fu=["text_funcs", "countifs"])
    n = d.LocationPlantID.nunique()
    add("Excel", ds, ["unique identifier"], "Create LocationPlantID (e.g. USA-12). How many different plants are there?", 1.5,
        f"{n} plants.", method="=LEFT(A2,3)&\"-\"&MID(A2,FIND(\"-\",A2)+1,LEN(A2)-FIND(\"-\",A2)-1), then =COUNTA(UNIQUE(range)).",
        fu=["unique_id", "text_funcs"],
        custom_fu=[("Why is PlantID alone not a unique plant identifier?",
                    "Each country numbers its plants from 10, so plant 12 exists in several countries; Location + PlantID "
                    "identifies one plant.")])
    for loc in ["USA", "GER"]:
        s = d[d.Location == loc]
        top = s.LocationPlantID.value_counts()
        add("Excel", ds, ["text extraction", "summary"],
            f"How many plants are there in {loc}, and which plant has the most employees?", 1.5,
            f"{s.PlantID.nunique()} plants; {top.index[0]} has the most employees ({top.iloc[0]}).",
            method="Extract Location and PlantID, filter Location, then a PivotTable of LocationPlantID with Count.",
            fu=["text_funcs", "pivot"])

    m3 = pd.read_excel(FILES["plant_messy"], sheet_name="Case 3 data")
    x = m3.EmployeeCode.str.extract(r"^([A-Za-z]+)(\d+)-(\d+)([A-Za-z]+)$")
    assert x.notna().all().all()
    m3["Location"], m3["EmpID"], m3["PlantID"] = x[0], x[1].astype(int), x[2].astype(int)
    m3["PayPeriod"] = x[3].str[0].str.upper()
    ds = "plant_messy"
    locs = sorted(m3.Location.unique())
    add("Excel", ds, ["text extraction", "messy data"],
        "Extract the location part of each EmployeeCode. Which location codes occur?", 2,
        f"{', '.join(locs)}. The codes have different lengths (e.g. Canada, Japan, US), so a fixed LEFT(…,3) does not work.",
        method="Find the position of the first digit with =MIN(FIND({0,1,2,3,4,5,6,7,8,9},A2&\"0123456789\")) and take "
               "=LEFT(A2,position-1).", fu=["text_funcs", "messy"])
    r = m3.PayPeriod.map({"W": "Weekly", "M": "Monthly"}).value_counts()
    add("Excel", ds, ["standardisation"], "Standardise the pay period so We counts as W and Mo as M. How many weekly and monthly employees?",
        1.5, f"Weekly {r.get('Weekly', 0)}, monthly {r.get('Monthly', 0)}.",
        method="=IF(ISNUMBER(SEARCH(\"W\",RIGHT(A2,2))),\"W\",\"M\") — the code ends in W, We, M or Mo, so the last two "
               "characters are enough to classify it.",
        fu=["messy", "text_funcs"])
    ex = m3.iloc[0]
    add("Excel", ds, ["text extraction"], f"Extract EmpID as a number for {ex.EmployeeCode}. Explain your formula.", 1.5,
        f"{ex.EmpID}.",
        method="Start = position of first digit (MIN/FIND trick); end = FIND(\"-\"); =VALUE(MID(A2,start,FIND(\"-\",A2)-start)).",
        fu=["text_funcs", "text_numbers"])
    s = m3[m3.Location == "Canada"]
    add("Excel", ds, ["text extraction", "count"], "How many employees work in Canada, and in how many plants?", 1.5,
        f"{len(s)} employees in {s.PlantID.nunique()} plants.", method="Extract Location and PlantID with formulas, then COUNTIF and a count of unique LocationPlantID.",
        fu=["text_funcs", "unique_id"])


# ==========================================================================
# EXCEL: journal entries (ETL case 4)
def excel_journal():
    x = pd.read_excel(FILES["journal"], sheet_name=None)
    j = x["JELineItems"].copy()
    for c in ["Debit", "Credit"]:
        j[c] = pd.to_numeric(j[c], errors="coerce").fillna(0)
    coa, bu, prep, src = x["ChartOfAccounts"], x["BusinessUnits"], x["PreparerInfo"], x["Source"]
    coa["GLAccountName"] = coa.GLAccountName.str.strip()
    prep["Name"] = prep.PreparerName.str.split("|").str[0].str.strip()
    f = (j.merge(coa, on="GLAccountNumber", how="left").merge(bu, on="BusinessUnitID", how="left")
         .merge(prep, on=["PreparerID", "BusinessUnitID"], how="left").merge(src, on="SourceID", how="left"))
    assert len(f) == len(j)
    ds = "journal"
    r0 = f.iloc[0]
    add("Excel", ds, ["lookup"],
        f"Add GLAccountName and AccountType to every journal line with a lookup. What are they for the first line (JE "
        f"{r0.JENumber}, account {r0.GLAccountNumber})?", 1.5,
        f"{r0.GLAccountName} ({r0.AccountType}).",
        method="=INDEX(ChartOfAccounts!A:A,MATCH(B2,ChartOfAccounts!B:B,0)) — the name is left of the key, so VLOOKUP "
               "cannot return it; or =XLOOKUP(B2,ChartOfAccounts!B:B,ChartOfAccounts!A:A).", fu=["lookup"])
    add("Excel", ds, ["reconciliation"], "Do total debits equal total credits? Show both totals.", 1,
        f"Debits {j.Debit.sum():,.2f}, credits {j.Credit.sum():,.2f}; they {'balance' if round(j.Debit.sum() + j.Credit.sum(), 2) == 0 else 'do not balance'}.",
        method="=SUM(H:H) and =SUM(I:I); credits are stored as negative numbers, so the sum of Amount should be 0.",
        fu=["debit_credit"])
    r = f.groupby("AccountType", as_index=False).Amount.sum().sort_values("Amount")
    add("Excel", ds, ["lookup", "summary"], "Show the total Amount by AccountType.", 1.5,
        "; ".join(f"{a}: {v:,.2f}" for a, v in zip(r.AccountType, r.Amount)) + ".", result=r,
        method="Look up AccountType for each line, then a PivotTable with AccountType in Rows and Sum of Amount.",
        fu=["lookup", "pivot", "debit_credit"])
    r = f.Source.value_counts().rename_axis("Source").reset_index(name="Lines")
    add("Excel", ds, ["lookup", "count"], "Show the number of journal lines by Source, largest first.", 1.5,
        f"{r.iloc[0].Source} has the most lines ({r.iloc[0].Lines}).", result=r,
        method="Look up Source from SourceID, then a PivotTable or COUNTIF per source.", fu=["lookup", "pivot"])
    r = f.Name.value_counts().rename_axis("Preparer").reset_index(name="Lines")
    add("Excel", ds, ["two-key lookup"], "Look up the preparer for every line. Who prepared the most lines?", 2,
        f"{r.iloc[0].Preparer} with {r.iloc[0].Lines} lines.", result=r,
        method="Match on both keys: =INDEX(PreparerInfo!A:A,MATCH(D2&\"|\"&C2,PreparerInfo!B:B&\"|\"&PreparerInfo!C:C,0)) "
               "(array formula) or =XLOOKUP(1,(PreparerInfo!B:B=D2)*(PreparerInfo!C:C=C2),PreparerInfo!A:A).",
        fu=["composite_key", "lookup"])
    r = f.groupby("BusinessUnit", as_index=False).Debit.sum().sort_values("Debit", ascending=False)
    add("Excel", ds, ["lookup", "summary"], "Show total debits by BusinessUnit, largest first.", 1.5,
        f"{r.iloc[0].BusinessUnit} has the largest debits ({r.iloc[0].Debit:,.2f}).", result=r,
        method="Look up BusinessUnit from BusinessUnitID, then a PivotTable with Sum of Debit sorted descending.",
        fu=["lookup", "pivot"])
    bal = j.groupby("JENumber").Amount.sum().round(2)
    nb = bal[bal != 0]
    add("Excel", ds, ["reconciliation", "summary"], "Which journal entries (JENumber) do not balance to zero?", 1.5,
        (f"{len(nb)} entries: " + ", ".join(map(str, nb.index[:10])) + ("…" if len(nb) > 10 else "") + ".") if len(nb)
        else f"None. All {len(bal)} entries sum to zero.",
        method="PivotTable with JENumber in Rows and Sum of Amount, then filter values not equal to 0 (or SUMIF per JENumber).",
        fu=["debit_credit", "pivot"])
    rev = f[f.AccountType.str.contains("Revenue", case=False, na=False)]
    rev = rev.assign(Date=rev.EffectiveDate.dt.strftime("%Y-%m-%d"))
    r = rev.groupby("Date", as_index=False).Amount.sum()
    add("Excel", ds, ["lookup", "dates", "summary"], "Show total revenue (AccountType Revenue) by EffectiveDate.", 2,
        f"Revenue is posted as credits (negative). Total {rev.Amount.sum():,.2f} over {len(r)} days.", result=r,
        method="Look up AccountType, filter Revenue, PivotTable with EffectiveDate in Rows and Sum of Amount.",
        fu=["lookup", "debit_credit"],
        custom_fu=[("Why does revenue show as a negative number?",
                    "Revenue accounts increase with credits, and credits are stored as negative amounts in this file.")])


# ==========================================================================
# EXCEL: IntegrateCo payroll
JOB_RE = r"^\d{2}[A-Z]?(\d{3})"


def load_pay():
    p15 = pd.read_csv(FILES["pay15"], sep="|", dtype={"Job": str})
    p15["Pay_Date"] = pd.to_datetime(p15.Pay_Date, format="%m/%d/%Y")
    p15["JobCode"] = p15.Job.str.extract(JOB_RE)[0]
    p15["Gross"] = p15.Reg_Pay + p15.OT_Pay
    p15["Employee_Name"] = p15.First_Name.str.strip() + " " + p15.Last_Name.str.strip()
    p16 = pd.read_csv(FILES["pay16"], sep="|", dtype={"Project": str})
    p16["JobCode"] = p16.Project.str.extract(JOB_RE)[0]
    jc = pd.read_csv(FILES["jobcodes"], sep="|", dtype=str)
    loc = pd.read_csv(FILES["locations"], sep="|")
    assert p15.JobCode.notna().all() and p16.JobCode.notna().all()
    return p15, p16, jc, loc


def excel_pay15():
    p15, p16, jc, loc = load_pay()
    ds = "pay15"
    add("Excel", ds, ["import"], "Import the pipe-delimited 2015 payroll file. How many rows and how many distinct employees does it contain?",
        1.5, f"{len(p15):,} rows and {p15.Emp_No.nunique()} distinct employees (Emp_No).",
        method="Data > From Text/CSV with delimiter |, or Text to Columns with Other: |. Distinct employees: =COUNTA(UNIQUE(C2:C…)).",
        fu=["pipe", "unique_id"])
    r = (p15.assign(Month=p15.Pay_Date.dt.month).groupby("Month", as_index=False).Gross.sum()
         .rename(columns={"Gross": "GrossPay"}))
    add("Excel", ds, ["dates", "summary"], "Show total gross pay (Reg_Pay + OT_Pay) by month, January first.", 1.5,
        f"Highest month: {int(r.loc[r.GrossPay.idxmax(), 'Month'])} with {r.GrossPay.max():,.2f}.", result=r,
        method="Helper columns =K2+L2 and =MONTH(A2), then a PivotTable with Month in Rows and Sum of gross pay.",
        fu=["pivot", "dates"])
    r = p15.groupby("JobCode", as_index=False).Gross.sum().rename(columns={"Gross": "GrossPay"})
    add("Excel", ds, ["text extraction", "summary"],
        "Extract the three-digit job code from Job (e.g. 14H002 → 002) and show total gross pay by job code.", 2,
        f"Largest: job code {r.loc[r.GrossPay.idxmax(), 'JobCode']} with {r.GrossPay.max():,.2f}.", result=r,
        method="=IF(ISNUMBER(VALUE(MID(H2,3,1))),MID(H2,3,3),MID(H2,4,3)) — position 3 is a letter when a department "
               "code (H or S) is present. Keep the result as text.", fu=["text_funcs", "text_numbers", "pivot"])
    e = p15.groupby(["Emp_No", "Employee_Name"], as_index=False)[["OT_Hrs", "OT_Pay"]].sum()
    r = e[e.OT_Hrs > 0].sort_values("OT_Pay", ascending=False)
    add("Excel", ds, ["summary", "ranking"],
        "Which employees earned the most overtime pay? Show employee number, name, overtime hours and overtime pay for "
        "everyone with overtime, highest pay first.", 1.5,
        f"{r.iloc[0].Employee_Name} has the most overtime pay ({r.iloc[0].OT_Pay:,.2f} for {r.iloc[0].OT_Hrs:g} hours).",
        result=r, method="PivotTable: Emp_No and name in Rows, Sum of OT_Hrs and OT_Pay, value filter OT_Hrs > 0, sort by OT_Pay.",
        fu=["pivot"])
    r = p15.groupby("Home_Div", as_index=False).Reg_Hrs.sum().sort_values("Reg_Hrs", ascending=False)
    add("Excel", ds, ["summary"], "Show total Reg_Hrs by Home_Div, largest totals first.", 1,
        f"Division {int(r.iloc[0].Home_Div)} has the most regular hours ({r.iloc[0].Reg_Hrs:,.2f}).", result=r,
        method="PivotTable: Home_Div in Rows, Sum of Reg_Hrs, sort descending.", fu=["pivot"])
    bad = p15[~p15.JobCode.isin(jc.Job_Code)]
    add("Excel", ds, ["validation", "lookup"], "How many rows have a job code that is not in the job code table (001–012)?", 1.5,
        f"{len(bad)} row{'s' if len(bad) != 1 else ''}"
        + (f" (Job {', '.join(sorted(bad.Job.unique()))}, which gives job code {', '.join(sorted(bad.JobCode.unique()))})."
           if len(bad) else "."),
        method="Extract the job code as text, then =ISNA(MATCH(code,JobCodes!A:A,0)) or COUNTIF(JobCodes!A:A,code)=0.",
        fu=["text_numbers", "lookup"])
    g = p15.groupby(["Employee_Name", "Pay_Date"], as_index=False)[["Reg_Hrs", "OT_Hrs"]].sum()
    r = g[(g.Reg_Hrs < 40) & (g.OT_Hrs > 0)].sort_values(["Employee_Name", "Pay_Date"])
    r["Pay_Date"] = r.Pay_Date.dt.strftime("%Y-%m-%d")
    add("Excel", ds, ["summary", "filter"],
        "Find employees who reported overtime on a pay date without first working 40 regular hours on that date. How many "
        "employee/pay date combinations?", 2,
        f"{len(r)} combinations.", result=r,
        method="PivotTable with name and Pay_Date in Rows, Sum of Reg_Hrs and OT_Hrs; then filter Reg_Hrs < 40 and OT_Hrs > 0 "
               "(or SUMIFS per name and date in helper columns).", fu=["pivot"],
        custom_fu=[("Why must you sum the rows per employee and pay date first?",
                    "Each row is one job code, so the 40-hour test applies to the total of all rows for that pay date, not "
                    "to individual rows.")])
    o = p15.groupby("JobCode", as_index=False)[["OT_Hrs", "OT_Pay"]].sum()
    r = jc.merge(o, left_on="Job_Code", right_on="JobCode", how="left").drop(columns="JobCode").fillna(0).sort_values(
        "OT_Pay", ascending=False)
    add("Excel", ds, ["lookup", "summary"],
        "Which job codes have the most overtime pay? List all job codes from the job code table with description, overtime "
        "hours and overtime pay, largest first.", 2,
        f"{r.iloc[0].Job_Code} {r.iloc[0].Job_Description} has the most overtime pay ({r.iloc[0].OT_Pay:,.2f}).", result=r,
        method="Start from the job code table and use SUMIFS on the extracted job code, so codes without overtime show 0.",
        fu=["left_join", "text_numbers", "countifs"])
    lp = p15.merge(loc, on="Employee_Name", how="left")
    r = lp.groupby("Location", as_index=False).agg(Hours=("Reg_Hrs", "sum"), OT=("OT_Hrs", "sum"), Gross=("Gross", "sum"))
    r["Hours"] = r.Hours + r.OT
    r = r.drop(columns="OT")
    r["PayPerHour"] = r.Gross / r.Hours
    add("Excel", ds, ["lookup", "summary"],
        "Add each employee's location from the locations file. Show total hours (regular + overtime), gross pay and pay "
        "per hour by location for 2015.", 2,
        "; ".join(f"Location {int(a)}: {h:,.2f} hours, {g:,.2f} gross, {p:,.2f} per hour" for a, h, g, p in r.itertuples(index=False)) + ".",
        result=r, method="Build a name key =F2&\" \"&G2, look up Location with XLOOKUP/INDEX-MATCH, then a PivotTable.",
        fu=["lookup", "unique_id"],
        custom_fu=[("What is the risk of joining on employee name?",
                    "Names are not guaranteed unique and can be spelled differently; an employee number would be a safer key.")])
    cost = p15[["Reg_Pay", "OT_Pay", "Futa", "Suta", "Fica_Medc", "Work_Comp"]].sum().sum()
    add("Excel", ds, ["sum"], "What was the total employee cost in the first half of 2015 (gross pay plus Futa, Suta, Fica_Medc and Work_Comp)?",
        1, f"{cost:,.2f}.", method="=SUM(K:P) over the six cost columns.", fu=["unique_id"],
        custom_fu=[("Why include the payroll taxes in the cost?", "They are paid because of the wages, so the full cost of employing "
                    "staff is wages plus employer taxes and insurance.")])
    m = p15.groupby(p15.Pay_Date.dt.month).Gross.sum()
    r = pd.DataFrame({"Month": m.index, "GrossPay": m.values, "DiffFromAverage": (m - m.mean()).values})
    add("Excel", ds, ["summary", "average"],
        "Show how each month's gross pay differs from the six-month average. In which months should Noah plan for extra cash?",
        2, "Months above average: " + ", ".join(str(int(x)) for x in r[r.DiffFromAverage > 0].Month) + ".", result=r,
        method="PivotTable of gross pay by month, then =B2-AVERAGE($B$2:$B$7) next to it.", fu=["pivot", "outlier_avg"])


def excel_pay16():
    p15, p16, jc, loc = load_pay()
    ds = "pay16"
    ph = p16[p16.Employee_Number.isna()]
    add("Excel", ds, ["missing values", "data quality"],
        "How many 2016 rows have no Employee_Number, and what are their total gross wages?", 1,
        f"{len(ph)} rows with {ph.Gross_Wages.sum():,.2f} in gross wages.",
        method="=COUNTBLANK(C:C) and =SUMIFS(G:G,C:C,\"\"), or filter Employee_Number on (Blanks).",
        fu=["null"], custom_fu=[("What would you recommend Noah to do about these rows?",
                                 "Investigate them as possible errors or 'phantom' payments in the new system before relying on totals.")])
    cost = p16[["Gross_Wages", "SocSec_Medicare", "FUTA", "SUTA", "Work_Comp"]].sum().sum()
    add("Excel", ds, ["sum"], "What was the total employee cost in 2016 (Gross_Wages, SocSec_Medicare, FUTA, SUTA and Work_Comp)?", 1,
        f"{cost:,.2f}.", method="=SUM(G:K).", fu=["unique_id"])
    r = p16.groupby("JobCode", as_index=False).agg(Hours=("Hours", "sum"), Gross_Wages=("Gross_Wages", "sum"))
    r["CostPerHour"] = r.Gross_Wages / r.Hours.where(r.Hours != 0)
    add("Excel", ds, ["text extraction", "summary"],
        "Extract the job code from Project and show total hours, gross wages and average cost per hour by job code.", 2,
        f"Largest wages: job code {r.loc[r.Gross_Wages.idxmax(), 'JobCode']} ({r.Gross_Wages.max():,.2f}).", result=r,
        method="Same extraction as for Job in 2015 (MID from position 3 or 4), PivotTable with Sum of Hours and Gross_Wages, "
               "then wages / hours (use IFERROR for zero hours).", fu=["text_funcs", "pivot"])
    r = p16.groupby("Employee_Name", as_index=False).Gross_Wages.sum().sort_values("Gross_Wages", ascending=False).head(5)
    add("Excel", ds, ["summary", "ranking"], "Show the five employees with the highest total 2016 gross wages.", 1,
        f"{r.iloc[0].Employee_Name} is highest with {r.iloc[0].Gross_Wages:,.2f}.", result=r,
        method="PivotTable: Employee_Name in Rows, Sum of Gross_Wages, Top 10 filter set to 5.", fu=["pivot"])
    ex = p16.Employee_Name.dropna().iloc[0]
    add("Excel", ds, ["text extraction"],
        f"Split Employee_Name into first and last name so it can be compared with 2015. What formulas do you use for '{ex}'?",
        1.5, f"First name {ex.split(' ')[0]}, last name {' '.join(ex.split(' ')[1:])}.",
        method="=LEFT(D2,FIND(\" \",D2)-1) and =MID(D2,FIND(\" \",D2)+1,100), or Text to Columns with space / Flash Fill.",
        fu=["text_funcs"])
    lp = p16.dropna(subset=["Employee_Number"]).merge(loc, on="Employee_Name", how="left")
    r = lp.groupby("Location", as_index=False).agg(H=("Hours", "sum"), O=("OT_Hours", "sum"), Gross_Wages=("Gross_Wages", "sum"))
    r["Hours"] = r.H + r.O
    r = r[["Location", "Hours", "Gross_Wages"]]
    r["PayPerHour"] = r.Gross_Wages / r.Hours
    add("Excel", ds, ["lookup", "summary"],
        "Excluding rows without Employee_Number, show total hours (regular + overtime), gross wages and pay per hour by location for 2016.",
        2, "; ".join(f"Location {int(a)}: {p:,.2f} per hour" for a, p in zip(r.Location, r.PayPerHour)) + ".", result=r,
        method="XLOOKUP Location on Employee_Name, then a PivotTable; add hours and OT_Hours before dividing.", fu=["lookup", "pivot"])
    a = p15.groupby("JobCode").Gross.sum()
    b = p16.groupby("JobCode").Gross_Wages.sum()
    c = pd.DataFrame({"Gross2015": a, "Gross2016": b}).dropna()
    c["Difference"] = c.Gross2016 - c.Gross2015
    r = c.sort_values("Difference", ascending=False).reset_index().rename(columns={"index": "JobCode"}).head(3)
    add("Excel", ds, ["aggregation", "comparison"],
        "Compare gross wages by job code between the first halves of 2015 and 2016. Which three job codes increased the most?",
        2, ", ".join(f"{j} (+{d:,.2f})" for j, d in zip(r.JobCode, r.Difference)) + ".", result=r,
        method="Extract the job code in both files, sum gross pay per job code in each year (2015 = Reg_Pay + OT_Pay), "
               "then 2016 minus 2015 with SUMIFS on a job code list.", fu=["aggregation", "text_numbers"])
    c = pd.DataFrame({"Gross2015": a, "Gross2016": b}).reindex([f"{i:03d}" for i in range(1, 9)]).dropna()
    c["Growth"] = c.Gross2016 / c.Gross2015 - 1
    c["Predicted2017"] = c.Gross2016 / c.Gross2015 * c.Gross2016
    r = c.reset_index().rename(columns={"index": "JobCode"})
    add("Excel", ds, ["forecast", "formulas"],
        "Predict first-half 2017 gross wages for job codes 001–008 as (2016 wages / 2015 wages) × 2016 wages.", 2,
        f"Job code 001: {r.iloc[0].Predicted2017:,.2f}.", result=r,
        method="Gross wages per job code for each year with SUMIFS, then =C2/B2*C2 and growth =C2/B2-1.", fu=["aggregation"],
        custom_fu=[("What assumption does this forecast make?",
                    "That wages keep growing at the same rate as from 2015 to 2016, which may not hold if the increase "
                    "was caused by one-off factors or data errors.")])


# ==========================================================================
# SQL helpers
def sql_q(dataset, skills, prompt, minutes, sql, fu=(), custom_fu=(), answer=None):
    with sqlite3.connect(f"file:{FILES[dataset]}?mode=ro", uri=True) as c:
        df = pd.read_sql_query(sql, c)
    def show(col, v):
        v = tolist_value(v)
        if isinstance(v, (int, float)) and not re.search(r"year|birth|id$", col, re.I):
            return f"{v:,}"
        return str(v)

    if answer is None:
        if df.shape == (1, 1):
            answer = show(df.columns[0], df.iat[0, 0])
        elif len(df) == 0:
            answer = "No rows."
        else:
            first = {c: df[c].iloc[0] for c in df.columns}  # per column keeps integer types
            answer = (f"{len(df):,} row{'s' if len(df) > 1 else ''}. First row: "
                      + ", ".join(f"{k} = {show(k, v)}" for k, v in first.items()) + ".")
    elif callable(answer):
        answer = answer(df)
    add("SQL", dataset, skills, prompt, minutes, answer, sql=sql, result=df, fu=fu, custom_fu=custom_fu)


def sql_chinook():
    d = "chinook"
    sql_q(d, ["schema"], "How many columns does the Customer table have?", 1,
          "SELECT COUNT(*) AS columns FROM pragma_table_info('Customer');",
          custom_fu=[("How else could you find the number of columns?", "SELECT * FROM Customer LIMIT 1 and count the "
                      "columns, or look at the table definition in the schema browser.")])
    sql_q(d, ["limit"], "If you select only the first 5 rows of Customer, what is the country in the last row?", 1,
          "SELECT Country FROM (SELECT * FROM Customer LIMIT 5) LIMIT 1 OFFSET 4;", fu=["order_limit"],
          custom_fu=[("Is 'the first 5 rows' well defined without ORDER BY?",
                      "No. Without ORDER BY the database may return rows in any order; here it follows CustomerId.")])
    sql_q(d, ["order by"], "If you sort Customer on LastName, what is the last name in the third row?", 1,
          "SELECT LastName FROM Customer ORDER BY LastName LIMIT 1 OFFSET 2;", fu=["order_limit"])
    sql_q(d, ["count"], "How many rows are in the Invoice table?", 0.5, "SELECT COUNT(*) AS invoices FROM Invoice;", fu=["null"])
    sql_q(d, ["where", "count"], "How many invoices have totals greater than $10 and less than $20?", 1,
          "SELECT COUNT(*) AS invoices FROM Invoice WHERE Total > 10 AND Total < 20;",
          custom_fu=[("Would BETWEEN give the same answer?", "No. BETWEEN includes both end points, so invoices of exactly 10 or 20 would be counted.")])
    sql_q(d, ["where in", "count"], "How many invoices are from customers in Brazil, Argentina or Chile?", 1,
          "SELECT COUNT(*) AS invoices\nFROM Invoice i JOIN Customer c ON c.CustomerId = i.CustomerId\n"
          "WHERE c.Country IN ('Brazil', 'Argentina', 'Chile');", fu=["join"],
          custom_fu=[("Could you answer this without the Customer table?", "Yes, with BillingCountry on Invoice, but the "
                      "billing country can differ from the customer's country.")])
    sql_q(d, ["like", "count"], "How many invoices have a billing country starting with C?", 1,
          "SELECT COUNT(*) AS invoices FROM Invoice WHERE BillingCountry LIKE 'C%';", fu=["like"])
    sql_q(d, ["null", "count"], "How many customers list a company?", 1,
          "SELECT COUNT(Company) AS customers_with_company FROM Customer;", fu=["null"])
    sql_q(d, ["string functions"], "How long is the longest last name among customers?", 1,
          "SELECT MAX(LENGTH(LastName)) AS longest FROM Customer;")
    sql_q(d, ["dates"], "How many employees were born on a Sunday?", 1.5,
          "SELECT COUNT(*) AS employees FROM Employee WHERE strftime('%w', BirthDate) = '0';",
          custom_fu=[("How does strftime('%w', …) work?", "It returns the weekday as text from '0' (Sunday) to '6' (Saturday).")])
    sql_q(d, ["dates"], "How old was the oldest employee when they were hired? Answer in years with one decimal.", 1.5,
          "SELECT ROUND(MAX((julianday(HireDate) - julianday(BirthDate)) / 365.25), 1) AS age_at_hire FROM Employee;",
          fu=["rounding"])
    sql_q(d, ["group by", "sum"], "Return the countries by total value of invoices (billing country), highest first.", 1.5,
          "SELECT BillingCountry, ROUND(SUM(Total), 2) AS total\nFROM Invoice\nGROUP BY BillingCountry\nORDER BY total DESC;",
          fu=["group_by", "order_limit"])
    sql_q(d, ["count distinct"], "How many distinct unit prices are there in InvoiceLine?", 1,
          "SELECT COUNT(DISTINCT UnitPrice) AS prices FROM InvoiceLine;", fu=["distinct"])
    sql_q(d, ["group by"], "How many downloads (invoice lines) have happened at each price?", 1,
          "SELECT UnitPrice, COUNT(*) AS downloads FROM InvoiceLine GROUP BY UnitPrice;", fu=["group_by"])
    sql_q(d, ["dates", "min/max"], "What range of invoice dates does the database cover?", 1,
          "SELECT MIN(InvoiceDate) AS first_invoice, MAX(InvoiceDate) AS last_invoice FROM Invoice;",
          answer=lambda df: f"From {df.iat[0, 0][:10]} to {df.iat[0, 1][:10]} (about five years).")
    sql_q(d, ["join", "group by", "order by"],
          "Return the top five most downloaded tracks with the track name and number of downloads.", 2,
          "SELECT t.Name, COUNT(*) AS downloads\nFROM InvoiceLine il JOIN Track t ON t.TrackId = il.TrackId\n"
          "GROUP BY t.TrackId, t.Name\nORDER BY downloads DESC\nLIMIT 5;",
          answer=lambda df: f"No single top five: the maximum is {df.downloads.max()} downloads, shared by many tracks.",
          fu=["join", "order_limit"])
    sql_q(d, ["join", "group by"], "Which genre has the most downloads?", 2,
          "SELECT g.Name AS genre, COUNT(*) AS downloads\nFROM InvoiceLine il\nJOIN Track t ON t.TrackId = il.TrackId\n"
          "JOIN Genre g ON g.GenreId = t.GenreId\nGROUP BY g.Name\nORDER BY downloads DESC;",
          answer=lambda df: f"{df.iat[0, 0]} with {df.iat[0, 1]} downloads.", fu=["join", "group_by"])
    for country in ["Germany", "France", "Canada"]:
        sql_q(d, ["where", "aggregate"], f"How many invoices were billed to {country}, and what is their total value?", 1,
              f"SELECT COUNT(*) AS invoices, ROUND(SUM(Total), 2) AS total\nFROM Invoice\nWHERE BillingCountry = '{country}';",
              answer=lambda df: f"{df.iat[0, 0]} invoices totalling {df.iat[0, 1]:,.2f}.", fu=["group_by"])
    sql_q(d, ["self-join", "group by"], "How many customers does each support representative (employee) serve?", 2,
          "SELECT e.FirstName || ' ' || e.LastName AS rep, COUNT(c.CustomerId) AS customers\nFROM Employee e\n"
          "LEFT JOIN Customer c ON c.SupportRepId = e.EmployeeId\nGROUP BY e.EmployeeId\nORDER BY customers DESC;",
          answer=lambda df: f"{df.iat[0, 0]} serves the most ({df.iat[0, 1]}); employees without customers show 0.",
          fu=["left_join", "join"])
    sql_q(d, ["join", "group by", "order by"], "Which artist has sold the most tracks? Show the top five.", 2,
          "SELECT ar.Name AS artist, COUNT(*) AS tracks_sold\nFROM InvoiceLine il\nJOIN Track t ON t.TrackId = il.TrackId\n"
          "JOIN Album al ON al.AlbumId = t.AlbumId\nJOIN Artist ar ON ar.ArtistId = al.ArtistId\n"
          "GROUP BY ar.ArtistId\nORDER BY tracks_sold DESC\nLIMIT 5;",
          answer=lambda df: f"{df.iat[0, 0]} with {df.iat[0, 1]} tracks sold.", fu=["join", "order_limit"])


def sql_songs():
    d = "songs"
    sql_q(d, ["select"], "List the names and energy of all songs.", 0.5, "SELECT name, energy FROM songs;")
    sql_q(d, ["order by"], "List the names of all songs in decreasing order of tempo.", 0.5,
          "SELECT name FROM songs ORDER BY tempo DESC;", fu=["order_limit"])
    sql_q(d, ["order by", "limit"], "List the names of the three longest songs, longest first.", 1,
          "SELECT name FROM songs ORDER BY duration_ms DESC LIMIT 3;", fu=["order_limit"])
    sql_q(d, ["where"], "List the names of songs with danceability, energy and valence all greater than 0.6.", 1,
          "SELECT name FROM songs WHERE danceability > 0.6 AND energy > 0.6 AND valence > 0.6;")
    sql_q(d, ["aggregate"], "What is the average tempo of all songs?", 0.5, "SELECT AVG(tempo) AS avg_tempo FROM songs;",
          fu=["null"])
    sql_q(d, ["subquery"], "List the names of songs by Drake, without assuming Drake's artist_id.", 1,
          "SELECT name FROM songs\nWHERE artist_id = (SELECT id FROM artists WHERE name = 'Drake');", fu=["subquery", "join"])
    for a in ["Post Malone", "Ed Sheeran", "XXXTENTACION"]:
        sql_q(d, ["join", "aggregate"], f"What is the average energy of songs by {a}?", 1,
              f"SELECT AVG(s.energy) AS avg_energy\nFROM songs s JOIN artists a ON a.id = s.artist_id\nWHERE a.name = '{a}';",
              fu=["join"])
    sql_q(d, ["like"], "List the names of songs that feature other artists (the name contains 'feat.').", 1,
          "SELECT name FROM songs WHERE name LIKE '%feat.%';", fu=["like"])
    sql_q(d, ["join", "group by", "having"], "Which artists have more than two songs in the list? Show the number of songs.", 1.5,
          "SELECT a.name, COUNT(*) AS songs\nFROM songs s JOIN artists a ON a.id = s.artist_id\n"
          "GROUP BY a.id\nHAVING COUNT(*) > 2\nORDER BY songs DESC;", fu=["where_having", "group_by"])
    sql_q(d, ["where", "aggregate"], "How many songs have a tempo above 120, and what is their average energy?", 1,
          "SELECT COUNT(*) AS songs, AVG(energy) AS avg_energy FROM songs WHERE tempo > 120;",
          answer=lambda df: f"{df.iat[0, 0]} songs with average energy {df.iat[0, 1]:.3f}.")
    sql_q(d, ["join", "where"], "Show song names, artist names and energy for songs with energy above 0.8, highest first.", 1.5,
          "SELECT s.name, a.name AS artist, s.energy\nFROM songs s JOIN artists a ON a.id = s.artist_id\n"
          "WHERE s.energy > 0.8\nORDER BY s.energy DESC;", fu=["join"])


def sql_movies():
    d = "movies"
    sql_q(d, ["where"], "List the titles of all movies released in 2007.", 0.5, "SELECT title FROM movies WHERE year = 2007;")
    sql_q(d, ["where"], "What is the birth year of Johnny Depp?", 0.5, "SELECT birth FROM people WHERE name = 'Johnny Depp';")
    sql_q(d, ["where", "order by"], "List the titles of all movies released in 2017 or later, in alphabetical order.", 1,
          "SELECT title FROM movies WHERE year >= 2017 ORDER BY title;", fu=["order_limit"])
    sql_q(d, ["join", "count"], "How many movies have an IMDb rating greater than 9.0?", 1,
          "SELECT COUNT(*) AS movies FROM ratings WHERE rating > 9.0;")
    sql_q(d, ["like", "order by"], "List the titles and release years of all Toy Story movies in chronological order.", 1,
          "SELECT title, year FROM movies WHERE title LIKE 'Toy Story%' ORDER BY year;", fu=["like"])
    for y in [2010, 2013, 2016]:
        sql_q(d, ["join", "aggregate"], f"What is the average rating of all movies released in {y}?", 1,
              f"SELECT ROUND(AVG(r.rating), 2) AS avg_rating\nFROM movies m JOIN ratings r ON r.movie_id = m.id\nWHERE m.year = {y};",
              fu=["join", "null"])
    sql_q(d, ["join", "order by"],
          "List all movies released in 2011 with their ratings, highest rating first and alphabetically for ties. Exclude movies without ratings.",
          1.5, "SELECT m.title, r.rating\nFROM movies m JOIN ratings r ON r.movie_id = m.id\nWHERE m.year = 2011\n"
               "ORDER BY r.rating DESC, m.title;", fu=["join", "left_join"])
    sql_q(d, ["join"], "List the names of all people who starred in Harry Potter and the Sorcerer's Stone.", 1.5,
          "SELECT p.name\nFROM people p\nJOIN stars s ON s.person_id = p.id\nJOIN movies m ON m.id = s.movie_id\n"
          "WHERE m.title = 'Harry Potter and the Sorcerer''s Stone';", fu=["join"],
          custom_fu=[("How do you write the apostrophe in the title inside an SQL string?", "Double it: 'Sorcerer''s Stone'.")])
    sql_q(d, ["join", "distinct"], "List the names of all people who directed a movie with a rating of at least 9.0, each person once.",
          1.5, "SELECT DISTINCT p.name\nFROM people p\nJOIN directors d ON d.person_id = p.id\n"
               "JOIN ratings r ON r.movie_id = d.movie_id\nWHERE r.rating >= 9.0;", fu=["distinct", "join"])
    sql_q(d, ["join", "order by", "limit"],
          "List the titles of the five highest-rated movies Helena Bonham Carter starred in, highest first.", 1.5,
          "SELECT m.title\nFROM movies m\nJOIN stars s ON s.movie_id = m.id\nJOIN people p ON p.id = s.person_id\n"
          "JOIN ratings r ON r.movie_id = m.id\nWHERE p.name = 'Helena Bonham Carter'\nORDER BY r.rating DESC\nLIMIT 5;",
          fu=["join", "order_limit"])
    sql_q(d, ["subquery", "intersect"], "List the titles of all movies in which both Johnny Depp and Helena Bonham Carter starred.", 2,
          "SELECT title FROM movies WHERE id IN (\n  SELECT movie_id FROM stars WHERE person_id = (SELECT id FROM people WHERE name = 'Johnny Depp')\n"
          "  INTERSECT\n  SELECT movie_id FROM stars WHERE person_id = (SELECT id FROM people WHERE name = 'Helena Bonham Carter')\n);",
          fu=["subquery"], custom_fu=[("Why does WHERE name = 'Johnny Depp' AND name = 'Helena Bonham Carter' not work?",
                                       "A single row cannot have two names at once; you need two sets of movie ids and their intersection.")])
    sql_q(d, ["subquery", "distinct"],
          "List the names of all people who starred in a movie with Kevin Bacon (born 1958), excluding Kevin Bacon himself.", 2,
          "SELECT DISTINCT p.name\nFROM people p JOIN stars s ON s.person_id = p.id\nWHERE s.movie_id IN (\n"
          "  SELECT movie_id FROM stars WHERE person_id = (SELECT id FROM people WHERE name = 'Kevin Bacon' AND birth = 1958)\n)\n"
          "AND p.name <> 'Kevin Bacon';", fu=["subquery", "distinct"])
    sql_q(d, ["group by", "having"], "Which release years from 2000 onwards have more than 10,000 movies? Show the count.", 1.5,
          "SELECT year, COUNT(*) AS movies\nFROM movies\nWHERE year >= 2000\nGROUP BY year\nHAVING COUNT(*) > 10000\nORDER BY year;",
          fu=["where_having", "group_by"])


def sql_pcards():
    d = "pcards"
    sql_q(d, ["count"], "What is the total number of P-card transactions? Label the column TotalTrans.", 0.5,
          "SELECT COUNT(*) AS TotalTrans FROM pcards;")
    sql_q(d, ["where", "count"], "How many transactions are $5,000 or more? Label the column TotalTransGT5k.", 1,
          "SELECT COUNT(*) AS TotalTransGT5k FROM pcards WHERE Amount >= 5000;",
          custom_fu=[("Why is 5,000 an interesting threshold for an auditor?", "It is OSU's single-transaction limit, so "
                      "transactions at or above it may violate the control.")])
    sql_q(d, ["where", "sum"], "What is the total dollar amount of returns from January to March 2014? Label it TotalReturns2014Q1.", 1,
          "SELECT ROUND(SUM(Amount), 2) AS TotalReturns2014Q1\nFROM pcards\nWHERE Amount < 0 AND Year = 2014 AND Month BETWEEN 1 AND 3;",
          fu=["returns"])
    sql_q(d, ["group by"], "How many transactions are there per year, most recent year first?", 1,
          "SELECT Year, COUNT(*) AS TotalTrans FROM pcards GROUP BY Year ORDER BY Year DESC;", fu=["group_by"])
    for y in [2013, 2014]:
        sql_q(d, ["group by", "having"],
              f"List cardholders with more than 100 transactions in {y}, most transactions first. Label the count NumTrans.", 1.5,
              f"SELECT FullName, COUNT(*) AS NumTrans\nFROM pcards\nWHERE Year = {y}\nGROUP BY FullName\nHAVING COUNT(*) > 100\nORDER BY NumTrans DESC;",
              fu=["where_having", "group_by"])
    sql_q(d, ["group by", "having"],
          "In 2014, who returned more than $1,000 of goods? Show ReturnedGoodsValue and ReturnedGoodsCount, largest returns first.", 2,
          "SELECT FullName, ROUND(SUM(Amount), 2) AS ReturnedGoodsValue, COUNT(*) AS ReturnedGoodsCount\nFROM pcards\n"
          "WHERE Year = 2014 AND Amount < 0\nGROUP BY FullName\nHAVING SUM(Amount) < -1000\nORDER BY ReturnedGoodsValue;",
          fu=["returns", "where_having"])
    sql_q(d, ["calculated column", "group by"],
          "With a 4.5% state sales tax, how much tax did OSU avoid each year? Show Year, total spent and SalesTaxSaved, most recent first.",
          1.5, "SELECT Year, ROUND(SUM(Amount), 2) AS TotalSpent, ROUND(SUM(Amount) * 0.045, 2) AS SalesTaxSaved\n"
               "FROM pcards\nGROUP BY Year\nORDER BY Year DESC;", fu=["rounding", "group_by"])
    sql_q(d, ["case when"],
          "Rank 2014 returns by risk: high if the return is $1,000 or more, medium if $500–999.99, low otherwise. How many in each group?",
          2, "SELECT CASE WHEN Amount <= -1000 THEN 'High'\n            WHEN Amount <= -500 THEN 'Medium'\n            ELSE 'Low' END AS RiskRanking,\n"
             "       COUNT(*) AS returns\nFROM pcards\nWHERE Year = 2014 AND Amount < 0\nGROUP BY RiskRanking;",
          fu=["case_when", "returns"])
    sql_q(d, ["case when", "sum"],
          "OSU would earn 0.75% on Amazon.com purchases of $500 or more and 0.50% on smaller ones. How much would it have earned in 2014? Label it AmazonEarnings.",
          2, "SELECT ROUND(SUM(CASE WHEN Amount >= 500 THEN Amount * 0.0075 ELSE Amount * 0.005 END), 2) AS AmazonEarnings\n"
             "FROM pcards\nWHERE Year = 2014 AND Vendor = 'Amazon.com';", fu=["case_when"],
          custom_fu=[("Should returns be included?", "Returns reduce the amount spent, so including them (negative amounts) "
                      "reduces earnings; excluding them would overstate what Amazon pays. State the choice.")])
    sql_q(d, ["subquery"], "How many 2014 transactions are larger than the average 2014 transaction?", 1.5,
          "SELECT COUNT(*) AS above_average\nFROM pcards\nWHERE Year = 2014\n  AND Amount > (SELECT AVG(Amount) FROM pcards WHERE Year = 2014);",
          fu=["subquery", "outlier_avg"])
    sql_q(d, ["subquery", "join"],
          "For vendors used in both 2013 and 2014, how much more or less was spent in 2014? Show the five largest increases (DiffSpending).", 2,
          "SELECT a.Vendor, ROUND(a.total - b.total, 2) AS DiffSpending\nFROM (SELECT Vendor, SUM(Amount) AS total FROM pcards WHERE Year = 2014 GROUP BY Vendor) a\n"
          "JOIN (SELECT Vendor, SUM(Amount) AS total FROM pcards WHERE Year = 2013 GROUP BY Vendor) b ON b.Vendor = a.Vendor\n"
          "ORDER BY DiffSpending DESC\nLIMIT 5;", fu=["subquery", "join"])
    sql_q(d, ["subquery", "calculated column"],
          "Calculate the percentage change in the number of transactions for 2012, 2013 and 2014 relative to 2011, rounded to two decimals.", 2,
          "SELECT Year, ROUND((COUNT(*) - (SELECT COUNT(*) FROM pcards WHERE Year = 2011)) * 100.0 /\n"
          "       (SELECT COUNT(*) FROM pcards WHERE Year = 2011), 2) AS PercDiffFrom2011\nFROM pcards\nWHERE Year BETWEEN 2012 AND 2014\nGROUP BY Year;",
          fu=["subquery", "rounding"], custom_fu=[("Why multiply by 100.0 and not 100?",
                                                   "Integer division in SQLite drops decimals; 100.0 forces decimal arithmetic.")])
    sql_q(d, ["internal control", "group by", "having"],
          "Control test: which cardholders spent more than $50,000 in 2014? Largest first.", 1.5,
          "SELECT FullName, ROUND(SUM(Amount), 2) AS TotalSpent\nFROM pcards\nWHERE Year = 2014\nGROUP BY FullName\n"
          "HAVING SUM(Amount) > 50000\nORDER BY TotalSpent DESC;", fu=["where_having"],
          custom_fu=[("Does a row in this result prove a violation?", "No. It flags a potential violation; the cardholder may "
                      "have an approved higher limit, so it needs follow-up.")])
    sql_q(d, ["internal control", "group by", "having"],
          "Control test: list cardholder-months in 2014 where someone spent more than $10,000. How many are there?", 1.5,
          "SELECT FullName, Month, ROUND(SUM(Amount), 2) AS TotalSpent\nFROM pcards\nWHERE Year = 2014\n"
          "GROUP BY FullName, Month\nHAVING SUM(Amount) > 10000\nORDER BY Month, TotalSpent DESC;",
          answer=lambda df: f"{len(df)} cardholder-months.", fu=["where_having", "group_by"])
    sql_q(d, ["internal control", "where"], "Control test: how many 2014 transactions exceed the $5,000 single-transaction limit?", 1,
          "SELECT COUNT(*) AS over_limit FROM pcards WHERE Year = 2014 AND Amount > 5000;")
    sql_q(d, ["internal control", "group by", "having"],
          "Split purchases: find 2014 cases where the same cardholder bought from the same vendor on the same day in more than one "
          "transaction totalling over $5,000. How many cases?", 2,
          "SELECT FullName, Vendor, TransactionDate, COUNT(*) AS transactions, ROUND(SUM(Amount), 2) AS total\nFROM pcards\n"
          "WHERE Year = 2014\nGROUP BY FullName, Vendor, TransactionDate\nHAVING COUNT(*) > 1 AND SUM(Amount) > 5000\nORDER BY TransactionDate;",
          answer=lambda df: f"{len(df)} cases.", fu=["control_split", "where_having"])
    sql_q(d, ["forensic", "group by", "having"],
          "Possible duplicate payments: same day, vendor, cardholder and amount in 2014, excluding returns. How many groups of duplicates?", 2,
          "SELECT TransactionDate, Vendor, FullName, Amount, COUNT(*) AS times\nFROM pcards\nWHERE Year = 2014 AND Amount > 0\n"
          "GROUP BY TransactionDate, Vendor, FullName, Amount\nHAVING COUNT(*) > 1\nORDER BY TransactionDate, Vendor;",
          answer=lambda df: f"{len(df)} groups.", fu=["where_having"],
          custom_fu=[("Why are these only possible duplicates?", "Two identical purchases on the same day can be legitimate, "
                      "e.g. two identical items bought separately; they need to be checked against receipts.")])
    sql_q(d, ["forensic", "string functions", "group by"],
          "Benford's law: show the percentage of 2014 transactions of $1 or more that start with each digit 1–9, rounded to three decimals.", 2,
          "SELECT SUBSTR(CAST(Amount AS TEXT), 1, 1) AS digit,\n"
          "       ROUND(COUNT(*) * 100.0 / (SELECT COUNT(*) FROM pcards WHERE Year = 2014 AND Amount >= 1), 3) AS pct\n"
          "FROM pcards\nWHERE Year = 2014 AND Amount >= 1\nGROUP BY digit\nORDER BY digit;",
          answer=lambda df: f"Digit 1: {df.iat[0, 1]}%, digit 9: {df.iat[-1, 1]}% (Benford expects about 30.1% and 4.6%).",
          fu=["benford"])
    sql_q(d, ["forensic", "where"],
          "Round-number test: how many 2014 transactions are four-digit whole amounts ending in 000 (e.g. 2000.00)?", 1.5,
          "SELECT COUNT(*) AS round_amounts\nFROM pcards\nWHERE Year = 2014 AND Amount BETWEEN 1000 AND 9999 AND Amount % 1000 = 0;",
          fu=["round_numbers"])
    for y in [2012, 2014]:
        sql_q(d, ["group by", "order by"], f"Which five vendors received the most money in {y}?", 1,
              f"SELECT Vendor, ROUND(SUM(Amount), 2) AS TotalSpent\nFROM pcards\nWHERE Year = {y}\nGROUP BY Vendor\n"
              "ORDER BY TotalSpent DESC\nLIMIT 5;", fu=["group_by", "order_limit"])


# ==========================================================================
# Data interpretation: synthetic regression exams
CONTEXTS = [
    # outcome, outcome unit, x name, x unit, x range, d name, d0 label, d1 label, scale
    ("Daily sales", "daily sales (USD)", "Temperature", "maximum temperature (°F)", (20, 95), "Game day", "a day without a home game", "a home game day", 40),
    ("Daily sales", "daily sales (USD)", "Sales one year ago", "sales on the same day last year (USD)", (800, 2500), "Game day", "a day without a game", "a game day", 0.6),
    ("Monthly utility cost", "monthly utility cost (USD)", "Machine hours", "machine hours per month", (200, 900), "New machine", "a plant with old machines", "a plant with new machines", 2.5),
    ("Audit fee", "audit fee (USD thousand)", "Client revenue", "client revenue (USD million)", (10, 400), "Big 4 auditor", "a client audited by a non-Big 4 firm", "a client audited by a Big 4 firm", 0.8),
    ("Invoice processing time", "processing time per invoice (minutes)", "Invoice lines", "number of lines on the invoice", (1, 40), "Automated workflow", "an invoice processed manually", "an invoice processed in the automated workflow", 1.2),
    ("Overtime hours", "overtime hours per week", "Orders", "orders received per week", (100, 600), "Peak season", "an off-season week", "a peak-season week", 0.05),
    ("Monthly P-card spending", "monthly P-card spending (USD)", "Employees", "number of employees in the department", (5, 80), "Research department", "an administrative department", "a research department", 60),
    ("Days sales outstanding", "days sales outstanding", "Credit limit", "customer credit limit (USD thousand)", (5, 100), "Reminder system", "a customer without automatic reminders", "a customer with automatic reminders", 0.3),
    ("Bakery energy cost", "daily energy cost (EUR)", "Oven hours", "oven operating hours per day", (2, 16), "Efficient oven", "a bakery with a conventional oven", "a bakery with an efficient oven", 15),
    ("Delivery cost", "delivery cost per order (DKK)", "Distance", "delivery distance (km)", (1, 30), "Electric van", "a delivery with a diesel van", "a delivery with an electric van", 3),
    ("Employee turnover", "annual turnover (%)", "Average salary", "average salary (DKK thousand per month)", (25, 60), "Remote work allowed", "a company without remote work", "a company with remote work", 0.4),
    ("Hotel revenue", "daily room revenue (EUR)", "Occupied rooms", "number of occupied rooms", (20, 150), "Conference day", "a day without a conference", "a conference day", 90),
    ("Payroll cost", "monthly payroll cost (USD thousand)", "Headcount", "number of employees", (10, 120), "Union contract", "a site without a union contract", "a site with a union contract", 4.5),
    ("Write-offs", "bad debt write-offs (USD thousand)", "Receivables", "accounts receivable (USD million)", (1, 25), "Credit check", "a branch without credit checks", "a branch with credit checks", 3),
    ("Website orders", "daily online orders", "Ad spend", "daily advertising spend (USD hundred)", (0, 50), "Discount campaign", "a day without a discount campaign", "a discount campaign day", 6),
    ("Canteen sales", "daily canteen sales (DKK)", "Staff on site", "employees on site", (50, 400), "Friday", "Monday to Thursday", "a Friday", 18),
    ("Maintenance cost", "monthly maintenance cost (USD)", "Vehicle age", "average vehicle age (years)", (1, 12), "Leased fleet", "an owned fleet", "a leased fleet", 400),
    ("Consulting hours", "billable hours per consultant per month", "Clients", "number of active clients", (1, 15), "Senior consultant", "a junior consultant", "a senior consultant", 7),
    ("Ice cream sales", "daily ice cream sales (USD)", "Temperature", "maximum temperature (°C)", (10, 35), "Weekend", "a weekday", "a weekend day", 30),
    ("Inventory shrinkage", "monthly shrinkage (USD)", "Store size", "store size (hundred m²)", (5, 40), "Security tags", "a store without security tags", "a store with security tags", 50),
]


def nice(v):
    return int(v) if float(v).is_integer() else round(v, 2)


def sig2(v):
    """Round to two significant figures (e.g. 10.08 -> 10, 0.4719 -> 0.47)."""
    if v == 0:
        return 0
    mag = 10 ** (math.floor(math.log10(abs(v))) - 1)
    return nice(round(round(v / mag) * mag, 6))


def num(v):
    v = nice(v)
    return f"{v:,}" if isinstance(v, int) else f"{v:,.2f}".rstrip("0").rstrip(".")


def regression_exams():
    rng = random.Random(42)
    exams = []
    pvals_sig = [0.001, 0.003, 0.008, 0.012, 0.021, 0.034, 0.041]
    pvals_ns = [0.067, 0.082, 0.115, 0.19, 0.26, 0.31, 0.44]
    for i, (yname, yunit, xname, xunit, (lo, hi), dname, d0, d1, sc) in enumerate(CONTEXTS, start=1):
        eid = f"REG{i:03d}"

        def coef(base, spread=0.5):
            # random coefficient around sc * base, rounded to two significant figures
            return sig2(sc * base * (1 + rng.uniform(-spread, spread)))

        m_unit = re.search(r"\(([^)]*)\)", yunit)
        unit = ("%" if m_unit.group(1) == "%" else f" {m_unit.group(1)}") if m_unit else ""

        b0 = coef(5 if sc > 1 else 20, 0.4)
        b1 = coef(1)
        b2 = coef(3) * (-1 if rng.random() < 0.5 else 1)
        variables = {"y": {"name": yname, "unit": yunit},
                     "x": {"name": xname, "unit": xunit, "range": [lo, hi]},
                     "d": {"name": dname, "ref": d0, "alt": d1}}
        qs = []
        x = rng.choice([v for v in range(lo, hi + 1) if v % (5 if hi - lo > 30 else 1) == 0])
        dv = rng.choice([0, 1])
        if b0 + b1 * x + b2 * dv <= 0:
            b2 = -b2
        pred = nice(round(b0 + b1 * x + b2 * dv, 6))
        qs.append({
            "id": f"{eid}-P", "type": "prediction",
            "prompt": f"Predict {yname.lower()} for {d1 if dv else d0} with {xname.lower()} = {num(x)}.",
            "equation": f"Predicted {yname.lower()} = b₀ + b₁[{xname}] + b₂[{dname}]",
            "terms": [["b₀", "Intercept", b0, rng.choice(pvals_sig)], ["b₁", xname, b1, rng.choice(pvals_sig + pvals_ns)],
                      ["b₂", dname, b2, rng.choice(pvals_sig + pvals_ns)]],
            "answer": f"Insert {xname} = {num(x)} and {dname} = {dv}: {num(b0)} + ({num(b1)} × {num(x)}) + ({num(b2)} × {dv}) "
                      f"= {num(pred)}{unit}.",
            "followups": [{"question": "Is it safe to use this model for any value of the predictor?",
                           "keyPoints": f"Only within the observed range ({num(lo)}–{num(hi)}); outside it the prediction is "
                                        "an extrapolation the data cannot support."},
                          {"question": "How confident are you in this prediction?",
                           "keyPoints": "A point prediction has uncertainty: look at R-squared, the standard error and "
                                        "prediction intervals, and whether important variables are missing."}],
        })
        a0, a1 = coef(6 if sc > 1 else 25, 0.4), coef(1)
        p_a1 = rng.choice(pvals_sig + pvals_ns)
        sig = p_a1 < 0.05
        qs.append({
            "id": f"{eid}-S", "type": "slope",
            "prompt": f"Interpret the coefficient on {xname.lower()}. Is it statistically significant?",
            "equation": f"Predicted {yname.lower()} = a₀ + a₁[{xname}]",
            "terms": [["a₀", "Intercept", a0, rng.choice(pvals_sig + pvals_ns)], ["a₁", xname, a1, p_a1]],
            "answer": f"A one-unit increase in {xunit} is associated with a predicted {yname.lower()} that is "
                      f"{num(abs(a1))}{unit} {'higher' if a1 > 0 else 'lower'} on average. The p-value is {p_a1}, which is {'below' if sig else 'above'} 0.05, so "
                      f"the coefficient is {'' if sig else 'not '}statistically significant at the 5% level.",
            "followups": [{"question": "Does this coefficient show that the predictor causes the outcome?",
                           "keyPoints": "No. It is an association; omitted variables or reverse causality could explain it."},
                          {"question": "What does the p-value tell you, in plain words?",
                           "keyPoints": "How likely an estimate this far from zero is if the true coefficient were zero; a "
                                        "small p-value is evidence of a relationship."}],
        })
        kind = ["quadratic", "dummy", "rsquared"][i % 3]
        if kind == "quadratic":
            c0, c1 = coef(5 if sc > 1 else 20, 0.4), coef(1)
            c2 = round(c1 * rng.uniform(-0.05, 0.05), 3) or 0.01
            p2 = rng.choice(pvals_sig + pvals_ns)
            sig = p2 < 0.05
            qs.append({
                "id": f"{eid}-Q", "type": "quadratic",
                "prompt": f"What do you learn from the p-value of the {xname.lower()} squared term?",
                "equation": f"Predicted {yname.lower()} = c₀ + c₁[{xname}] + c₂[{xname}]²",
                "terms": [["c₀", "Intercept", c0, rng.choice(pvals_sig)], ["c₁", xname, c1, rng.choice(pvals_sig)],
                          ["c₂", f"{xname}²", c2, p2]],
                "answer": f"The p-value of the squared term is {p2}, which is {'below' if sig else 'above'} 0.05. "
                          + ("The squared term is statistically significant, so there is evidence that the relationship is "
                             f"nonlinear: the effect of {xname.lower()} {'increases' if c2 > 0 else 'decreases'} as {xname.lower()} grows."
                             if sig else "There is no significant evidence of a nonlinear relationship; a straight line may be adequate."),
                "followups": [{"question": "Why would you add a squared term to a regression?",
                               "keyPoints": "To allow the effect of the predictor to change with its level, i.e. a curved relationship."}],
            })
        elif kind == "dummy":
            e0, e1, e2 = coef(5 if sc > 1 else 20, 0.4), coef(1), coef(3)
            e2 = -e2 if rng.random() < 0.5 else e2
            p2 = rng.choice(pvals_sig + pvals_ns)
            sig = p2 < 0.05
            qs.append({
                "id": f"{eid}-D", "type": "dummy",
                "prompt": f"Interpret the coefficient on {dname}. Is {yname.lower()} different for {d1}?",
                "equation": f"Predicted {yname.lower()} = e₀ + e₁[{xname}] + e₂[{dname}]",
                "terms": [["e₀", "Intercept", e0, rng.choice(pvals_sig)], ["e₁", xname, e1, rng.choice(pvals_sig)],
                          ["e₂", dname, e2, p2]],
                "answer": f"Holding {xname.lower()} constant, predicted {yname.lower()} is {num(abs(e2))}{unit} "
                          f"{'higher' if e2 > 0 else 'lower'} for {d1} than for {d0} (the reference group). With p = {p2} the difference is "
                          f"{'' if sig else 'not '}statistically significant at the 5% level.",
                "followups": [{"question": "What is the reference group, and why does the model only have one dummy for two groups?",
                               "keyPoints": f"{d0[0].upper() + d0[1:]} (dummy = 0). Its level is in the intercept; a second dummy would "
                                            "duplicate information (the dummy variable trap)."}],
            })
        else:
            r2 = round(rng.uniform(0.12, 0.85), 2)
            qs.append({
                "id": f"{eid}-R", "type": "rsquared",
                "prompt": f"The model has an R-squared of {r2}. What does that tell you, and is the model useful for prediction?",
                "equation": f"Predicted {yname.lower()} = b₀ + b₁[{xname}] + b₂[{dname}]",
                "terms": qs[0]["terms"],
                "answer": f"{int(r2 * 100)}% of the variation in {yname.lower()} is explained by {xname.lower()} and "
                          f"{dname.lower()}. {'Most' if r2 >= 0.5 else 'Much'} of the variation is "
                          f"{'explained, so predictions are reasonably precise' if r2 >= 0.5 else 'unexplained, so individual predictions will be uncertain'}; "
                          "a low R-squared does not make significant coefficients wrong.",
                "followups": [{"question": "Can R-squared go down when you add a variable?",
                               "keyPoints": "No, ordinary R-squared never decreases when a variable is added; adjusted R-squared "
                                            "penalises variables that add little."}],
            })
        d0c, d1c, d2c = coef(5 if sc > 1 else 20, 0.4), coef(1), coef(3)
        d2c = -d2c if rng.random() < 0.5 else d2c
        d3c = sig2(d1c * rng.uniform(0.1, 0.4) * (-1 if rng.random() < 0.5 else 1))
        slope1 = nice(round(d1c + d3c, 6))
        zero_out = lo > 0
        qs.append({
            "id": f"{eid}-I", "type": "interaction",
            "prompt": f"Interpret all coefficients: the intercept, {xname}, {dname} and {xname} × {dname}.",
            "equation": f"Predicted {yname.lower()} = d₀ + d₁[{xname}] + d₂[{dname}] + d₃([{xname}]×[{dname}])",
            "terms": [["d₀", "Intercept", d0c, rng.choice(pvals_sig)], ["d₁", xname, d1c, rng.choice(pvals_sig)],
                      ["d₂", dname, d2c, rng.choice(pvals_sig + pvals_ns)], ["d₃", f"{xname}×{dname}", d3c, rng.choice(pvals_sig + pvals_ns)]],
            "answer": (f"Intercept ({num(d0c)}): predicted {yunit} for {d0} when {xname.lower()} is 0.\n"
                       f"{xname} ({num(d1c)}): for {d0}, one more unit of {xname.lower()} changes predicted {yname.lower()} by {num(d1c)}.\n"
                       f"{dname} ({num(d2c)}): at {xname.lower()} = 0, {d1} differs from {d0} by {num(d2c)}; because of the "
                       f"interaction this gap is not constant.\nInteraction ({num(d3c)}): for {d1} the slope of {xname.lower()} is "
                       f"{num(abs(d3c))} {'higher' if d3c > 0 else 'lower'}, i.e. {num(d1c)} + ({num(d3c)}) = {num(slope1)}.\n"
                       f"Group equations: {dname} = 0: {num(d0c)} + {num(d1c)} × {xname}; {dname} = 1: {num(nice(round(d0c + d2c, 6)))} + "
                       f"{num(slope1)} × {xname}."
                       + (f"\nZero is outside the observed range ({num(lo)}–{num(hi)}), so the intercept and the gap at zero have "
                          "little practical meaning." if zero_out else "")),
            "followups": [{"question": f"How big is the difference between the two groups at {xname.lower()} = {num(x)}?",
                           "keyPoints": f"{num(d2c)} + ({num(d3c)} × {num(x)}) = {num(nice(round(d2c + d3c * x, 6)))}."},
                          {"question": "Why include an interaction term at all?",
                           "keyPoints": "Because the effect of one variable may depend on the other, e.g. sales may react "
                                        "differently to last year's sales on game days."}],
        })
        exams.append({"id": eid, "title": f"{yname}", "variables": variables, "questions": qs})
    return exams


# ==========================================================================
def build_exams(questions):
    rng = random.Random(7)
    excel_ds = [k for k, v in DATASETS.items() if v["subject"] == "Excel"]
    sql_ds = [k for k, v in DATASETS.items() if v["subject"] == "SQL"]
    by_ds = {}
    for q in questions:
        by_ds.setdefault(q["dataset"], []).append(q)
    exams = []
    n = 1
    for rnd in range(4):
        for e in excel_ds:
            for s in sql_ds:
                qe = rng.sample(by_ds[e], 3)
                qs = rng.sample(by_ds[s], 3)
                exams.append({"id": f"E{n:03d}", "datasets": [e, s], "minutes": 8,
                              "questions": [q["id"] for q in qe + qs]})
                n += 1
    return exams


def publish_files():
    """Copy the data files students download into public/files and return their download info per dataset."""
    import shutil
    import zipfile
    FILES_OUT.mkdir(parents=True, exist_ok=True)
    out = {}
    for key, d in DATASETS.items():
        entries = []
        for name, fkey in d["files"]:
            src = FILES[fkey]
            if fkey in EXTERNAL:
                entries.append({"name": name, "url": EXTERNAL[fkey], "bytes": src.stat().st_size, "external": True})
                continue
            if fkey in ZIPPED:
                name = name + ".zip"
                dst = FILES_OUT / name
                if not dst.exists() or dst.stat().st_mtime < src.stat().st_mtime:
                    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
                        z.write(src, src.name)
            else:
                dst = FILES_OUT / name
                if not dst.exists() or dst.stat().st_size != src.stat().st_size:
                    shutil.copyfile(src, dst)
            size = dst.stat().st_size
            assert size < 25 * 2**20, f"{name} is larger than Cloudflare's 25 MiB limit"
            entries.append({"name": name, "url": f"files/{name}", "bytes": size, "zipped": fkey in ZIPPED})
        out[key] = entries
    return out


def main():
    excel_nyc()
    excel_balance()
    excel_plant()
    excel_journal()
    excel_pay15()
    excel_pay16()
    sql_chinook()
    sql_songs()
    sql_movies()
    sql_pcards()
    for i, q in enumerate(QUESTIONS, start=1):
        q["id"] = f"Q{i:03d}"
        QUESTIONS[i - 1] = {"id": q.pop("id"), **q}
    OUT.mkdir(parents=True, exist_ok=True)
    files = publish_files()
    datasets = {k: {**{kk: vv for kk, vv in v.items() if kk != "files"}, "files": files[k]}
                for k, v in DATASETS.items()}
    exams = build_exams(QUESTIONS)
    reg = regression_exams()
    bundle = {"datasets": datasets, "questions": QUESTIONS, "exams": exams, "regression": reg}
    for name, obj in bundle.items():
        (OUT / f"{name}.json").write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    # data.js lets the site load the bank with a plain <script> tag, so index.html also works when opened
    # directly from the folder (browsers block fetch() of local JSON files).
    (OUT / "data.js").write_text("window.EXAM_DATA = " + json.dumps(bundle, ensure_ascii=False) + ";\n", encoding="utf-8")
    counts = pd.Series([q["dataset"] for q in QUESTIONS]).value_counts()
    print(counts.to_string())
    print(f"{len(QUESTIONS)} questions, {len(exams)} data manipulation exams, {len(reg)} regression exams")


if __name__ == "__main__":
    main()
