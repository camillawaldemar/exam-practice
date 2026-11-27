// Oral Exam Practice: single-page app with hash routing (#/...), so it works from any static host
// and when index.html is opened directly from the folder.
(function () {
  "use strict";

  const DATA = window.EXAM_DATA;
  const app = document.getElementById("app");
  const Q = Object.fromEntries(DATA.questions.map((q) => [q.id, q]));
  const EXAM = Object.fromEntries(DATA.exams.map((e) => [e.id, e]));
  const DS = DATA.datasets;

  // ---------- helpers ----------
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const html = (strings, ...values) => strings.reduce((out, s, i) => out + s + (i < values.length ? values[i] : ""), "");
  const fmtNum = (v) => (typeof v === "number" ? v.toLocaleString("en-US", { maximumFractionDigits: 3 }) : esc(v));
  const fmtMin = (m) => {
    const s = Math.round(m * 60);
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  };
  const pick = (arr) => arr[Math.floor(Math.random() * arr.length)];

  function setActiveNav(section) {
    document.querySelectorAll("nav a").forEach((a) => a.classList.toggle("active", a.dataset.nav === section));
  }

  // Things that must be stopped when the page changes (timers).
  let cleanups = [];
  const onLeave = (fn) => cleanups.push(fn);

  // ---------- shared components ----------
  const fmtSize = (b) => (b >= 2 ** 20 ? `${(b / 2 ** 20).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);

  function fileLink(f) {
    const label = `<span class="file-icon" aria-hidden="true">⬇</span><span class="file-name">${esc(f.name)}</span>
      <span class="file-size">${fmtSize(f.bytes)}</span>`;
    if (!f.url) {
      return `<span class="file disabled">${label}</span><span class="muted small">Download link is added when the site is published.</span>`;
    }
    const note = f.zipped ? `<span class="muted small">Zipped to save space: unzip before opening.</span>` : "";
    const dl = f.external ? "" : " download";
    return `<a class="file" href="${esc(f.url)}"${dl}>${label}</a>${note}`;
  }

  function datasetBox(key) {
    const d = DS[key];
    return html`
      <div class="dataset">
        <div class="dataset-head">
          <span class="tag ${d.subject.toLowerCase()}">${esc(d.subject)}</span>
          <strong>${esc(d.label)}</strong>
          <span class="muted">${esc(d.case)}</span>
        </div>
        <p class="muted small">${esc(d.description)}</p>
        <div class="files">${d.files.map(fileLink).join("")}</div>
      </div>`;
  }

  function resultTable(r) {
    if (!r) return "";
    const head = r.columns.map((c) => `<th>${esc(c)}</th>`).join("");
    const body = r.rows.map((row) => `<tr>${row.map((v) => `<td>${fmtNum(v)}</td>`).join("")}</tr>`).join("");
    const note = r.totalRows > r.rows.length ? `<p class="muted small">Showing the first ${r.rows.length} of ${r.totalRows.toLocaleString("en-US")} rows.</p>` : "";
    return `<div class="table-wrap"><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>${note}`;
  }

  // Answers can have several lines (e.g. one per coefficient); the first line is the headline.
  function answerText(text) {
    const parts = String(text).split("\n");
    return `<div class="answer-text">${parts.map((p) => `<p>${esc(p)}</p>`).join("")}</div>`;
  }

  function answerBlock(q) {
    const how = q.sql
      ? `<h4>Reference query</h4><pre><code>${esc(q.sql)}</code></pre>`
      : q.method ? `<h4>How to do it in Excel</h4><p>${esc(q.method)}</p>` : "";
    const fu = q.followups.length
      ? `<h4>Be ready to explain</h4><ul class="followups">${q.followups
          .map((f) => `<li><details><summary>${esc(f.question)}</summary><p>${esc(f.keyPoints)}</p></details></li>`)
          .join("")}</ul>`
      : "";
    return html`
      <div class="answer" hidden>
        <h4>Answer</h4>
        ${answerText(q.answer)}
        ${how}
        ${q.result && q.result.rows.length > 1 ? "<h4>Expected result</h4>" + resultTable(q.result) : ""}
        ${fu}
      </div>`;
  }

  function questionView(q, { number } = {}) {
    return html`
      <article class="question" data-qid="${q.id}">
        <div class="question-meta">
          ${number ? `<span class="qnum">${String(number).padStart(2, "0")}</span>` : ""}
          <span class="tag ${q.subject.toLowerCase()}">${q.subject}</span>
          <span class="muted">${q.id} · ${fmtMin(q.minutes)} estimated</span>
          <span class="skills">${q.skills.map((s) => `<span class="skill">${esc(s)}</span>`).join("")}</span>
        </div>
        <p class="prompt">${esc(q.prompt)}</p>
        <div class="question-actions">
          <button class="btn secondary" data-action="toggle-answer">Show answer</button>
          <button class="btn" data-action="examiner" data-kind="manipulation">🎙 Explain it to the examiner</button>
        </div>
        <div class="examiner" hidden></div>
        ${answerBlock(q)}
      </article>`;
  }

  // Delegated click handling for buttons rendered as HTML strings.
  app.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-action]");
    if (!btn) return;
    if (btn.dataset.action === "examiner") {
      const card = btn.closest(".question");
      window.OralExaminer.open(card.querySelector(".examiner"), card.dataset.qid, btn.dataset.kind);
      return;
    }
    if (btn.dataset.action === "toggle-answer") {
      const ans = btn.closest(".question").querySelector(".answer");
      ans.hidden = !ans.hidden;
      btn.textContent = ans.hidden ? "Show answer" : "Hide answer";
    }
  });

  function timer(el, minutes) {
    const total = minutes * 60;
    let elapsed = 0;
    let running = null;
    let warned = false;
    el.innerHTML = html`
      <div class="timer-clocks">
        <div><span class="muted small">Time remaining</span><strong class="t-left">${fmtMin(minutes)}</strong></div>
        <div><span class="muted small">Elapsed</span><strong class="t-elapsed">0:00</strong></div>
      </div>
      <div class="timer-buttons">
        <button class="btn" data-t="start">Start timer</button>
        <button class="btn secondary" data-t="pause" disabled>Pause</button>
        <button class="btn secondary" data-t="reset" disabled>Reset</button>
      </div>
      <p class="timer-status small" role="status" aria-live="polite"></p>`;
    const left = el.querySelector(".t-left");
    const ela = el.querySelector(".t-elapsed");
    const status = el.querySelector(".timer-status");
    const [bStart, bPause, bReset] = el.querySelectorAll("button");
    const fmt = (s) => `${s < 0 ? "-" : ""}${Math.floor(Math.abs(s) / 60)}:${String(Math.abs(s) % 60).padStart(2, "0")}`;
    const paint = () => {
      left.textContent = fmt(total - elapsed);
      ela.textContent = fmt(elapsed);
      el.classList.toggle("overtime", elapsed >= total);
      if (elapsed >= total && !warned) {
        warned = true;
        status.textContent = "Time is up. In the exam you would now be asked to stop.";
      }
    };
    const stop = () => { clearInterval(running); running = null; };
    bStart.onclick = () => {
      if (running) return;
      running = setInterval(() => { elapsed++; paint(); }, 1000);
      bStart.disabled = true; bPause.disabled = false; bReset.disabled = false;
      bStart.textContent = "Resume";
    };
    bPause.onclick = () => { stop(); bStart.disabled = false; bPause.disabled = true; };
    bReset.onclick = () => {
      stop(); elapsed = 0; warned = false; status.textContent = ""; paint();
      bStart.disabled = false; bStart.textContent = "Start timer"; bPause.disabled = true; bReset.disabled = true;
    };
    onLeave(stop);
  }

  // ---------- pages: home ----------
  function homePage() {
    const nQ = DATA.questions.length;
    const nExcel = DATA.questions.filter((q) => q.subject === "Excel").length;
    const nSql = nQ - nExcel;
    return html`
      <section class="hero">
        <div class="eyebrow">Data Analytics in Accounting</div>
        <h1>Practise the oral exam</h1>
        <p class="lead">At the oral exam you get one data manipulation exam and one data interpretation exam.
          Practise both here with the same formats and time limits, and check your work against the reference answers.</p>
      </section>

      <section class="cards" aria-label="Exam parts">
        <article class="card">
          <h2>Data manipulation</h2>
          <p>Solve short Excel and SQL tasks on the course datasets. Each exam has three Excel and three SQL questions on two data files.</p>
          <div class="stats">
            <div class="stat"><strong>${DATA.exams.length}</strong><span>exams</span></div>
            <div class="stat"><strong>${nExcel}</strong><span>Excel questions</span></div>
            <div class="stat"><strong>${nSql}</strong><span>SQL questions</span></div>
          </div>
          <div class="actions">
            <a class="btn" href="#/manipulation">Practise an exam</a>
            <a class="btn secondary" href="#/manipulation/questions">Browse questions</a>
          </div>
        </article>

        <article class="card">
          <h2>Data interpretation</h2>
          <p>Read regression output, make a prediction and interpret coefficients, p-values and interactions.</p>
          <div class="stats">
            <div class="stat"><strong>${DATA.regression.length}</strong><span>exams</span></div>
            <div class="stat"><strong>4</strong><span>questions each</span></div>
          </div>
          <div class="actions">
            <a class="btn" href="#/interpretation">Practise an exam</a>
          </div>
        </article>
      </section>`;
  }

  // ---------- pages: data manipulation ----------
  function subNav(active) {
    return html`<div class="subnav">
      <a href="#/manipulation" class="${active === "exams" ? "active" : ""}">Exams</a>
      <a href="#/manipulation/questions" class="${active === "questions" ? "active" : ""}">Question bank</a>
    </div>`;
  }

  function dsOptions(subject) {
    return Object.entries(DS)
      .filter(([, d]) => d.subject === subject)
      .map(([k, d]) => `<option value="${k}">${esc(d.label)}</option>`)
      .join("");
  }

  function examsPage() {
    return {
      html: html`
        ${subNav("exams")}
        <section class="page-head">
          <h1>Data manipulation exams</h1>
          <p class="lead">Each exam has three Excel and three SQL questions on two data files. You have
            <strong>8 minutes</strong> for the whole exam, including importing the data.</p>
          <button class="btn" data-pick>Choose an exam for me</button>
        </section>
        <section>
          <div class="filters">
            <label>Excel data <select id="f-excel"><option value="">All</option>${dsOptions("Excel")}</select></label>
            <label>SQL data <select id="f-sql"><option value="">All</option>${dsOptions("SQL")}</select></label>
            <span class="muted small" id="f-count"></span>
          </div>
          <div class="exam-grid" id="exam-grid"></div>
        </section>`,
      mount() {
        const fx = document.getElementById("f-excel");
        const fs = document.getElementById("f-sql");
        const list = () => DATA.exams.filter((e) => (!fx.value || e.datasets[0] === fx.value) && (!fs.value || e.datasets[1] === fs.value));
        const draw = () => {
          const exams = list();
          document.getElementById("f-count").textContent = `${exams.length} exams`;
          document.getElementById("exam-grid").innerHTML = exams
            .map((e) => `<a class="exam-tile" href="#/manipulation/exam/${e.id}">
                <strong>${e.id}</strong>
                <span><span class="tag excel">Excel</span> ${esc(DS[e.datasets[0]].label)}</span>
                <span><span class="tag sql">SQL</span> ${esc(DS[e.datasets[1]].label)}</span></a>`)
            .join("");
        };
        fx.onchange = draw;
        fs.onchange = draw;
        app.querySelector("[data-pick]").onclick = () => { location.hash = `#/manipulation/exam/${pick(list()).id}`; };
        draw();
      },
    };
  }

  function examPage(id) {
    const exam = EXAM[id];
    if (!exam) return notFound();
    const qs = exam.questions.map((qid) => Q[qid]);
    return {
      html: html`
        ${subNav("exams")}
        <a class="back" href="#/manipulation">← All exams</a>
        <section class="page-head">
          <div class="eyebrow">${exam.id} · Data manipulation exam · ${exam.minutes} minutes</div>
          <h1>Data manipulation exam ${exam.id}</h1>
        </section>
        <div class="exam-layout">
          <aside class="exam-side">
            <div class="panel">
              <h2>Exam timer</h2>
              <p class="muted small">Download and open both files before you start. Importing the data is part of the timed exam.</p>
              <div class="timer" id="timer"></div>
            </div>
            <div class="panel">
              <h2>Data files</h2>
              ${exam.datasets.map(datasetBox).join("")}
            </div>
          </aside>
          <section class="exam-main">
            <div class="qtabs" role="tablist" aria-label="Exam questions">
              ${qs.map((q, i) => `<button role="tab" data-tab="${i}" aria-selected="${i === 0}">
                  <span>${String(i + 1).padStart(2, "0")}</span><span class="tag ${q.subject.toLowerCase()}">${q.subject}</span></button>`).join("")}
            </div>
            <div id="qpanel"></div>
            <div class="qnav">
              <button class="btn secondary" data-step="-1">← Previous</button>
              <button class="btn secondary" data-step="1">Next →</button>
            </div>
          </section>
        </div>`,
      mount() {
        timer(document.getElementById("timer"), exam.minutes);
        let cur = 0;
        const tabs = app.querySelectorAll("[data-tab]");
        const show = (i) => {
          if (window.OralExaminer) window.OralExaminer.stopAll();
          cur = Math.max(0, Math.min(qs.length - 1, i));
          tabs.forEach((t, j) => t.setAttribute("aria-selected", j === cur));
          document.getElementById("qpanel").innerHTML = questionView(qs[cur], { number: cur + 1 });
          app.querySelector('[data-step="-1"]').disabled = cur === 0;
          app.querySelector('[data-step="1"]').disabled = cur === qs.length - 1;
        };
        tabs.forEach((t) => (t.onclick = () => show(+t.dataset.tab)));
        app.querySelectorAll("[data-step]").forEach((b) => (b.onclick = () => show(cur + +b.dataset.step)));
        show(0);
      },
    };
  }

  function questionsPage() {
    return {
      html: html`
        ${subNav("questions")}
        <section class="page-head">
          <h1>Question bank</h1>
          <p class="lead">All ${DATA.questions.length} data manipulation questions. Exams are built from these questions.</p>
        </section>
        <div class="filters">
          <label>Subject <select id="f-sub"><option value="">All</option><option>Excel</option><option>SQL</option></select></label>
          <label>Data <select id="f-ds"><option value="">All</option>${dsOptions("Excel")}${dsOptions("SQL")}</select></label>
          <label class="grow">Search <input id="f-q" type="search" placeholder="e.g. HAVING, lookup, Brooklyn"></label>
          <span class="muted small" id="f-count"></span>
        </div>
        <ul class="qlist" id="qlist"></ul>`,
      mount() {
        const fsub = document.getElementById("f-sub");
        const fds = document.getElementById("f-ds");
        const fq = document.getElementById("f-q");
        const draw = () => {
          const term = fq.value.trim().toLowerCase();
          const rows = DATA.questions.filter((q) =>
            (!fsub.value || q.subject === fsub.value) &&
            (!fds.value || q.dataset === fds.value) &&
            (!term || (q.prompt + " " + q.skills.join(" ") + " " + DS[q.dataset].label + " " + q.id).toLowerCase().includes(term)));
          document.getElementById("f-count").textContent = `${rows.length} questions`;
          document.getElementById("qlist").innerHTML = rows
            .map((q) => `<li><a href="#/manipulation/question/${q.id}">
                <span class="qid">${q.id}</span>
                <span class="qtext">${esc(q.prompt)}</span>
                <span class="qinfo"><span class="tag ${q.subject.toLowerCase()}">${q.subject}</span> ${esc(DS[q.dataset].label)}</span></a></li>`)
            .join("") || `<li class="muted">No questions match.</li>`;
        };
        fsub.onchange = draw;
        fds.onchange = draw;
        fq.oninput = draw;
        draw();
      },
    };
  }

  function questionPage(id) {
    const q = Q[id];
    if (!q) return notFound();
    const idx = DATA.questions.indexOf(q);
    const prev = DATA.questions[idx - 1];
    const next = DATA.questions[idx + 1];
    return html`
      ${subNav("questions")}
      <a class="back" href="#/manipulation/questions">← Question bank</a>
      <div class="exam-layout">
        <aside class="exam-side"><div class="panel"><h2>Data file</h2>${datasetBox(q.dataset)}</div></aside>
        <section class="exam-main">
          ${questionView(q)}
          <div class="qnav">
            ${prev ? `<a class="btn secondary" href="#/manipulation/question/${prev.id}">← ${prev.id}</a>` : "<span></span>"}
            ${next ? `<a class="btn secondary" href="#/manipulation/question/${next.id}">${next.id} →</a>` : ""}
          </div>
        </section>
      </div>`;
  }

  // ---------- pages: data interpretation ----------
  const REG = Object.fromEntries(DATA.regression.map((e) => [e.id, e]));
  const REG_MINUTES = 5;
  const REG_LABEL = { prediction: "Prediction", slope: "Coefficient", quadratic: "Nonlinearity", dummy: "Group difference",
    rsquared: "Model fit", interaction: "Interaction" };

  function interpretationPage() {
    return {
      html: html`
        <section class="page-head">
          <h1>Data interpretation exams</h1>
          <p class="lead">Each exam has four regression questions about one setting. Every question has its own model
            and coefficients. You have <strong>${REG_MINUTES} minutes</strong> for all four questions.</p>
          <button class="btn" data-pick>Choose an exam for me</button>
        </section>
        <div class="exam-grid">
          ${DATA.regression.map((e) => `<a class="exam-tile" href="#/interpretation/${e.id}">
              <strong>${e.id}</strong><span>${esc(e.title)}</span>
              <span class="muted small">${esc(e.variables.x.name)} · ${esc(e.variables.d.name)}</span></a>`).join("")}
        </div>`,
      mount() {
        app.querySelector("[data-pick]").onclick = () => { location.hash = `#/interpretation/${pick(DATA.regression).id}`; };
      },
    };
  }

  function variablesBox(v) {
    return html`
      <dl class="vars">
        <dt>${esc(v.y.name)} <span class="muted small">outcome</span></dt><dd>${esc(v.y.unit)}</dd>
        <dt>${esc(v.x.name)}</dt><dd>${esc(v.x.unit)} · observed range ${v.x.range[0].toLocaleString("en-US")}–${v.x.range[1].toLocaleString("en-US")}</dd>
        <dt>${esc(v.d.name)}</dt><dd>0 = ${esc(v.d.ref)} (reference group)<br>1 = ${esc(v.d.alt)}</dd>
      </dl>`;
  }

  function regQuestionView(q, number) {
    const rows = q.terms.map(([p, term, est, pv]) =>
      `<tr><td>${esc(p)}</td><td>${esc(term)}</td><td>${fmtNum(est)}</td><td>${pv}</td></tr>`).join("");
    const fu = q.followups.length
      ? `<h4>Be ready to explain</h4><ul class="followups">${q.followups
          .map((f) => `<li><details><summary>${esc(f.question)}</summary><p>${esc(f.keyPoints)}</p></details></li>`).join("")}</ul>`
      : "";
    return html`
      <article class="question" data-qid="${q.id}">
        <div class="question-meta">
          <span class="qnum">${String(number).padStart(2, "0")}</span>
          <span class="tag reg">${REG_LABEL[q.type] || "Regression"}</span>
          <span class="muted">${q.id}</span>
        </div>
        <p class="prompt">${esc(q.prompt)}</p>
        <p class="equation">${esc(q.equation)}</p>
        <div class="table-wrap"><table class="reg-table">
          <thead><tr><th>Parameter</th><th>Term</th><th>Estimate</th><th>p-value</th></tr></thead>
          <tbody>${rows}</tbody></table></div>
        <div class="question-actions">
          <button class="btn secondary" data-action="toggle-answer">Show answer</button>
          <button class="btn" data-action="examiner" data-kind="regression">🎙 Explain it to the examiner</button>
        </div>
        <div class="examiner" hidden></div>
        <div class="answer" hidden>
          <h4>Answer</h4>
          ${answerText(q.answer)}
          ${fu}
        </div>
      </article>`;
  }

  function regExamPage(id) {
    const exam = REG[id];
    if (!exam) return notFound();
    return {
      html: html`
        <a class="back" href="#/interpretation">← All data interpretation exams</a>
        <section class="page-head">
          <div class="eyebrow">${exam.id} · Data interpretation exam · ${REG_MINUTES} minutes</div>
          <h1>${esc(exam.title)}</h1>
        </section>
        <div class="exam-layout">
          <aside class="exam-side">
            <div class="panel">
              <h2>Exam timer</h2>
              <p class="muted small">${REG_MINUTES} minutes for all four questions.</p>
              <div class="timer" id="timer"></div>
            </div>
            <div class="panel">
              <h2>Variables</h2>
              ${variablesBox(exam.variables)}
            </div>
          </aside>
          <section class="exam-main">
            <div class="qtabs" role="tablist" aria-label="Exam questions">
              ${exam.questions.map((q, i) => `<button role="tab" data-tab="${i}" aria-selected="${i === 0}">
                  <span>${String(i + 1).padStart(2, "0")}</span><span class="tag reg">${REG_LABEL[q.type]}</span></button>`).join("")}
            </div>
            <div id="qpanel"></div>
            <div class="qnav">
              <button class="btn secondary" data-step="-1">← Previous</button>
              <button class="btn secondary" data-step="1">Next →</button>
            </div>
          </section>
        </div>`,
      mount() {
        timer(document.getElementById("timer"), REG_MINUTES);
        let cur = 0;
        const tabs = app.querySelectorAll("[data-tab]");
        const show = (i) => {
          if (window.OralExaminer) window.OralExaminer.stopAll();
          cur = Math.max(0, Math.min(exam.questions.length - 1, i));
          tabs.forEach((t, j) => t.setAttribute("aria-selected", j === cur));
          document.getElementById("qpanel").innerHTML = regQuestionView(exam.questions[cur], cur + 1);
          app.querySelector('[data-step="-1"]').disabled = cur === 0;
          app.querySelector('[data-step="1"]').disabled = cur === exam.questions.length - 1;
        };
        tabs.forEach((t) => (t.onclick = () => show(+t.dataset.tab)));
        app.querySelectorAll("[data-step]").forEach((b) => (b.onclick = () => show(cur + +b.dataset.step)));
        show(0);
      },
    };
  }

  function comingSoon(title) {
    return html`<div class="notice"><h2>${esc(title)}</h2><p>This page is built in the next step.</p>
      <a class="btn secondary" href="#/">Back to the start page</a></div>`;
  }

  function notFound() {
    return html`<div class="notice"><h2>Page not found</h2><a class="btn secondary" href="#/">Back to the start page</a></div>`;
  }

  // ---------- router ----------
  const routes = [
    { re: /^\/?$/, section: "", render: homePage },
    { re: /^\/manipulation\/?$/, section: "manipulation", render: examsPage },
    { re: /^\/manipulation\/exam\/(E\d+)$/, section: "manipulation", render: examPage },
    { re: /^\/manipulation\/questions\/?$/, section: "manipulation", render: questionsPage },
    { re: /^\/manipulation\/question\/(Q\d+)$/, section: "manipulation", render: questionPage },
    { re: /^\/interpretation\/?$/, section: "interpretation", render: interpretationPage },
    { re: /^\/interpretation\/(REG\d+)$/, section: "interpretation", render: regExamPage },
  ];

  function render() {
    if (window.OralExaminer) window.OralExaminer.stopAll();
    cleanups.forEach((fn) => fn());
    cleanups = [];
    const path = decodeURIComponent(location.hash.replace(/^#/, "")) || "/";
    const route = routes.find((r) => r.re.test(path));
    const page = route ? route.render(...path.match(route.re).slice(1)) : notFound();
    const view = typeof page === "string" ? { html: page } : page;
    app.innerHTML = view.html;
    if (view.mount) view.mount();
    setActiveNav(route ? route.section : "");
    window.scrollTo(0, 0);
  }

  window.addEventListener("hashchange", render);
  render();
})();
