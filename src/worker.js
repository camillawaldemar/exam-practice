// Oral examiner API for Oral Exam Practice.
//
// Static files (the website) are served by Cloudflare directly. Only requests to /api/* reach this code:
//   POST /api/transcribe   audio recording -> text (OpenAI gpt-transcribe, with course terms as keywords)
//   POST /api/examiner     conversation so far -> next examiner question, or final feedback (OpenAI chat model)
//   GET  /api/status       whether the examiner is available today
//
// The OpenAI key is stored as a Cloudflare secret (OPENAI_API_KEY) and never reaches the browser.
// Recordings and transcripts are not stored anywhere.

const MAX_AUDIO_BYTES = 3 * 1024 * 1024; // about 2-3 minutes of compressed speech
const MAX_TEXT_CHARS = 2500; // per student answer
const STUDENT_TURNS = 3; // the student answers three times, then gets feedback

// Words the transcription model should expect, so course terms are not misheard.
const KEYWORDS = [
  "Excel", "PivotTable", "VLOOKUP", "XLOOKUP", "INDEX", "MATCH", "COUNTIFS", "SUMIFS", "AVERAGEIFS", "IFERROR",
  "CONCATENATE", "LEFT", "MID", "RIGHT", "FIND", "Text to Columns", "Flash Fill", "Power Query", "delimiter",
  "SQL", "SELECT", "WHERE", "GROUP BY", "HAVING", "ORDER BY", "LIMIT", "JOIN", "LEFT JOIN", "INNER JOIN",
  "DISTINCT", "COUNT", "SUM", "AVG", "NULL", "LIKE", "subquery", "CASE WHEN", "SQLite",
  "regression", "coefficient", "intercept", "p-value", "R-squared", "dummy variable", "reference group",
  "interaction term", "statistically significant", "ETL", "unique identifier", "Benford's law", "P-card",
];

// ---------------------------------------------------------------------------
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (!url.pathname.startsWith("/api/")) return env.ASSETS.fetch(request);

    try {
      if (url.pathname === "/api/status" && request.method === "GET") return status(env);
      if (request.method !== "POST") return json({ error: "Method not allowed" }, 405);
      if (!sameOrigin(request, url)) return json({ error: "Requests must come from the practice website." }, 403);
      if (!env.OPENAI_API_KEY) return json({ error: "The examiner is not set up yet (missing API key)." }, 503);

      // Daily limit across all users, so the prepaid credits cannot be used up in one day.
      const budget = await useBudget(env);
      if (!budget.ok) {
        return json({ error: "The oral examiner has reached today's limit. Please try again tomorrow." }, 429);
      }

      if (url.pathname === "/api/transcribe") return await transcribe(request, env);
      if (url.pathname === "/api/examiner") return await examiner(request, env);
      return json({ error: "Not found" }, 404);
    } catch (err) {
      console.error(err);
      return json({ error: "Something went wrong. Please try again." }, 500);
    }
  },
};

// OPENAI_BASE_URL is only set when testing against a local mock server.
const apiBase = (env) => env.OPENAI_BASE_URL || "https://api.openai.com/v1";

