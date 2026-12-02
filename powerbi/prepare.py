"""Turn the committed analysis results into small CSVs for the Power BI dashboard.
Run from the repo root: python powerbi/prepare.py  ->  powerbi/data/*.csv
Coverage bands and the calm-day control interval are copied from README.md / DECISION_MEMO.md.
"""
import csv, json, os

OUT = "powerbi/data"
os.makedirs(OUT, exist_ok=True)
rob = json.load(open("analysis/robustness_weighted_results.json"))
reg = rob["summary"]["anchor_registered_fit"]["registered"]


def write(name, header, rows):
    with open(f"{OUT}/{name}", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


# 1. Coverage bands (M0): who is missing from the archive.
write("bands.csv", ["band", "band_order", "counties", "noniou_pct", "income_k"], [
    ["Never", 1, 44, 100, 62.95],
    ["Under 25%", 2, 51, 100, 60.33],
    ["25-75%", 3, 370, 80, 60.86],
    ["75-99%", 4, 1212, 67, 61.28],
    ["99-100%", 5, 1444, 67, 60.32],
])

# 2. The 33 robustness variants, sorted by hazard ratio.
vs = sorted(rob["variants"], key=lambda v: v["hazard_ratio"])
write("variants.csv", ["variant", "family", "hr"],
      [[i + 1, {"segmentation": "Event definition", "join": "Storm matching"}[v["family"]], round(v["hazard_ratio"], 3)] for i, v in enumerate(vs)])

# 3. Storm result against the calm-day control.
write("tests.csv", ["test", "test_order", "hr"], [
    [f"After storms · {reg['ci_low']:.2f} to {reg['ci_high']:.2f}", 1, reg["hazard_ratio"]],
    ["Calm days · 0.90 to 1.01", 2, 0.95],
])

write("facts.csv", ["hr", "ci_lo", "ci_hi", "rob_min", "rob_max"], [[
    reg["hazard_ratio"], round(reg["ci_low"], 2), round(reg["ci_high"], 2),
    round(rob["summary"]["hazard_ratio_min"], 2), round(rob["summary"]["hazard_ratio_max"], 2)]])
print(reg["hazard_ratio"], reg["ci_low"], reg["ci_high"], len(vs), sorted({v["family"] for v in vs}))
