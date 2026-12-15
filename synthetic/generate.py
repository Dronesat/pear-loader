import csv
import io
import os
import random
import shutil
from calendar import monthrange
from collections import Counter, defaultdict
from datetime import datetime, timezone
from itertools import accumulate
from pathlib import Path

from pear_loader.dataset import Dataset

SEED = 42
VARIATION = 0.2      # each new month is within +/-20% of the real month it copies
CPU_JITTER = 0.1     # lets CPU efficiency differ a little from row to row
MICRO = 10**6        # hours are handled as whole millionths, so sums stay exact
HOUR_NS = 3600 * 10**9
MAX_YEAR = 2261      # nanosecond timestamps overflow a 64-bit integer in 2262

PERIODS_PER_DAY = {"daily": 1, "hourly": 24}

COUNTS = ["cpu_core_count", "disk_used", "job_count", "memory_used",
          "network_in", "network_out", "vm_count"]
WALL_HOURS = ["raw_wc_time", "raw_wc_work"]
CPU_HOURS = ["raw_cpu_time", "raw_cpu_work"]
MEASURES = COUNTS + WALL_HOURS + CPU_HOURS


def split(total, weights):
    """Split a whole number into whole parts, by weight, that add up exactly to total"""
    n = len(weights)
    # When there is enough to go round, every part gets at least 1
    base = 1 if total >= n else 0
    rest = total - base * n
    running = list(accumulate(weights))
    scale = rest / running[-1]
    # Round the running total, not each part, so rounding errors can't build up
    edges = [0, *(int(r * scale) for r in running[:-1]), rest]
    return [base + b - a for a, b in zip(edges, edges[1:])]


def hours_text(micro):
    """Write a whole number of millionths as an exact decimal, e.g. 1500000 -> 1.500000"""
    if micro == 0:
        return "0"
    whole, part = divmod(abs(micro), MICRO)
    return f"{'-' if micro < 0 else ''}{whole}.{part:06d}"


