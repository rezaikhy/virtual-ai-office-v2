// Peta kantor 2D isometrik: digambar sebagai SVG dari data /api/office.
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const U = 12;           // px per unit lantai
  const CELL = 10;        // ukuran 1 sel ruangan (unit)
  const GAP = 0.45;
  const WALL = 2.6;       // tinggi dinding belakang
  // [aksen, lantai, dinding]
  const PALETTE = {
    blue: ["#3b82f6", "#d3e5ff", "#b4d1ff"], violet: ["#8b5cf6", "#e6dcff", "#cdbcff"],
    orange: ["#f97316", "#ffe2c9", "#ffc99c"], green: ["#22a55b", "#d3f1de", "#ade4c1"],
    rose: ["#f43f5e", "#ffd9e0", "#ffb8c5"], cyan: ["#06a5c4", "#cdf2f9", "#a3e5f2"],
    indigo: ["#4f5bd5", "#dadfff", "#bcc4ff"], purple: ["#a855f7", "#ecdcff", "#d8bbff"],
    pink: ["#e64596", "#ffd8ea", "#ffb6d6"], amber: ["#e9a23b", "#ffeccb", "#ffdba0"],
  };
  // Posisi ruangan [x, y, lebar, dalam] dalam sel; ruangan baru ditaruh otomatis di baris bawah.
  const LAYOUT = {
    content: [0, 0, 1, 1], research: [1, 0, 1, 1], finance: [2, 0, 1, 1], manager: [3, 0, 1, 1],
    data: [0, 1, 1, 1], meeting: [1, 1, 2, 1], opportunity: [3, 1, 1, 1],
    software: [0, 2, 1, 1], freelance: [1, 2, 1, 1], lounge: [2, 2, 2, 1],  // Lounge lebar & paling depan
  };
  const SHIRT = { working: null, waiting: "#f29b1d", idle: "#7c8aa5" };
  const PALETTE_SHIRT = ["#3b82f6", "#e64596", "#22a55b", "#8b5cf6", "#f97316", "#06a5c4", "#4f5bd5", "#e9a23b"];
  let lounge = [];   // posisi kepala agen di Lounge, untuk gelembung obrolan

  const P = (x, y, z) => [(x - y) * U * 0.866, (x + y) * U * 0.5 - (z || 0) * U];
  const pts = (list) => list.map((p) => P(p[0], p[1], p[2]).map((n) => n.toFixed(1)).join(",")).join(" ");

  function el(tag, attrs, parent) {
    const node = document.createElementNS(NS, tag);
    for (const k in attrs) node.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(node);
    return node;
  }

  function shade(hex, amt) {
    const n = parseInt(hex.slice(1), 16);
    const f = (v) => Math.max(0, Math.min(255, Math.round(v + amt)));
    return "#" + ((f(n >> 16) << 16) | (f((n >> 8) & 255) << 8) | f(n & 255)).toString(16).padStart(6, "0");
  }

  // Kotak isometrik: atas, sisi depan-kiri, sisi depan-kanan.
  function box(g, x, y, z, w, d, h, color, cls) {
    const grp = el("g", cls ? { class: cls } : {}, g);
    el("polygon", { points: pts([[x, y + d, z], [x + w, y + d, z], [x + w, y + d, z + h], [x, y + d, z + h]]), fill: shade(color, -28) }, grp);
    el("polygon", { points: pts([[x + w, y, z], [x + w, y + d, z], [x + w, y + d, z + h], [x + w, y, z + h]]), fill: shade(color, -14) }, grp);
    el("polygon", { points: pts([[x, y, z + h], [x + w, y, z + h], [x + w, y + d, z + h], [x, y + d, z + h]]), fill: color }, grp);
    return grp;
  }

  function figure(g, x, y, z, shirt, status, name) {
    const [sx, sy] = P(x, y, z);
    const f = el("g", { class: "agent-fig " + status }, g);
    el("title", {}, f).textContent = name;
    el("ellipse", { cx: sx, cy: sy + 1, rx: 9, ry: 3.6, fill: "rgba(20,35,70,.18)" }, f);
    const body = el("g", { class: "body" }, f);
    el("rect", { x: sx - 7.5, y: sy - 22, width: 15, height: 21, rx: 6.5, fill: shirt }, body);
    el("circle", { cx: sx, cy: sy - 28.5, r: 6.8, fill: "#f6cfae" }, body);
    el("path", { d: `M${sx - 7} ${sy - 29.5} a7 7 0 0 1 14 0 q-7 -3.2 -14 0z`, fill: "#3a2b26" }, body);
    return { g: f, x: sx, y: sy - 37 };
  }

  // Obrolan santai agen di Lounge: teks tetap di sisi klien, tanpa memanggil AI.
  const CHATTER = [
    "Kopi dulu ☕", "Siap kalau ada tugas!", "Giliranmu main 🎮", "Skor 3–2 nih",
    "Tadi laporannya beres?", "Istirahat sebentar 😄", "Ada ide konten baru", "Yuk tanding lagi",
    "Menunggu arahan Owner", "Data minggu ini rapi", "Siapa mau teh?", "Nice shot! 🏓",
  ];
  let chatTimer = null;
  function startChatter(svg, people) {
    clearInterval(chatTimer);
    if (!people.length) return;
    const layer = el("g", { class: "chatter", "aria-hidden": "true" }, svg);
    const say = () => {
      layer.replaceChildren();
      const picks = people.length > 1 ? 2 : 1;
      const used = new Set();
      for (let i = 0; i < picks; i++) {
        let p;
        do { p = people[Math.floor(Math.random() * people.length)]; } while (used.has(p) && used.size < people.length);
        used.add(p);
        const text = CHATTER[Math.floor(Math.random() * CHATTER.length)];
        const w = text.length * 6.4 + 18;
        const b = el("g", { class: "bubble" }, layer);
        el("rect", { x: p.x - w / 2, y: p.y - 24, width: w, height: 21, rx: 10, fill: "#ffffff", stroke: "#d9dfeb" }, b);
        el("path", { d: `M${p.x - 4} ${p.y - 3.5} l4 6 l4 -6z`, fill: "#ffffff", stroke: "#d9dfeb" }, b);
        el("text", { x: p.x, y: p.y - 9.5, "text-anchor": "middle" }, b).textContent = text;
      }
    };
    say();
    chatTimer = setInterval(say, 3200);
  }

  function plant(g, x, y, z) {
    box(g, x, y, z, 0.9, 0.9, 0.9, "#e9e4dc");
    const [sx, sy] = P(x + 0.45, y + 0.45, z + 0.9);
    el("circle", { cx: sx, cy: sy - 5, r: 5.2, fill: "#3fa45b" }, g);
    el("circle", { cx: sx - 3, cy: sy - 8, r: 3.6, fill: "#57bf71" }, g);
    el("circle", { cx: sx + 3, cy: sy - 9, r: 3.2, fill: "#4bb466" }, g);
  }

  function desk(g, x, y, agent, accent) {
    box(g, x + 0.9, y + 1.9, 0, 1.1, 1.1, 0.8, "#5b6478");                  // kursi
    box(g, x, y, 0, 2.9, 1.5, 1.2, "#f7f8fb");                              // meja
    box(g, x + 0.8, y + 0.15, 1.2, 1.4, 0.25, 1.15, "#2b3448");             // monitor
    if (agent && agent.status === "working") {
      el("polygon", { points: pts([[x + 0.9, y + 0.4, 1.35], [x + 2.1, y + 0.4, 1.35], [x + 2.1, y + 0.4, 2.2], [x + 0.9, y + 0.4, 2.2]]), fill: "#7fb2ff", class: "screen-glow" }, g);
    }
    if (agent && agent.status === "working") figure(g, x + 1.45, y + 2.5, 0.6, accent, "working", agent.name + " — " + agent.status_label);
  }

  let labelTop = 0;
  function roomLabel(g, room, cx, cy, accent) {
    labelTop = Math.min(labelTop, cy - 16);
    const lab = el("g", { class: "label" }, g);
    const w = room.name.length * 7.3 + 30;
    el("rect", { x: cx - w / 2, y: cy - 13, width: w, height: 24, rx: 12, fill: accent }, lab);
    el("circle", { cx: cx - w / 2 + 13, cy: cy - 1, r: 5, fill: "#fff", opacity: 0.9 }, lab);
    el("text", { x: cx - w / 2 + 23, y: cy + 3.6 }, lab).textContent = room.name;
    if (room.kind === "facility" && room.agents.length === 0) return;
    const txt = room.active_count + (room.slug === "lounge" ? " Santai" : room.slug === "meeting" ? " Rapat" : " Aktif");
    const cw = txt.length * 6.6 + 24;
    const c = el("g", { class: "count" }, g);
    el("rect", { x: cx - cw / 2, y: cy + 15, width: cw, height: 20, rx: 10 }, c);
    el("circle", { cx: cx - cw / 2 + 11, cy: cy + 25, r: 3.6, fill: room.active_count ? "#1fae5b" : "#a4adbf" }, c);
    el("text", { x: cx - cw / 2 + 19, y: cy + 29 }, c).textContent = txt;
  }

  function drawRoom(svg, room, rect, onOpen) {
    const [cx0, cy0, cw, ch] = rect;
    const x0 = cx0 * CELL + GAP, y0 = cy0 * CELL + GAP;
    const W = cw * CELL - 2 * GAP, D = ch * CELL - 2 * GAP;
    const [accent, floor, wall] = PALETTE[room.color] || PALETTE.blue;

    const g = el("g", { class: "room", tabindex: "0", role: "button", "data-slug": room.slug }, svg);
    g.setAttribute("aria-label", `${room.name}: ${room.agents.length} agen, ${room.task_count} tugas aktif. Tekan Enter untuk detail.`);
    // dinding belakang (kiri & kanan)
    el("polygon", { points: pts([[x0, y0, 0], [x0, y0 + D, 0], [x0, y0 + D, WALL], [x0, y0, WALL]]), fill: wall, opacity: 0.85 }, g);
    el("polygon", { points: pts([[x0, y0, 0], [x0 + W, y0, 0], [x0 + W, y0, WALL], [x0, y0, WALL]]), fill: shade(wall, 10), opacity: 0.9 }, g);
    el("polygon", { class: "floor", points: pts([[x0, y0, 0], [x0 + W, y0, 0], [x0 + W, y0 + D, 0], [x0, y0 + D, 0]]), fill: floor }, g);
    // dinding depan rendah (kaca)
    el("polygon", { points: pts([[x0, y0 + D, 0], [x0 + W, y0 + D, 0], [x0 + W, y0 + D, 0.7], [x0, y0 + D, 0.7]]), fill: "#ffffff", opacity: 0.55 }, g);
    el("polygon", { points: pts([[x0 + W, y0, 0], [x0 + W, y0 + D, 0], [x0 + W, y0 + D, 0.7], [x0 + W, y0, 0.7]]), fill: "#ffffff", opacity: 0.45 }, g);

    const inner = el("g", {}, g);
    if (room.slug === "meeting") {
      box(inner, x0 + 3, y0 + 3.2, 0, W - 6, 2.6, 1.0, "#fbfbfd");
      const seats = room.agents.slice(0, 8);
      seats.forEach((a, i) => {
        const sx = x0 + 3.6 + (i % 4) * ((W - 7) / 3);
        figure(inner, sx, i < 4 ? y0 + 2.4 : y0 + 7, 0.3, SHIRT.waiting, "waiting", a.name + " — " + a.status_label);
      });
      plant(inner, x0 + 0.6, y0 + 0.6, 0);
    } else if (room.slug === "lounge") {
      // sofa di dinding belakang, meja game di tengah, agen berkumpul mengelilinginya
      box(inner, x0 + 0.6, y0 + 0.6, 0, 5.5, 1.5, 1.0, "#c9b79c");               // sofa
      box(inner, x0 + 0.6, y0 + 0.6, 1.0, 5.5, 0.45, 0.9, "#b9a586");
      box(inner, x0 + 2.0, y0 + 4.2, 0, 3.4, 2.0, 1.0, "#2f8f5b");               // meja ping-pong
      el("polygon", { points: pts([[x0 + 3.7, y0 + 4.2, 1.0], [x0 + 3.7, y0 + 6.2, 1.0], [x0 + 3.7, y0 + 6.2, 1.4], [x0 + 3.7, y0 + 4.2, 1.4]]), fill: "#ffffff", opacity: 0.85 }, inner);
      box(inner, x0 + 11, y0 + 3.6, 0, 3.0, 3.0, 0.8, "#f2ede6");                // meja kopi/papan game
      box(inner, x0 + 11.8, y0 + 4.4, 0.8, 1.4, 1.4, 0.15, "#3a2b26");
      box(inner, x0 + W - 2.2, y0 + 0.6, 0, 1.5, 0.9, 2.2, "#4b5568");          // mesin arcade
      el("polygon", { points: pts([[x0 + W - 2.0, y0 + 1.5, 1.2], [x0 + W - 1.0, y0 + 1.5, 1.2], [x0 + W - 1.0, y0 + 1.5, 1.9], [x0 + W - 2.0, y0 + 1.5, 1.9]]), fill: "#8fd3ff", class: "screen-glow" }, inner);
      plant(inner, x0 + 0.2, y0 + D - 1.2, 0);
      plant(inner, x0 + 8.2, y0 + 0.4, 0);
      // dua kelompok: main ping-pong dan ngobrol di meja kopi
      const spots = [[1.2, 5.2], [6.2, 5.2], [3.7, 7.6], [10.2, 3.0], [14.8, 4.4], [12.4, 7.6], [10.2, 6.6], [15.2, 7.0]];
      room.agents.slice(0, spots.length).forEach((a, i) => {
        const [dx, dy] = spots[i];
        lounge.push(figure(inner, x0 + dx, y0 + dy, 0, PALETTE_SHIRT[i % PALETTE_SHIRT.length], "idle", a.name + " — " + a.status_label));
      });
    } else {
      // meja per agen (maks 4 terlihat); agen bekerja duduk di mejanya
      const desks = Math.max(1, Math.min(4, room.agents.length));
      const cols = desks > 2 ? 2 : desks;
      for (let i = 0; i < desks; i++) {
        const dx = x0 + 1.2 + (i % cols) * (W / cols);
        const dy = y0 + 1.2 + Math.floor(i / cols) * 4.2;
        desk(inner, dx, dy, room.agents[i], accent);
      }
      plant(inner, x0 + 0.15, y0 + D - 1.1, 0);
    }
    const [lx, ly] = P(x0 + W / 2, y0 + D / 2, WALL + 3.5);
    roomLabel(g, room, lx, ly - 4, accent);

    const open = () => onOpen(room, g);
    g.addEventListener("click", open);
    g.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); }
    });
  }

  function render(host, data, onOpen) {
    const svg = el("svg", { role: "group", "aria-label": "Peta kantor virtual" });
    labelTop = 0;
    lounge = [];
    const rects = [];
    let extra = 0;
    data.rooms.forEach((room) => {
      const r = LAYOUT[room.slug] || [extra % 4, 3 + Math.floor(extra++ / 4), 1, 1];
      rects.push([room, r]);
    });
    const maxX = Math.max(...rects.map(([, r]) => r[0] + r[2])) * CELL;
    const maxY = Math.max(...rects.map(([, r]) => r[1] + r[3])) * CELL;
    // pelat dasar gedung
    const base = el("g", {}, svg);
    el("polygon", { points: pts([[-0.6, -0.6, 0], [maxX + 0.6, -0.6, 0], [maxX + 0.6, maxY + 0.6, 0], [-0.6, maxY + 0.6, 0]]), fill: "#f4f6fa" }, base);
    el("polygon", { points: pts([[-0.6, maxY + 0.6, 0], [maxX + 0.6, maxY + 0.6, 0], [maxX + 0.6, maxY + 0.6, -1.4], [-0.6, maxY + 0.6, -1.4]]), fill: "#cfd6e4" }, base);
    el("polygon", { points: pts([[maxX + 0.6, -0.6, 0], [maxX + 0.6, maxY + 0.6, 0], [maxX + 0.6, maxY + 0.6, -1.4], [maxX + 0.6, -0.6, -1.4]]), fill: "#dde3ee" }, base);

    // urutan gambar: dari belakang ke depan menurut sudut terjauh ruangan
    rects.sort((a, b) => (a[1][0] + a[1][2] + a[1][1] + a[1][3]) - (b[1][0] + b[1][2] + b[1][1] + b[1][3]));
    rects.forEach(([room, r]) => drawRoom(svg, room, r, onOpen));

    const [minx] = P(0, maxY, 0), [maxx] = P(maxX, 0, 0);
    const top = Math.min(labelTop, P(0, 0, WALL)[1]), bottom = P(maxX, maxY, -1.6)[1];
    svg.setAttribute("viewBox", `${(minx - 14).toFixed(0)} ${(top - 10).toFixed(0)} ${(maxx - minx + 28).toFixed(0)} ${(bottom - top + 20).toFixed(0)}`);
    host.replaceChildren(svg);
    startChatter(svg, lounge);
  }

  // ---------- drawer detail ruangan ----------
  function li(list, text, sub, href, badgeCls, badgeText) {
    const item = document.createElement("li");
    const a = document.createElement(href ? "a" : "span");
    if (href) a.href = href;
    const span = document.createElement("span");
    const strong = document.createElement("strong");
    strong.textContent = text;
    const small = document.createElement("small");
    small.textContent = sub || "";
    span.append(strong, small);
    a.append(span);
    item.append(a);
    if (badgeText) {
      const b = document.createElement("span");
      b.className = "badge " + badgeCls;
      b.append(document.createElement("i"), badgeText);
      item.append(b);
    }
    list.append(item);
  }

  function setupDrawer(drawer) {
    let lastFocus = null;
    let lastRoom = null;
    const close = () => {
      drawer.hidden = true;
      if (lastRoom) lastRoom.classList.remove("sel");
      if (lastFocus) lastFocus.focus();
    };
    drawer.addEventListener("click", (e) => { if (e.target === drawer) close(); });
    drawer.querySelector("[data-close]").addEventListener("click", close);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !drawer.hidden) close(); });

    return function open(room, node, pending) {
      lastFocus = node;
      if (lastRoom) lastRoom.classList.remove("sel");
      lastRoom = node;
      node.classList.add("sel");
      const chip = drawer.querySelector("[data-room-chip]");
      chip.className = "room-chip c-" + room.color;
      chip.textContent = room.kind === "facility" ? "Fasilitas" : "Departemen";
      drawer.querySelector("[data-room-name]").textContent = room.name;
      drawer.querySelector("[data-room-desc]").textContent = room.description || "";
      const agents = drawer.querySelector("[data-room-agents]");
      agents.replaceChildren();
      room.agents.forEach((a) => li(agents, a.name, a.title + (a.model ? " · " + a.model : ""), a.url, "ag-" + a.status, a.status_label));
      if (!room.agents.length) li(agents, room.slug === "lounge" ? "Tidak ada agen siaga" : "Belum ada agen", "", null);
      const tasks = drawer.querySelector("[data-room-tasks]");
      tasks.replaceChildren();
      room.tasks.forEach((t) => li(tasks, t.title, (t.agent ? "PIC: " + t.agent : "Belum ada PIC") + " · " + t.model, t.url, "st-" + t.status, t.status_label));
      if (!room.tasks.length) li(tasks, "Tidak ada tugas aktif", "", null);
      drawer.querySelector("[data-room-taskcount]").textContent = room.task_count ? "(" + room.task_count + ")" : "";
      const extra = drawer.querySelector("[data-room-extra]");
      extra.replaceChildren();
      if (room.slug === "meeting" && pending && pending.length) {
        const h = document.createElement("h3");
        h.textContent = "Menunggu keputusan Owner";
        const ul = document.createElement("ul");
        ul.className = "mini-list";
        pending.forEach((p) => li(ul, p.title, "#" + p.id, "/approvals/" + p.id));
        extra.append(h, ul);
      }
      drawer.querySelector("[data-room-link]").href = room.url;
      drawer.hidden = false;
      drawer.querySelector("[data-close]").focus();
    };
  }

  async function init(host) {
    const drawer = document.getElementById(host.dataset.drawer);
    const open = drawer ? setupDrawer(drawer) : null;
    const stamp = document.querySelector("[data-map-updated]");
    host.innerHTML = '<div class="loading">Memuat peta kantor…</div>';
    async function load() {
      try {
        const res = await fetch("/api/office", { cache: "no-store", credentials: "same-origin" });
        if (res.status === 401) { window.location.href = "/login"; return; }
        if (!res.ok) throw new Error(res.status);
        const data = await res.json();
        render(host, data, (room, node) => open && open(room, node, data.pending_approvals));
        if (stamp) stamp.textContent = data.generated_at;
      } catch (err) {
        host.innerHTML = '<div class="loading">Peta kantor gagal dimuat. Muat ulang halaman.</div>';
      }
    }
    await load();
    const every = parseInt(document.body.dataset.refresh || "0", 10);
    if (every > 0) {
      setInterval(() => { if (drawer && !drawer.hidden) return; load(); }, every * 1000);
    }
  }

  document.querySelectorAll("[data-office-map]").forEach(init);
})();
