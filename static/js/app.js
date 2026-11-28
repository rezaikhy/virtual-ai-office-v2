// Interaksi umum: jam, menu, konfirmasi, filter tabel, pilihan agen per departemen.
(function () {
  "use strict";
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
  const pad = (n) => String(n).padStart(2, "0");

  function tick() {
    const d = new Date();
    const time = pad(d.getHours()) + ":" + pad(d.getMinutes());
    document.querySelectorAll('[data-clock="time"]').forEach((el) => { el.textContent = time; });
    document.querySelectorAll('[data-clock="full"]').forEach((el) => {
      el.textContent = pad(d.getDate()) + " " + MONTHS[d.getMonth()] + " " + d.getFullYear() + " " + time;
    });
  }
  tick();
  setInterval(tick, 15000);

  // Sidebar (mobile)
  const sidebar = document.getElementById("sidebar");
  const scrim = document.getElementById("scrim");
  const menuBtn = document.getElementById("menu-btn");
  function setMenu(open) {
    if (!sidebar) return;
    sidebar.classList.toggle("open", open);
    scrim.hidden = !open;
    menuBtn.setAttribute("aria-expanded", String(open));
  }
  if (menuBtn) menuBtn.addEventListener("click", () => setMenu(!sidebar.classList.contains("open")));
  if (scrim) scrim.addEventListener("click", () => setMenu(false));

  // Menu profil
  const userBtn = document.getElementById("user-btn");
  const userPop = document.getElementById("user-pop");
  if (userBtn) {
    userBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      userPop.hidden = !userPop.hidden;
      userBtn.setAttribute("aria-expanded", String(!userPop.hidden));
    });
    document.addEventListener("click", (e) => {
      if (!userPop.hidden && !userPop.contains(e.target)) {
        userPop.hidden = true;
        userBtn.setAttribute("aria-expanded", "false");
      }
    });
  }
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (userPop && !userPop.hidden) { userPop.hidden = true; userBtn.focus(); }
    setMenu(false);
  });

  // Konfirmasi tindakan berisiko
  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (e) => {
      if (!window.confirm(form.dataset.confirm)) e.preventDefault();
    });
  });

  // Tab filter tabel di sisi klien (dashboard)
  document.querySelectorAll("[data-filter-tabs]").forEach((tabs) => {
    const table = document.getElementById(tabs.dataset.filterTabs);
    tabs.querySelectorAll("button").forEach((btn) => {
      btn.addEventListener("click", () => {
        tabs.querySelectorAll("button").forEach((b) => {
          b.classList.toggle("on", b === btn);
          b.setAttribute("aria-selected", String(b === btn));
        });
        const allowed = btn.dataset.filter.split(" ").filter(Boolean);
        table.querySelectorAll("tbody tr").forEach((tr) => {
          tr.hidden = allowed.length > 0 && !allowed.includes(tr.dataset.status);
        });
      });
    });
  });

  // Form tugas: hanya tampilkan agen dari departemen terpilih
  const deptSel = document.querySelector("[data-dept-select]");
  const agentSel = document.querySelector("[data-agent-select]");
  if (deptSel && agentSel) {
    const sync = () => {
      agentSel.querySelectorAll("option[data-dept]").forEach((opt) => {
        const match = !deptSel.value || opt.dataset.dept === deptSel.value;
        opt.hidden = !match;
        opt.disabled = !match;
        if (!match && opt.selected) agentSel.value = "";
      });
    };
    deptSel.addEventListener("change", sync);
    sync();
  }

  // Muat ulang otomatis selama Claude sedang mengerjakan tugas
  const auto = document.querySelector("[data-autorefresh]");
  if (auto) setTimeout(() => window.location.reload(), parseInt(auto.dataset.autorefresh, 10) * 1000);

  // Status sistem nyata: cek /api/health berkala
  const sys = document.getElementById("sys-card");
  async function health() {
    let ok = false;
    try {
      const r = await fetch("/api/health", { cache: "no-store" });
      ok = r.ok && (await r.json()).status === "ok";
    } catch (_) { ok = false; }
    if (!sys) return;
    sys.classList.toggle("down", !ok);
    sys.querySelector("strong").textContent = ok ? "Sistem Normal" : "Server tidak merespons";
  }
  if (sys) setInterval(health, 60000);
})();
