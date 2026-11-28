// Oral examiner: the student explains a solved question out loud, the examiner asks follow-up questions,
// and the student gets feedback at the end. Speech is transcribed by the server (/api/transcribe);
// questions and feedback come from /api/examiner; questions are read aloud with the browser's own voice.
(function () {
  "use strict";

  const MAX_SECONDS = 120;
  const TOPICS = 3;
  const OPENING = {
    manipulation: "Walk me through how you solved this task, step by step, and tell me what your result shows.",
    regression: "Talk me through your answer to this question and how you read the regression output.",
  };

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  let active = null; // only one examiner session at a time

  // ---------- speech output (browser voice) ----------
  const synth = window.speechSynthesis;
  const looksDanish = (t) => /[æøå]/i.test(t) || /\b(og|hvad|hvorfor|hvordan|ikke|du|det|jeg)\b/i.test(t);

  function speak(text, enabled) {
    if (!synth || !enabled) return;
    synth.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = looksDanish(text) ? "da-DK" : "en-GB";
    const voices = synth.getVoices().filter((v) => v.lang.toLowerCase().startsWith(u.lang.slice(0, 2)));
    const preferred = voices.find((v) => /natural|premium|enhanced|google/i.test(v.name)) || voices[0];
    if (preferred) u.voice = preferred;
    u.rate = 1;
    synth.speak(u);
  }

  // ---------- recording ----------
  function pickMime() {
    const options = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
    return options.find((m) => window.MediaRecorder && MediaRecorder.isTypeSupported(m)) || "";
  }

  async function startRecording() {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const mimeType = pickMime();
    const rec = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
    const chunks = [];
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    const done = new Promise((resolve) => {
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        const type = rec.mimeType || mimeType || "audio/webm";
        resolve(new Blob(chunks, { type }));
      };
    });
    rec.start();
    return { stop: () => rec.state !== "inactive" && rec.stop(), done };
  }

  const extFor = (type) => (type.includes("mp4") ? "m4a" : type.includes("ogg") ? "ogg" : "webm");

  // ---------- API ----------
  async function api(path, options) {
    let res;
    try {
      res = await fetch(path, options);
    } catch {
      throw new Error("The examiner only works on the published website (it cannot reach the server from here).");
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || "The examiner is not available right now.");
    return data;
  }

  // ---------- session ----------
  function open(container, questionId, kind) {
    stopAll();
    const s = {
      container, questionId, kind,
      history: [{ role: "examiner", kind: "question", text: OPENING[kind] }],
      topic: 1,
      recorder: null, timer: null, seconds: 0, busy: false, finished: false,
      voice: !!synth,
    };
    active = s;
    container.hidden = false;
    container.innerHTML = `
      <div class="ex-head">
        <div>
          <h3>Oral examiner</h3>
          <p class="muted small">Solve the question first. Then explain your solution out loud: the examiner asks you to
            walk through it and follows up twice. If you get stuck, say so: the examiner gives you a hint. You get feedback
            at the end. Your recording is sent to OpenAI to be turned into text and is not stored.</p>
        </div>
        <button class="ex-close" aria-label="Close the oral examiner">✕</button>
      </div>
      <label class="ex-voice small"><input type="checkbox" ${s.voice ? "checked" : ""} ${synth ? "" : "disabled"}> Read the examiner's questions aloud</label>
      <ol class="ex-log" aria-live="polite"></ol>
      <p class="ex-status small" role="status"></p>
      <div class="ex-controls">
        <button class="btn ex-rec">● Record answer</button>
        <button class="btn secondary ex-type-toggle">Type instead</button>
        <span class="ex-time small muted"></span>
      </div>
      <div class="ex-type" hidden>
        <textarea rows="4" placeholder="Type your answer…" aria-label="Your answer"></textarea>
        <button class="btn ex-send">Send answer</button>
      </div>`;
    const $ = (sel) => container.querySelector(sel);
    s.el = { log: $(".ex-log"), status: $(".ex-status"), rec: $(".ex-rec"), time: $(".ex-time"),
      typeBox: $(".ex-type"), text: $(".ex-type textarea"), send: $(".ex-send"), toggle: $(".ex-type-toggle") };

    $(".ex-close").onclick = () => close(s);
    $(".ex-voice input").onchange = (e) => { s.voice = e.target.checked; if (!s.voice && synth) synth.cancel(); };
    s.el.rec.onclick = () => (s.recorder ? stopAndSend(s) : record(s));
    s.el.toggle.onclick = () => { s.el.typeBox.hidden = !s.el.typeBox.hidden; if (!s.el.typeBox.hidden) s.el.text.focus(); };
    s.el.send.onclick = () => {
      const t = s.el.text.value.trim();
      if (t) { s.el.text.value = ""; answer(s, t); }
    };

    render(s);
    speak(OPENING[kind], s.voice);
    // Tell the student early if the examiner cannot be used today.
    api("/api/status").then((st) => {
      if (!st.available) setStatus(s, st.reason === "daily limit reached"
        ? "The oral examiner has reached today's limit. Please try again tomorrow." : "The oral examiner is not set up yet.", true);
    }).catch((e) => setStatus(s, e.message, true));
  }

  function render(s) {
    s.el.log.innerHTML = s.history.map((t, i) => {
      if (t.role === "feedback") return `<li class="ex-feedback">${formatFeedback(t.text)}</li>`;
      const who = t.role === "student" ? "You" : t.kind === "hint" ? "Examiner · hint" : "Examiner";
      const replay = t.role === "examiner" && synth ? `<button class="ex-replay" data-i="${i}" aria-label="Read aloud again">🔊</button>` : "";
      return `<li class="ex-${t.role}${t.kind === "hint" ? " ex-hint" : ""}"><span class="ex-who">${who}</span><p>${esc(t.text)}</p>${replay}</li>`;
    }).join("");
    s.el.log.querySelectorAll(".ex-replay").forEach((b) => (b.onclick = () => speak(s.history[+b.dataset.i].text, true)));
    const canAnswer = !s.finished && !s.busy;
    s.el.rec.disabled = !canAnswer && !s.recorder;
    s.el.toggle.disabled = !canAnswer;
    s.el.send.disabled = !canAnswer;
    if (s.finished) {
      s.el.rec.textContent = "↻ Start again";
      s.el.rec.disabled = false;
      s.el.rec.onclick = () => open(s.container, s.questionId, s.kind);
      s.el.toggle.hidden = true;
      s.el.typeBox.hidden = true;
      s.el.time.textContent = "";
    } else if (!s.recorder) {
      s.el.time.textContent = `Topic ${Math.min(s.topic, TOPICS)} of ${TOPICS}`;
    }
  }

  function formatFeedback(text) {
    const lines = String(text).split(/\n+/).filter(Boolean);
    return `<span class="ex-who">Feedback</span>` + lines.map((l) => {
      const m = l.match(/^\s*([A-Za-zÆØÅæøå ]{3,25}):\s*(.*)$/);
      return m ? `<p><strong>${esc(m[1])}:</strong> ${esc(m[2])}</p>` : `<p>${esc(l)}</p>`;
    }).join("");
  }

  function setStatus(s, msg, isError = false) {
    s.el.status.textContent = msg || "";
    s.el.status.classList.toggle("error", !!isError);
  }

  async function record(s) {
    if (synth) synth.cancel();
    setStatus(s, "");
    try {
      s.recorder = await startRecording();
    } catch {
      setStatus(s, "The microphone could not be used. Allow microphone access in the browser, or type your answer instead.", true);
      return;
    }
    s.seconds = 0;
    s.el.rec.textContent = "■ Stop and send";
    s.el.rec.classList.add("recording");
    s.el.toggle.disabled = true;
    const tick = () => {
      s.el.time.textContent = `Recording ${Math.floor(s.seconds / 60)}:${String(s.seconds % 60).padStart(2, "0")} (max 2:00)`;
    };
    tick();
    s.timer = setInterval(() => {
      s.seconds++;
      tick();
      if (s.seconds >= MAX_SECONDS) stopAndSend(s);
    }, 1000);
  }

  async function stopAndSend(s) {
    if (!s.recorder) return;
    clearInterval(s.timer);
    const rec = s.recorder;
    s.recorder = null;
    s.el.rec.textContent = "● Record answer";
    s.el.rec.classList.remove("recording");
    rec.stop();
    const blob = await rec.done;
    if (active !== s) return;
    s.busy = true;
    render(s);
    setStatus(s, "Turning your answer into text…");
    try {
      const form = new FormData();
      form.append("audio", blob, `answer.${extFor(blob.type)}`);
      const { text } = await api("/api/transcribe", { method: "POST", body: form });
      if (!text) throw new Error("No speech was recognised. Try again a little closer to the microphone.");
      s.busy = false;
      await answer(s, text);
    } catch (e) {
      s.busy = false;
      render(s);
      setStatus(s, e.message, true);
    }
  }

  async function answer(s, text) {
    s.history.push({ role: "student", text });
    s.busy = true;
    render(s);
    setStatus(s, "The examiner is thinking…");
    try {
      const res = await api("/api/examiner", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ questionId: s.questionId, history: s.history.filter((t) => t.role !== "feedback") }),
      });
      if (active !== s) return;
      s.busy = false;
      setStatus(s, "");
      for (const t of res.turns || []) s.history.push({ role: "examiner", kind: t.kind, text: t.text });
      s.topic = res.topic || s.topic;
      const said = (res.turns || []).map((t) => t.text);
      if (res.final) {
        s.finished = true;
        s.history.push({ role: "feedback", text: res.feedback });
        said.push(res.feedback.split("\n")[0].replace(/^[^:]{3,25}:\s*/, ""));
      }
      render(s);
      speak(said.join(" "), s.voice);
    } catch (e) {
      s.history.pop(); // let the student try the same answer again
      s.busy = false;
      render(s);
      setStatus(s, e.message, true);
    }
  }

  function close(s) {
    if (s.recorder) { s.recorder.stop(); s.recorder = null; }
    clearInterval(s.timer);
    if (synth) synth.cancel();
    s.container.hidden = true;
    s.container.innerHTML = "";
    if (active === s) active = null;
  }

  function stopAll() {
    if (active) close(active);
  }

  window.OralExaminer = { open, stopAll };
})();
