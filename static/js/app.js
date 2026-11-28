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

  // ---------- pop-up notifikasi (tugas rutin, persetujuan, dll.) ----------
  // Memeriksa server sendiri setiap 20 detik selama aplikasi terbuka (boleh di tab latar).
  // Tanpa layanan push pihak ketiga: gratis & lokal.
  let swReg = null;
  if ("serviceWorker" in navigator && window.isSecureContext) {
    navigator.serviceWorker.register("/sw.js").then((r) => { swReg = r; }).catch(() => {});
  }

  function toast(item) {
    let box = document.getElementById("toasts");
    if (!box) {
      box = document.createElement("div");
      box.id = "toasts";
      box.setAttribute("role", "status");
      box.setAttribute("aria-live", "polite");
      document.body.append(box);
    }
    const t = document.createElement("a");
    t.className = "toast";
    t.href = item.link || "/notifications";
    const b = document.createElement("strong");
    b.textContent = "Notifikasi";
    const p = document.createElement("span");
    p.textContent = item.title;
    t.append(b, p);
    box.append(t);
    setTimeout(() => t.remove(), 12000);
  }

  function popup(item) {
    if (!("Notification" in window) || Notification.permission !== "granted") return;
    const opts = { body: item.title, tag: "office-" + item.id, data: { url: item.link || "/notifications" },
      icon: "/static/img/logo.svg" };
    if (swReg) { swReg.showNotification("Virtual AI Office", opts); return; }
    try {
      const n = new Notification("Virtual AI Office", opts);
      n.onclick = () => { window.focus(); window.location.href = opts.data.url; };
    } catch (_) { /* Android tanpa service worker: cukup toast */ }
  }

  let lastNotif = parseInt(document.body.dataset.lastNotif || "", 10);
  async function pollNotifications() {
    try {
      const r = await fetch("/api/notifications/poll?after=" + lastNotif, { cache: "no-store", credentials: "same-origin" });
      if (!r.ok) return;
      const data = await r.json();
      data.items.forEach((item) => {
        lastNotif = Math.max(lastNotif, item.id);
        toast(item);
        popup(item);
      });
      document.querySelectorAll(".bell .count, .sidebar nav .count").forEach((c) => { c.textContent = data.unread; });
    } catch (_) { /* jaringan putus: coba lagi nanti */ }
  }
  if (!Number.isNaN(lastNotif)) setInterval(pollNotifications, 20000);

  // Tombol izin pop-up (harus dari klik pengguna)
  document.querySelectorAll("[data-enable-popup]").forEach((btn) => {
    const status = document.querySelector("[data-popup-status]");
    const show = () => {
      if (!status) return;
      if (!("Notification" in window)) status.textContent = "Browser ini tidak mendukung pop-up notifikasi.";
      else if (!window.isSecureContext) status.textContent = "Pop-up hanya bisa di HTTPS (alamat Tailscale) atau di komputer ini.";
      else status.textContent = { granted: "Pop-up aktif di perangkat ini.", denied: "Pop-up diblokir; izinkan dari pengaturan situs di browser.",
        default: "Pop-up belum diizinkan." }[Notification.permission];
    };
    show();
    btn.addEventListener("click", async () => {
      if ("Notification" in window) await Notification.requestPermission();
      show();
      if (Notification.permission === "granted") popup({ id: "test", title: "Pop-up notifikasi aktif di perangkat ini.", link: "/notifications" });
    });
  });

  // Pintasan pilihan hari di form tugas rutin
  document.querySelectorAll("[data-days]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const on = btn.dataset.days.split(",").filter(Boolean);
      document.querySelectorAll('.day-picker input[name="days"]').forEach((cb) => { cb.checked = on.includes(cb.value); });
    });
  });

  // Form Tugas Baru: tampilkan jadwal hanya untuk jenis "Rutin terjadwal"
  const schedule = document.querySelector("[data-schedule]");
  document.querySelectorAll("[data-kind]").forEach((r) => {
    r.addEventListener("change", () => {
      const on = r.checked && r.value === "routine";
      schedule.hidden = !on;
      schedule.disabled = !on;
    });
  });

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
