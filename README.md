# Oral Exam Practice

Practice website for the oral exam in **Data Analytics in Accounting**: Excel and SQL data manipulation exams and regression interpretation exams, built only from the course cases.

**Website:** https://exam-practice.camillawaldemar.workers.dev

## Added functionality: the oral examiner

The exam is oral, so students must be able to explain why their solution works, not only produce it. On every question, the student can click **Explain it to the examiner** and explain the solution out loud:

1. The examiner asks the student to walk through the solution (read aloud with the browser's voice).
2. The student answers by speaking (maximum 2 minutes) or typing. Speech is transcribed by OpenAI `gpt-transcribe` with a list of course terms (e.g. HAVING, XLOOKUP, R-squared), so they are recognised correctly.
3. The examiner (OpenAI `gpt-5.6-luna`) asks two short follow-up questions, one point at a time. If the student is stuck, it gives up to two hints and then briefly explains the point, as a real examiner would.
4. The student gets feedback: Overall, Strong, Improve and the course terms to use.

The examiner judges answers against reference answers computed from the course data, which are kept on the server. Recordings and transcripts are not stored. A daily limit (300 requests across all users), a recording limit and a maximum of 6 answers per session keep the cost at about 0.15 DKK per session.

## Structure

| Path | What it is |
|---|---|
| `public/` | The website (served by Cloudflare as static files) |
| `public/js/app.js` | The single-page app: exams, question bank, timers, answers |
| `public/js/examiner.js` | The oral examiner in the browser: recording, conversation, read-aloud, feedback |
| `src/worker.js` | The examiner API: `/api/transcribe`, `/api/examiner`, `/api/status`, and the daily limit (Durable Object) |
| `public/data/` | Generated question bank (`data.js` is loaded by the site; the `.json` files are the same data, readable) |
| `public/files/` | Data files students download |
| `scripts/build_questions.py` | Generates the question bank and copies the data files from the course materials |
| `wrangler.jsonc` | Cloudflare Workers configuration (models, daily limit) |

The OpenAI key is stored as the Cloudflare secret `OPENAI_API_KEY` and is not part of the repository.

## Question bank

137 data manipulation questions (112 exams of three Excel and three SQL questions) and 20 regression exams. Questions are generated from templates, and every answer is computed from the data files, so the reference answers can be regenerated whenever a file changes:

```
python3 scripts/build_questions.py
```

The script reads the course materials from `../materials`, which is kept outside this repository because it contains solution files.

`movies.db` (66 MB) is larger than Cloudflare's 25 MiB file limit, so it is attached to a GitHub Release and linked from the site. `pcards.db` (90 MB) is served as a zip file.
