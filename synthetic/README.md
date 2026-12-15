# Synthetic EGI accounting data

| Script | What it does | Input | Output |
|---|---|---|---|
| `generate_synthetic.py` | Makes the dataset bigger | `egi-accounting.csv` | `egi-accounting-x5-daily.csv` |
| `preview_synthetic.py` | Shows the result as charts | A generated CSV | `egi-accounting-x5-daily.html` |

Both need only Python 3, with nothing to install. Run them from the `pear-loader/` folder.

## generate_synthetic.py

Extends the real data into the future until it has x5, x10, x100, ... as many rows.

```bash
python3 generate_synthetic.py
```

It asks how many times to grow the data, and whether the new rows should be
daily or hourly. Hourly reaches the target in fewer future years, so it suits
large sizes such as x100.

**How it works**

1. **Keeps the real data.** The original rows are copied unchanged.
2. **Finds the active series.** A series is one combination of site, VO, CE and
   the other descriptive columns. Only series with data in the last 12 real
   months continue.
3. **Creates each future month.** It copies the same calendar month from the
   last real year and changes it by a random amount, up to 20% up or down.
4. **Splits the month into days or hours.** The parts add up exactly to the
   month's total.
5. **Stops at the target.** The last month is always completed, so the file
   ends up slightly bigger than asked.

**Example:** a series had 1,000 jobs in November 2025. For November 2026 the
script might pick +5%, giving 1,050 jobs, and share them over the 30 days. Those
30 daily rows add up to exactly 1,050.

**Good to know**

- The random numbers use a fixed seed, so the same input and choices always
  give the same file.
- It prints the totals of the synthetic rows, to compare with each database
  after loading.
- A series with few jobs gets few rows: 3 jobs in a month give at most 3 rows.
- CPU efficiency (`raw_cpu_eff`) is a ratio, so it is recalculated for each row.
  It should not be added up.
- The data is for testing, not forecasting. It repeats the last real year,
  including any errors in it, and does not predict growth.

## preview_synthetic.py

Turns a generated CSV into a web page, to check it without opening a huge file.

```bash
python3 preview_synthetic.py
```

It asks which generated file to use, reads it once and only keeps running
totals, so it needs little memory. Open the `.html` file it creates in any
browser.

At the top of the page, choose a site and a measure: jobs, CPU hours, wall-clock
hours or VMs. The list has all sites combined, plus the 30 with the most CPU time.

| Part of the page | What it shows | What to look for |
|---|---|---|
| Every month | Real data in blue, synthetic in orange | Orange repeats the last real year |
| Each calendar month | Synthetic months against the real month they copy | Orange stays inside the grey ±20% box |
| Inside the first synthetic month | The daily or hourly values | They add up to the month's total |
| Table | The numbers behind the second chart | Small differences from the real year |

The page is a visual check and uses rounded numbers. For exact checks, use the
totals printed by `generate_synthetic.py`.