function json(obj, statusCode = 200) {
  return new Response(JSON.stringify(obj), {
    status: statusCode,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}

function sameOrigin(request, url) {
  const origin = request.headers.get("origin");
  return !origin || origin === url.origin;
}

// ---------------------------------------------------------------------------
// Daily budget: one Durable Object counts API calls per day (UTC).
async function useBudget(env) {
  const stub = env.BUDGET.get(env.BUDGET.idFromName("global"));
  const limit = Number(env.DAILY_REQUEST_LIMIT || 300);
  const res = await stub.fetch(`https://budget/use?limit=${limit}`, { method: "POST" });
  return res.json();
}

async function status(env) {
  if (!env.OPENAI_API_KEY) return json({ available: false, reason: "not configured" });
  const stub = env.BUDGET.get(env.BUDGET.idFromName("global"));
  const limit = Number(env.DAILY_REQUEST_LIMIT || 300);
  const s = await (await stub.fetch(`https://budget/peek?limit=${limit}`)).json();
  return json({ available: s.ok, reason: s.ok ? null : "daily limit reached" });
}

export class Budget {
  constructor(state) {
    this.storage = state.storage;
  }

  async fetch(request) {
    const url = new URL(request.url);
    const limit = Number(url.searchParams.get("limit"));
    const day = new Date().toISOString().slice(0, 10);
    const key = `count:${day}`;
    const used = (await this.storage.get(key)) || 0;
    if (url.pathname === "/peek") return Response.json({ ok: used < limit, used, limit });
    if (used >= limit) return Response.json({ ok: false, used, limit });
    await this.storage.put(key, used + 1);
    return Response.json({ ok: true, used: used + 1, limit });
  }
}

// ---------------------------------------------------------------------------
// Speech to text
async function transcribe(request, env) {
  const form = await request.formData();
  const audio = form.get("audio");
  if (!audio || typeof audio === "string") return json({ error: "No recording received." }, 400);
  if (audio.size > MAX_AUDIO_BYTES) return json({ error: "The recording is too long. Keep answers under two minutes." }, 413);
  if (audio.size < 1000) return json({ error: "The recording was empty. Check that your microphone works." }, 400);

  const body = new FormData();
  body.append("file", audio, audio.name || "answer.webm");
  body.append("model", env.TRANSCRIBE_MODEL || "gpt-transcribe");
  body.append("prompt", "A student answering an oral exam question in Data Analytics in Accounting (Excel, SQL and regression).");
  for (const k of KEYWORDS) body.append("keywords[]", k);
  body.append("languages[]", "en");
  body.append("languages[]", "da");

  const res = await fetch(`${apiBase(env)}/audio/transcriptions`, {
    method: "POST",
    headers: { authorization: `Bearer ${env.OPENAI_API_KEY}` },
    body,
  });
  if (!res.ok) return openaiError(res);
  const data = await res.json();
  return json({ text: (data.text || "").trim() });
}

async function openaiError(res) {
  const detail = await res.text();
  console.error("OpenAI error", res.status, detail.slice(0, 500));
  if (res.status === 429 && detail.includes("credit")) {
    return json({ error: "The examiner has used up its credits. Please tell the site owner." }, 503);
  }
  return json({ error: "The speech service did not respond. Please try again." }, 502);
}

// ---------------------------------------------------------------------------
// Examiner: builds the context from the question bank on the server, so the browser
// cannot change the reference answer the examiner compares against.
let bankCache = null;

async function loadBank(env, requestUrl) {
  if (bankCache) return bankCache;
  const get = async (path) => (await env.ASSETS.fetch(new URL(path, requestUrl))).json();
  const [questions, regression, datasets] = await Promise.all([
    get("/data/questions.json"), get("/data/regression.json"), get("/data/datasets.json"),
  ]);
  bankCache = {
    questions: Object.fromEntries(questions.map((q) => [q.id, q])),
    regression: Object.fromEntries(regression.flatMap((e) => e.questions.map((q) => [q.id, { ...q, exam: e }]))),
    datasets,
  };
  return bankCache;
}

function questionContext(bank, id) {
  const q = bank.questions[id];
  if (q) {
    const ds = bank.datasets[q.dataset];
    return [
      `Exam part: data manipulation (${q.subject}).`,
      `Dataset: ${ds.label}. ${ds.description}`,
      `Task given to the student: ${q.prompt}`,
      `Reference answer: ${q.answer}`,
      q.sql ? `Reference SQL:\n${q.sql}` : `Reference Excel approach: ${q.method}`,
      "Good follow-up topics with key points of a strong answer:",
      ...q.followups.map((f) => `- ${f.question} Key points: ${f.keyPoints}`),
    ].join("\n");
  }
  const r = bank.regression[id];
  if (r) {
    const v = r.exam.variables;
    return [
      "Exam part: data interpretation (regression output).",
      `Setting: ${r.exam.title}. Outcome: ${v.y.name} (${v.y.unit}). Predictor: ${v.x.name} (${v.x.unit}), observed range ${v.x.range[0]}-${v.x.range[1]}. Dummy: ${v.d.name} (0 = ${v.d.ref}, the reference group; 1 = ${v.d.alt}).`,
      `Model: ${r.equation}`,
      "Regression output (parameter, term, estimate, p-value):",
      ...r.terms.map(([p, t, e, pv]) => `- ${p} ${t}: ${e} (p = ${pv})`),
      `Question given to the student: ${r.prompt}`,
      `Reference answer: ${r.answer}`,
      "Good follow-up topics with key points of a strong answer:",
      ...r.followups.map((f) => `- ${f.question} Key points: ${f.keyPoints}`),
    ].join("\n");
  }
  return null;
}

const EXAMINER_RULES = `You are the examiner at an oral exam in the university course Data Analytics in Accounting.
The student has just worked on the task below and is now explaining their solution out loud. Their answers are
speech transcripts, so ignore filler words and small transcription errors.

How to examine:
- Ask exactly ONE short question at a time (at most two sentences), the way a friendly but demanding examiner would.
- Probe understanding, not memory: why this method, what a result means, what would change if..., what could go wrong.
- Build on what the student just said. If they were vague or wrong, ask them to be precise; do not give the answer.
- Use the reference answer and follow-up topics only to judge and to choose questions. Never reveal them.
- Reply in the language the student uses (English or Danish). Plain text only, no lists or markdown, because your
  question is read aloud.`;

const FEEDBACK_RULES = `You are the examiner at an oral exam in the university course Data Analytics in Accounting.
The oral examination of this task is now finished. Give the student short, concrete feedback on how well they
EXPLAINED their solution, judged against the reference answer and the follow-up topics. Be honest: point out
wrong or missing points clearly, and do not praise what was not said.

Write in the language the student used (English or Danish), in exactly this format, at most 120 words in total:
Overall: <one sentence>
Strong: <one or two points they explained well>
Improve: <one or two points that were missing, vague or wrong, each with what a precise answer would say>
Use these terms: <three to five course terms they should use when explaining this task>`;

async function examiner(request, env) {
  const body = await request.json().catch(() => null);
  if (!body || typeof body.questionId !== "string" || !Array.isArray(body.history)) {
    return json({ error: "Invalid request." }, 400);
  }
  const bank = await loadBank(env, request.url);
  const context = questionContext(bank, body.questionId);
  if (!context) return json({ error: "Unknown question." }, 404);

  // Keep only well-formed turns and cap their length; the conversation alternates examiner/student.
  const history = body.history
    .filter((t) => t && (t.role === "examiner" || t.role === "student") && typeof t.text === "string")
    .map((t) => ({ role: t.role, text: t.text.slice(0, MAX_TEXT_CHARS) }))
    .slice(0, STUDENT_TURNS * 2 + 1);
  const studentTurns = history.filter((t) => t.role === "student").length;
  if (studentTurns === 0) return json({ error: "Answer the first question before asking for the next." }, 400);
  const final = studentTurns >= STUDENT_TURNS;

  const messages = [
    { role: "system", content: `${final ? FEEDBACK_RULES : EXAMINER_RULES}\n\nTASK AND REFERENCE MATERIAL:\n${context}` },
    ...history.map((t) => ({ role: t.role === "examiner" ? "assistant" : "user", content: t.text })),
  ];
  if (final) messages.push({ role: "user", content: "(The examination is over. Give the feedback now.)" });

  const res = await fetch(`${apiBase(env)}/chat/completions`, {
    method: "POST",
    headers: { authorization: `Bearer ${env.OPENAI_API_KEY}`, "content-type": "application/json" },
    body: JSON.stringify({
      model: env.CHAT_MODEL || "gpt-5.6-luna",
      messages,
      reasoning_effort: "low",
      max_completion_tokens: 1500,
    }),
  });
  if (!res.ok) return openaiError(res);
  const data = await res.json();
  const text = (data.choices?.[0]?.message?.content || "").trim();
  if (!text) return json({ error: "The examiner did not answer. Please try again." }, 502);
  return json({ text, final, turnsLeft: Math.max(0, STUDENT_TURNS - studentTurns) });
}
