# Oral Exam Practice

Practice website for the oral exam in **Data Analytics in Accounting**: Excel and SQL data manipulation exams and regression interpretation exams, built only from the course cases.

## Structure

| Path | What it is |
|---|---|
| `public/` | The website (served by Cloudflare as static files) |
| `public/js/app.js` | The single-page app: exams, question bank, timers, answers |
| `public/data/` | Generated question bank (`data.js` is loaded by the site; the `.json` files are the same data, readable) |
| `public/files/` | Data files students download |
| `scripts/build_questions.py` | Generates the question bank and copies the data files from the course materials |
| `wrangler.jsonc` | Cloudflare Workers configuration |

## Question bank

Questions are generated from templates, and every answer is computed from the data files, so the reference answers can be regenerated whenever a file changes:

```
python3 scripts/build_questions.py
```

The script reads the course materials from `../materials`, which is kept outside this repository because it contains solution files.

`movies.db` (66 MB) is larger than Cloudflare's 25 MiB file limit, so it is attached to a GitHub Release and linked from the site.
