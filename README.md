Run everything from `pear-loader/` with `python3 -m`:
- `python3 -m pear_loader`
- `python3 -m synthetic.generate`
- `python3 -m synthetic.preview`

pear-loader/
├── README.md
├── CLAUDE.md
├── LICENSE
├── .gitignore
├── pear_loader/
│   ├── __init__.py
│   ├── __main__.py
│   ├── dataset.py
│   ├── database.py
│   ├── postgres_db.py
│   ├── mongo_db.py
│   └── opensearch_db.py
├── synthetic/
│   ├── __init__.py
│   ├── README.md
│   ├── generate.py
│   └── preview.py
├── data/
│   ├── egi-accounting.csv
│   ├── egi-accounting-x5-daily.csv
│   └── egi-accounting-x5-daily.html
└── logs/