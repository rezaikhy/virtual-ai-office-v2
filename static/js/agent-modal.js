// Popup profil agen (Beranda & Kantor Virtual): data dari /api/agents/<id>, chat, dan Berikan Tugas.
(function () {
  "use strict";
  const modal = document.getElementById("agent-modal");
  if (!modal) return;
  const $ = (sel) => modal.querySelector(sel);
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  let current = null, lastFocus = null, pollTimer = null;

  function node(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function close() {
    modal.hidden = true;
    clearTimeout(pollTimer);
    current = null;
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }
  modal.addEventListener("click", (e) => { if (e.target === modal) close(); });
  $("[data-close]").addEventListener("click", close);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !modal.hidden) close(); });

  function showPanel(name) {
    modal.querySelectorAll("[data-a-panel]").forEach((p) => { p.hidden = p.dataset.aPanel !== name || !p.hidden; });
    modal.querySelectorAll("[data-a-tab]").forEach((b) => b.setAttribute("aria-expanded", String(b.dataset.aTab === name)));
    if (name === "chat" && !$('[data-a-panel="chat"]').hidden) loadChat();
    const panel = $(`[data-a-panel="${name}"]`);
    if (panel && !panel.hidden) panel.querySelector("textarea, input:not([type=hidden])").focus();
  }
  modal.querySelectorAll("[data-a-tab]").forEach((b) => b.addEventListener("click", () => showPanel(b.dataset.aTab)));

  function renderTasks(a) {
    const box = $("[data-a-tasks]");
    box.replaceChildren();
    if (!a.can_see_tasks) {
      box.append(node("p", "empty", "Detail pekerjaan hanya terlihat oleh Owner dan agen terkait."));
      return;
    }
    if (!a.tasks.length) {
      box.append(node("p", "empty", "Tidak ada pekerjaan aktif."));
      return;
    }
    a.tasks.forEach((t) => {
      const card = node("article", "a-task");
      const head = node("div", "a-task-head");
      const link = node("a", null, t.title);
      link.href = t.url;
      const badge = node("span", "badge st-" + t.status);
      badge.append(node("i"), t.status_label);
      head.append(link, badge, node("span", "model", t.model));
      const prog = node("div", "progress-row");
      const bar = document.createElement("progress");
      bar.max = 100;
      bar.value = t.progress;
      prog.append(bar, node("span", null, t.progress + "%"));
      const steps = node("ol", "stepper");
      a.stages.forEach((label, i) => {
        const cls = t.stage < 0 ? "" : i < t.stage ? "done" : i === t.stage ? "now" : "";
        steps.append(node("li", cls, label));
      });
      if (t.stage < 0) steps.append(node("li", "fail", t.status_label));
      card.append(head, prog, steps, node("small", "muted", `Prioritas ${t.priority} · Deadline ${t.deadline}`));
      box.append(card);
    });
  }

  function renderHistory(a) {
    const list = $("[data-a-history]");
    list.replaceChildren();
    if (!a.can_see_tasks || !a.history.length) {
      list.append(node("li", "empty", a.can_see_tasks ? "Belum ada aktivitas." : "Riwayat hanya untuk Owner dan agen terkait."));
      return;
    }
    a.history.forEach((h) => {
      const li = node("li");
      const span = node("span");
      const inner = node("span");
      inner.append(node("strong", null, h.text), node("small", null, h.when));
      span.append(inner);
      li.append(span);
      list.append(li);
    });
  }

  function renderGuard(a) {
    const box = $("[data-a-guard]");
    if (!box) return;
    box.hidden = !a.is_guard;
    if (!a.is_guard) return;
    box.classList.toggle("ok", !!(a.guard && a.guard.ok));
    box.classList.toggle("bad", !!(a.guard && !a.guard.ok));
    $("[data-guard-summary]").textContent = a.guard ? a.guard.summary : "Belum ada pemeriksaan.";
    $("[data-guard-when]").textContent = a.guard ? a.guard.when : "";
    const list = $("[data-guard-list]");
    list.replaceChildren();
    (a.guard ? a.guard.checks : []).forEach((c) => {
      const li = node("li", c.ok ? "ok" : "bad", `${c.ok ? "✓" : "✗"} ${c.name}: ${c.detail}`);
      list.append(li);
    });
  }

  // tautan lain di halaman (mis. kartu Penjaga Biaya) yang membuka profil agen
  document.querySelectorAll("[data-open-agent]").forEach((link) => {
    link.addEventListener("click", (e) => { e.preventDefault(); open(link.dataset.openAgent, link); });
  });

  async function open(id, from) {
    lastFocus = from || document.activeElement;
    clearTimeout(pollTimer);
    let a;
    try {
      const res = await fetch("/api/agents/" + id, { credentials: "same-origin", cache: "no-store" });
      if (res.status === 401) { window.location.href = "/login"; return; }
      if (!res.ok) throw new Error(res.status);
      a = await res.json();
    } catch (err) {
      window.alert("Profil agen gagal dimuat.");
      return;
    }
    current = a;
    const av = $("[data-a-avatar]");
    av.className = "avatar lg c-" + a.dept.color;
    av.textContent = a.initials;
    $("[data-a-name]").textContent = a.name;
    modal.querySelectorAll("[data-a-name-inline]").forEach((n) => { n.textContent = a.name; });
    $("[data-a-title]").textContent = a.title || "Agen";
    const dept = $("[data-a-dept]");
    dept.className = "room-chip c-" + a.dept.color;
    dept.textContent = a.dept.name;
    dept.href = a.dept.url;
    const st = $("[data-a-status]");
    st.className = "badge ag-" + a.status;
    st.querySelector("span").textContent = a.status_label;
    const model = $("[data-a-model]");
    model.hidden = !a.model;
    model.textContent = a.model || "";
    $("[data-a-desc]").textContent = a.description || "Belum ada deskripsi tugas.";
    $("[data-a-queued]").textContent = a.queued;
    $("[data-a-active]").textContent = a.can_see_tasks ? a.tasks.length : "–";
    $("[data-a-done]").textContent = a.done_today;
    const profile = $("[data-a-profile]");
    if (profile) profile.href = a.url;
    const deptInput = $("[data-a-dept-input]");
    if (deptInput) {
      deptInput.value = a.dept.id;
      $("[data-a-agent-input]").value = a.id;
    }
    modal.querySelectorAll("[data-a-tab]").forEach((b) => { b.disabled = !a.is_active; });
    modal.querySelectorAll("[data-a-panel]").forEach((p) => { p.hidden = true; });
    renderTasks(a);
    renderHistory(a);
    renderGuard(a);
    const skillRow = $("[data-a-skills]");
    skillRow.querySelectorAll(".skill").forEach((n) => n.remove());
    (a.skills || []).forEach((sk) => {
      const chip = node("span", "skill", sk.name);
      chip.title = sk.description;
      skillRow.append(chip);
    });
    skillRow.hidden = !(a.skills || []).length;
    modal.hidden = false;
    $("[data-close]").focus();
  }

  // ---------- chat ----------
  async function loadChat() {
    if (!current) return;
    const id = current.id;
    const log = $("[data-chat-log]");
    const status = $("[data-chat-status]");
    let data;
    try {
      const res = await fetch(`/api/agents/${id}/chat`, { credentials: "same-origin", cache: "no-store" });
      data = await res.json();
      if (!res.ok) throw new Error(data.error);
    } catch (err) {
      status.textContent = "Chat gagal dimuat.";
      return;
    }
    if (!current || current.id !== id) return;
    log.replaceChildren();
    data.messages.forEach((m) => {
      const li = node("li", "msg " + m.role + (m.status !== "done" ? " " + m.status : ""));
      const text = m.status === "pending" ? "sedang mengetik…" : m.content;
      li.append(node("div", "msg-text pre", text), node("small", null, m.time));
      log.append(li);
    });
    if (!data.messages.length) log.append(node("li", "empty", "Belum ada percakapan."));
    log.scrollTop = log.scrollHeight;
    const form = $("[data-chat-form]");
    form.querySelector("button").disabled = data.pending || !data.ready;
    status.textContent = data.ready ? (data.pending ? "Menunggu balasan…" : "") : data.ready_message;
    status.className = "small" + (data.ready ? "" : " notice error");
    clearTimeout(pollTimer);
    if (data.pending) pollTimer = setTimeout(loadChat, 2500);
  }

  const chatForm = $("[data-chat-form]");
  if (chatForm) {
    chatForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!current) return;
      const input = chatForm.querySelector("textarea");
      const message = input.value.trim();
      if (!message) return;
      chatForm.querySelector("button").disabled = true;
      const body = new URLSearchParams({ message });
      try {
        const res = await fetch(`/api/agents/${current.id}/chat`, {
          method: "POST", credentials: "same-origin", body,
          headers: { "X-CSRFToken": csrf },
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          $("[data-chat-status]").textContent = data.error || "Pesan gagal dikirim.";
          chatForm.querySelector("button").disabled = false;
          return;
        }
        input.value = "";
      } catch (err) {
        $("[data-chat-status]").textContent = "Pesan gagal dikirim.";
      }
      loadChat();
    });
  }

  window.openAgentProfile = open;
})();