class Generator:
    """Extends the real CSV with synthetic daily or hourly rows"""

    def __init__(self, csv_file):
        self.csv_file = Path(csv_file)
        self._read_history()

    def _read_history(self):
        """Count the real rows and keep the last 12 months as templates"""
        by_month = defaultdict(list)
        with open(self.csv_file, newline="") as f:
            reader = csv.reader(f)
            self.col = {name: i for i, name in enumerate(next(reader))}
            self.rows = 0
            for row in reader:
                self.rows += 1
                by_month[int(row[self.col["time"]])].append(row)
                if len(by_month) > 12:
                    del by_month[min(by_month)]  # only the newest months are needed

        last = datetime.fromtimestamp(max(by_month) // 10**9, timezone.utc)
        self.last_month = last.year * 12 + last.month - 1  # months since year 0
        # A series with no row in these 12 months has no template, so it stays stopped
        self.templates = defaultdict(list)
        for time, rows in by_month.items():
            month = datetime.fromtimestamp(time // 10**9, timezone.utc)
            if month.year * 12 + month.month - 1 > self.last_month - 12:
                self.templates[month.month] = rows

    def _activity(self, row):
        """Jobs (grid) or VMs (cloud) in a row: the most periods it can be spread over"""
        return max(1, int(row[self.col["job_count"]] or row[self.col["vm_count"]] or 1))

    def last_year(self, target, per_day):
        """Estimate the year in which the data reaches target rows"""
        year_rows = sum(
            min(self._activity(row), monthrange(2027, month)[1] * per_day)
            for month, rows in self.templates.items() for row in rows
        )
        return int((self.last_month + 1) / 12 + (target - self.rows) / year_rows)

    def _month_rows(self, month_index, per_day, totals):
        """Return one synthetic month as CSV text, in time order, and its row count"""
        year, month = month_index // 12, month_index % 12 + 1
        periods = monthrange(year, month)[1] * per_day
        start = int(datetime(year, month, 1, tzinfo=timezone.utc).timestamp()) * 10**9
        step = 24 // per_day * HOUR_NS
        times = [str(start + p * step) for p in range(periods)]

        # One buffer per period, because series are generated one after the other
        buffers = [io.StringIO() for _ in range(periods)]
        writers = [csv.writer(b, lineterminator="\n") for b in buffers]

        # One seed per month. Only rng.random() is used: it is the one method Python
        # promises will give the same numbers in every version
        rng = random.Random(f"{SEED}-{year}-{month}")
        col, written = self.col, 0
        for template in self.templates[month]:
            change = 1 - VARIATION + 2 * VARIATION * rng.random()
            month_total = {}
            for name in MEASURES:
                value = template[col[name]]
                if value == "":
                    continue  # grid rows have no VM columns, cloud rows have no job_count
                if name in COUNTS:
                    value = int(value)
                    # A job or VM count of 1 must not be rounded down to nothing
                    month_total[name] = round(value * change) or min(value, 1)
                else:
                    month_total[name] = round(float(value) * change * MICRO)

            # Like the real data, a row only exists if it has at least one job or VM,
            # so a month with 3 jobs gives at most 3 rows
            weights = [0.5 + rng.random() for _ in range(periods)]
            activity = max(1, month_total.get("job_count", month_total.get("vm_count", 1)))
            active = range(periods)
            if activity < periods:
                active = sorted(sorted(active, key=weights.__getitem__)[-activity:])
                weights = [weights[p] for p in active]

            # Keep efficiency at exactly 1 where the real month has it (most cloud rows)
            cpu_weights = weights
            if month_total["raw_cpu_time"] != month_total["raw_wc_time"]:
                cpu_weights = [w * (1 + CPU_JITTER * (rng.random() - 0.5)) for w in weights]

            parts = {name: split(total, cpu_weights if name in CPU_HOURS else weights)
                     for name, total in month_total.items()}
            # Efficiency is a ratio, so it is recalculated for each row, not split
            efficiency = [cpu / wall if wall else 0 for cpu, wall
                          in zip(parts["raw_cpu_time"], parts["raw_wc_time"])]
            columns = [(col["time"], [times[p] for p in active]), (col["raw_cpu_eff"], efficiency)]
            for name, values in parts.items():
                totals[name] += month_total[name]
                columns.append((col[name], values if name in COUNTS
                                else [hours_text(v) for v in values]))

            row = template.copy()
            for i, p in enumerate(active):
                for c, values in columns:
                    row[c] = values[i]
                writers[p].writerow(row)
            written += len(active)
        return "".join(b.getvalue() for b in buffers), written

    def generate(self, factor, granularity):
        """Write real history + whole synthetic months until factor x the real row count"""
        target = self.rows * factor
        output = self.csv_file.with_name(f"{self.csv_file.stem}-x{factor}-{granularity}.csv")
        partial = output.with_suffix(".partial.csv")  # an interrupted run never looks finished
        shutil.copyfile(self.csv_file, partial)  # the real rows, byte for byte

        rows, month, totals = self.rows, self.last_month, Counter()
        with open(partial, "a", newline="") as f:
            while rows < target:
                month += 1
                text, written = self._month_rows(month, PERIODS_PER_DAY[granularity], totals)
                f.write(text)
                rows += written
                print(f"\r{month // 12}-{month % 12 + 1:02d}: {rows:,} / {target:,} rows",
                      end="", flush=True)
        os.replace(partial, output)

        print(f"\nCreated {output}: {rows:,} rows ({rows / self.rows:.2f}x), "
              f"{output.stat().st_size / 1024**3:.2f} GB")
        print(f"Synthetic rows: {rows - self.rows:,}. Their totals, to check each database against:")
        for name in MEASURES:
            total = totals[name] if name in COUNTS else hours_text(totals[name])
            print(f"  {name:<15} {total}")


def ask_factor():
    """Keep asking until the user types a whole number of at least 2, e.g. 5 or x5"""
    while True:
        answer = input("How many times to grow the data (e.g. x5, x10, x100): ")
        answer = answer.strip().lower().removeprefix("x")
        if answer.isdecimal() and int(answer) >= 2:
            return int(answer)
        print("Please enter a whole number of at least 2")


def ask_granularity(generator, factor):
    """Ask for daily or hourly rows, showing how far into the future each one goes"""
    years = {name: generator.last_year(generator.rows * factor, per_day)
             for name, per_day in PERIODS_PER_DAY.items()}
    options = {str(i): name for i, name in enumerate(PERIODS_PER_DAY, start=1)
               if years[name] < MAX_YEAR}
    if not options:
        raise SystemExit(f"x{factor} is too large: timestamps would go past {MAX_YEAR}")
    for key, name in options.items():
        print(f"{key}. {name} (data runs until about {years[name]})")
    choice = input("Choose an option: ").strip()
    while choice not in options:
        choice = input(f"Please enter one of {', '.join(options)}: ").strip()
    return options[choice]

def main():
    """Ask how much to grow the data, then write the new CSV"""
    print("Reading the real data ...")
    generator = Generator(Dataset().csv_file)
    factor = ask_factor()
    generator.generate(factor, ask_granularity(generator, factor))

if __name__ == "__main__":
    main()