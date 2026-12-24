// Run: mongosh -u admin --authenticationDatabase admin egi-accounting queries/queries.js
const coll = db.egi_table;
const date = {$toDate: {$divide: [{$toLong: "$time"}, 1000000]}};  // nanoseconds -> date
const cpu = {$toDouble: "$raw_cpu_time"};
// Cloud rows have "" for job_count; count them as 0 (Postgres has NULL there, which SUM skips)
const jobs = {$convert: {input: "$job_count", to: "long", onError: 0, onNull: 0}};
const round = {$round: ["$cpu_hours", 0]};

function run(title, pipeline) {
  const start = Date.now();
  const rows = coll.aggregate(pipeline).toArray();  // time the query, not the printing
  print(`\n== ${title}  (${rows.length} rows, ${Date.now() - start} ms)`);
  rows.forEach(r => print(EJSON.stringify(r)));
}

run("1. ATLAS CPU hours per month, 2023", [
  {$match: {vo: "ATLAS", time: {$gte: "1672531200000000000", $lt: "1704067200000000000"}}},
  {$group: {_id: {$dateToString: {format: "%Y-%m", date}}, cpu_hours: {$sum: cpu}}},
  {$sort: {_id: 1}},
  {$project: {cpu_hours: round}},
]);

run("2. Top 10 VOs by CPU hours", [
  {$group: {_id: "$vo", cpu_hours: {$sum: cpu}}},
  {$sort: {cpu_hours: -1}},
  {$limit: 10},
  {$project: {cpu_hours: round}},
]);

run("3. Jobs per country, 2025", [
  {$match: {time: {$gte: "1735689600000000000", $lt: "1767225600000000000"}}},
  {$group: {_id: "$country", jobs: {$sum: jobs}}},
  {$sort: {jobs: -1}},
]);

run("4. Records for site MWT2, VO ATLAS, month 2023-09", [
  {$match: {time: "1693526400000000000", site: "MWT2", vo: "ATLAS"}},
  {$project: {_id: 0, time: 1, site: 1, vo: 1, ce: 1, benchmark: 1, infra: 1, federation: 1, raw_cpu_time: 1}},
]);

run("5. CERN-PROD CPU hours per year", [
  {$match: {site: "CERN-PROD"}},
  {$group: {_id: {$dateToString: {format: "%Y", date}}, cpu_hours: {$sum: cpu}}},
  {$sort: {_id: 1}},
  {$project: {cpu_hours: round}},
]);

run("6. CPU hours per year and infra", [
  {$group: {_id: {year: {$dateToString: {format: "%Y", date}}, infra: "$infra"}, cpu_hours: {$sum: cpu}}},
  {$sort: {"_id.year": 1, "_id.infra": 1}},
  {$project: {cpu_hours: round}},
]);