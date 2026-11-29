// Peta kantor 2D isometrik: digambar sebagai SVG dari data /api/office.
// Semua status/angka berasal dari database; animasi hanya hiasan visual.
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
    teal: ["#0f9488", "#cdf1eb", "#a6e3d9"], slate: ["#52617a", "#e1e6ee", "#c7cfdc"],
  };
  // Posisi ruangan [x, y, lebar, dalam] dalam sel (grid 4x4). Ruangan baru ditaruh otomatis di bawah.
  const LAYOUT = {
    content: [0, 0, 1, 1], research: [1, 0, 1, 1], investment: [2, 0, 1, 1], finance: [3, 0, 1, 1],
    data: [0, 1, 1, 1], meeting: [1, 1, 2, 1], opportunity: [3, 1, 1, 1],
    software: [0, 2, 2, 1], qa: [2, 2, 1, 1], manager: [3, 2, 1, 1],
    freelance: [0, 3, 1, 1], lounge: [1, 3, 3, 1],   // Lounge lebar & paling depan
  };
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

  // Avatar agen: label nama di atas kepala, bisa diklik untuk membuka profil.
  function figure(g, x, y, z, shirt, agent) {
    const [sx, sy] = P(x, y, z);
    const f = el("g", { class: "agent-fig " + agent.status, tabindex: "0", role: "button",
      "data-agent-id": agent.id, "data-home": agent.home || "" }, g);
    f.setAttribute("aria-label", `${agent.name}, ${agent.title || "agen"}: ${agent.status_label}. Buka profil.`);
    el("title", {}, f).textContent = `${agent.name} — ${agent.status_label}`;
    el("ellipse", { cx: sx, cy: sy + 1, rx: 9, ry: 3.6, fill: "rgba(20,35,70,.18)" }, f);
    const body = el("g", { class: "body" }, f);
    el("rect", { x: sx - 7.5, y: sy - 22, width: 15, height: 21, rx: 6.5, fill: shirt }, body);
    el("circle", { cx: sx, cy: sy - 28.5, r: 6.8, fill: "#f6cfae" }, body);
    el("path", { d: `M${sx - 7} ${sy - 29.5} a7 7 0 0 1 14 0 q-7 -3.2 -14 0z`, fill: "#3a2b26" }, body);
    el("text", { class: "name-tag", x: sx, y: sy - 39, "text-anchor": "middle" }, f).textContent = agent.name;
    const open = (e) => {
      e.stopPropagation();
      if (window.openAgentProfile) window.openAgentProfile(agent.id, f);
    };
    f.addEventListener("click", open);
    f.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(e); }
    });
    return { g: f, x: sx, y: sy - 50 };
  }

  // ---------- rutinitas agen tanpa tugas (animasi lokal, tanpa AI/kuota) ----------
  // Agen siaga bergantian: duduk di meja kantornya -> jalan lewat lorong ke Lounge ->
  // mondar-mandir & ngobrol -> kadang kembali ke meja. Status tetap dari database.
  const reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const SPEED = 2.4;                 // unit lantai per detik
  const walkers = new Map();         // id agen -> keadaan pejalan (bertahan antar-refresh peta)
  let seats = {};                    // id agen -> {x, y, rect} posisi berdiri di meja
  let loungeSpots = [];              // titik berdiri di Lounge (koordinat lantai)
  let loungeRect = null;
  let walkLayer = null;
  let loopRunning = false;
  // Tugas masuk untuk Zahra (dari /api/office "dispatch"): penanda di meja + misi jalan.
  let marks = {};                    // id agen -> "new" | "checked"
  let missions = {};                 // id agen -> "desk" | "meet:<urutan>"
  let meetSpots = [];                // titik berdiri briefing di Ruang Meeting
  let roleText = {};                 // id agen -> teks gelembung peran (Zahra koordinasi, Lead mengawasi)
  const rand = (a, b) => a + Math.random() * (b - a);
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

  function freeSpot(except) {
    const used = new Set([...walkers.values()].map((w) => w.spot).filter((s) => s != null && s !== except));
    const free = loungeSpots.map((_, i) => i).filter((i) => !used.has(i));
    const pool = free.length ? free : loungeSpots.map((_, i) => i);
    return pool[Math.floor(Math.random() * pool.length)];
  }

  // Rute meja -> Lounge lewat lorong antar-ruangan (garis kelipatan CELL).
  function routeToLounge(seat, spot) {
    const target = loungeSpots[spot];
    if (!seat || !loungeRect) return [target];
    const [cx, cy, cw, ch] = seat.rect;
    const [lx, ly, lw] = loungeRect;
    const loungeTop = ly * CELL + 0.2;
    if (cy + ch <= ly) {
      const front = (cy + ch) * CELL;                        // lorong di depan ruangan
      const lanes = [];
      for (let k = lx; k <= lx + lw; k++) lanes.push(k * CELL);
      const lane = lanes.reduce((best, x) => (Math.abs(x - seat.x) < Math.abs(best - seat.x) ? x : best), lanes[0]);
      return [[seat.x, front], [lane, front], [lane, loungeTop], target];
    }
    // ruangan sebaris dengan Lounge: keluar lewat sisi kanan/kiri
    const side = (cx + cw) * CELL <= lx * CELL ? (cx + cw) * CELL : cx * CELL;
    return [[side, seat.y], target];
  }

  // Rute umum lewat lorong: keluar ke lorong depan ruangan asal, lewat lorong antar-kolom, masuk dari depan.
  function routeTo([fx, fy], [tx, ty]) {
    const front = (y) => (Math.floor(y / CELL) + 1) * CELL;
    const [y1, y2] = [front(fy), front(ty)].sort((a, b) => a - b);
    // lorong vertikal yang tidak membelah ruangan lebar (mis. Software, Ruang Meeting, Lounge)
    const clear = (x) => !Object.values(LAYOUT).some(([rx, ry, rw, rh]) =>
      x > rx * CELL && x < (rx + rw) * CELL && ry * CELL < y2 && (ry + rh) * CELL > y1);
    const lanes = [0, 1, 2, 3, 4].map((k) => k * CELL).filter(clear);
    const lane = lanes.reduce((best, x) => (Math.abs(x - tx) < Math.abs(best - tx) ? x : best), lanes[0] ?? 0);
    return [[fx, front(fy)], [lane, front(fy)], [lane, front(ty)], [tx, front(ty)], [tx, ty]];
  }

  function missionTarget(id, m) {
    if (m === "desk" || m === "work") return seats[id] ? [seats[id].x, seats[id].y] : null;
    if (m && m.startsWith("meet:")) return meetSpots[Number(m.slice(5)) % (meetSpots.length || 1)] || null;
    return null;
  }

  function applyMission(w) {
    const m = missions[w.agent.id] || null;
    const target = missionTarget(w.agent.id, m);
    if (m && target && w.mission !== m) {
      const near = Math.hypot(target[0] - w.x, target[1] - w.y) < 0.5;
      Object.assign(w, { mission: m, spot: null, state: "mission", until: Infinity,
        path: near ? [] : routeTo([w.x, w.y], target) });
    } else if (!m && w.mission) {
      w.mission = null;
      w.spot = freeSpot();
      w.path = routeTo([w.x, w.y], loungeSpots[w.spot]);
      w.state = "toLounge";
    }
    syncWorkBubble(w);
  }

  // Gelembung "sedang bekerja": agen yang duduk mengerjakan tugas, atau kembali ke meja setelah briefing.
  function workBubble(parent, x, y, text = "💻 Proses…") {
    const bw = text.length * 6.4 + 16;
    const b = el("g", { class: "bubble work", "aria-hidden": "true" }, parent);
    el("rect", { x: x - bw / 2, y: y - 21, width: bw, height: 21, rx: 10, fill: "#eef5ff", stroke: "#9cc2ff" }, b);
    el("path", { d: `M${x - 4} ${y - 0.5} l4 6 l4 -6z`, fill: "#eef5ff", stroke: "#9cc2ff" }, b);
    el("text", { x, y: y - 6.5, "text-anchor": "middle" }, b).textContent = text;
    return b;
  }

  function syncWorkBubble(w) {
    const on = w.mission === "work" && !w.path.length;
    if (on && !(w.workBubble && w.workBubble.isConnected)) w.workBubble = workBubble(w.el, 0, -51, roleText[w.agent.id]);
    if (!on && w.workBubble) { w.workBubble.remove(); w.workBubble = null; }
  }

  function inboxMark(g, x, y, state) {
    const [sx, sy] = P(x + 1.5, y + 0.3, 3.6);
    const m = el("g", { class: "inbox-mark " + state }, g);
    el("title", {}, m).textContent = state === "new" ? "Tugas masuk, belum dicek" : "Tugas sudah dicek";
    el("circle", { cx: sx, cy: sy, r: 7.5, fill: state === "new" ? "#f59e0b" : "#1fae5b", stroke: "#ffffff", "stroke-width": 2 }, m);
    el("text", { x: sx, y: sy + 3.8, "text-anchor": "middle" }, m).textContent = state === "new" ? "!" : "✓";
  }

  function makeWalkerEl(w) {
    const wrap = el("g", { class: "walker" }, walkLayer);
    figure(wrap, 0, 0, 0, w.shirt, w.agent);
    w.el = wrap;
    w.bubble = null;
    place(w);
  }

  function place(w) {
    const [sx, sy] = P(w.x, w.y, 0);
    w.el.setAttribute("transform", `translate(${sx.toFixed(1)},${sy.toFixed(1)})`);
    w.el.classList.toggle("walking", w.path.length > 0);
  }

  function syncWalkers(idleAgents) {
    const ids = new Set(idleAgents.map((a) => a.id));
    for (const id of [...walkers.keys()]) if (!ids.has(id)) walkers.delete(id);
    idleAgents.forEach((a, i) => {
      let w = walkers.get(a.id);
      if (!w) {
        const seat = seats[a.id];
        const atDesk = seat && Math.random() < 0.4;
        w = { agent: a, path: [], spot: null, shirt: PALETTE_SHIRT[i % PALETTE_SHIRT.length] };
        if (atDesk) {
          Object.assign(w, { x: seat.x, y: seat.y, state: "desk", until: performance.now() + rand(2, 18) * 1000 });
        } else {
          w.spot = freeSpot();
          const [x, y] = loungeSpots[w.spot] || [0, 0];
          Object.assign(w, { x, y, state: "lounge", until: performance.now() + rand(4, 30) * 1000 });
        }
        walkers.set(a.id, w);
      }
      w.agent = a;
      makeWalkerEl(w);
      applyMission(w);
      place(w);
    });
    if (!loopRunning) { loopRunning = true; requestAnimationFrame(tick); }
  }

  let lastT = performance.now(), lastSort = 0;
  function tick(now) {
    const dt = Math.min(0.1, (now - lastT) / 1000);
    lastT = now;
    for (const w of walkers.values()) {
      if (!w.el || !w.el.isConnected) continue;
      if (w.path.length) {
        const [tx, ty] = w.path[0];
        const dx = tx - w.x, dy = ty - w.y, dist = Math.hypot(dx, dy), step = SPEED * dt;
        if (dist <= step) { w.x = tx; w.y = ty; w.path.shift(); } else { w.x += dx / dist * step; w.y += dy / dist * step; }
        if (!w.path.length) {
          w.state = w.state === "mission" ? "mission" : w.state === "toDesk" ? "desk" : "lounge";
          w.until = w.state === "mission" ? Infinity : now + (w.state === "desk" ? rand(8, 22) : rand(14, 40)) * 1000;
          syncWorkBubble(w);
        }
        place(w);
      } else if (now > w.until) {
        const seat = seats[w.agent.id];
        if (w.state === "desk") {
          w.spot = freeSpot();
          w.path = routeToLounge(seat, w.spot);
          w.state = "toLounge";
        } else if (seat && Math.random() < 0.3) {
          w.path = routeToLounge(seat, w.spot).reverse().slice(1).concat([[seat.x, seat.y]]);
          w.spot = null;
          w.state = "toDesk";
        } else {
          w.spot = freeSpot(w.spot);
          w.path = [loungeSpots[w.spot]];
          w.state = "wander";
        }
        place(w);
      }
    }
    if (walkLayer && now - lastSort > 400) {   // yang lebih depan digambar terakhir
      lastSort = now;
      [...walkers.values()].filter((w) => w.el && w.el.isConnected)
        .sort((a, b) => (a.x + a.y) - (b.x + b.y)).forEach((w) => walkLayer.appendChild(w.el));
    }
    requestAnimationFrame(tick);
  }

  // Gelembung obrolan ikut bergerak bersama agen yang sedang di Lounge.
  let walkChatTimer = null;
  function startWalkChatter() {
    clearInterval(walkChatTimer);
    const say = () => {
      walkers.forEach((w) => { if (w.bubble) { w.bubble.remove(); w.bubble = null; } });
      const here = [...walkers.values()].filter((w) => w.el && w.el.isConnected && (w.state === "lounge"));
      here.sort(() => Math.random() - 0.5).slice(0, Math.min(3, here.length)).forEach((w) => {
        const text = CHATTER[Math.floor(Math.random() * CHATTER.length)];
        const bw = text.length * 6.4 + 18;
        const b = el("g", { class: "bubble", "aria-hidden": "true" }, w.el);
        el("rect", { x: -bw / 2, y: -72, width: bw, height: 21, rx: 10, fill: "#ffffff", stroke: "#d9dfeb" }, b);
        el("path", { d: "M-4 -51.5 l4 6 l4 -6z", fill: "#ffffff", stroke: "#d9dfeb" }, b);
        el("text", { x: 0, y: -57.5, "text-anchor": "middle" }, b).textContent = text;
        w.bubble = b;
      });
    };
    say();
    walkChatTimer = setInterval(say, 3400);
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
      const picks = Math.min(people.length, people.length > 6 ? 3 : 2);
      const shuffled = people.slice().sort(() => Math.random() - 0.5).slice(0, picks);
      shuffled.forEach((p) => {
        const text = CHATTER[Math.floor(Math.random() * CHATTER.length)];
        const w = text.length * 6.4 + 18;
        const b = el("g", { class: "bubble" }, layer);
        el("rect", { x: p.x - w / 2, y: p.y - 22, width: w, height: 21, rx: 10, fill: "#ffffff", stroke: "#d9dfeb" }, b);
        el("path", { d: `M${p.x - 4} ${p.y - 1.5} l4 6 l4 -6z`, fill: "#ffffff", stroke: "#d9dfeb" }, b);
        el("text", { x: p.x, y: p.y - 7.5, "text-anchor": "middle" }, b).textContent = text;
      });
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

  // Meja agen; agen yang sedang bekerja duduk di mejanya.
  function desk(g, x, y, agent, accent, rect) {
    const off = agent && !agent.is_active;
    if (agent) seats[agent.id] = { x: x + 1.45, y: y + 2.6, rect };
    box(g, x + 0.9, y + 1.9, 0, 1.1, 1.1, 0.8, off ? "#9aa3b5" : "#5b6478");   // kursi
    box(g, x, y, 0, 2.9, 1.5, 1.2, "#f7f8fb");                                 // meja
    box(g, x + 0.8, y + 0.15, 1.2, 1.4, 0.25, 1.15, "#2b3448");                // monitor
    if (agent && marks[agent.id]) inboxMark(g, x, y, marks[agent.id]);
    if (agent && (agent.status === "working" || agent.status === "waiting")) {   // tugas belum selesai: tetap di meja
      el("polygon", { points: pts([[x + 0.9, y + 0.4, 1.35], [x + 2.1, y + 0.4, 1.35], [x + 2.1, y + 0.4, 2.2], [x + 0.9, y + 0.4, 2.2]]), fill: "#7fb2ff", class: "screen-glow" }, g);
      figure(g, x + 1.45, y + 2.5, 0.6, accent, agent);
      const [bx, by] = P(x + 1.45, y + 2.5, 0.6);
      workBubble(g, bx, by - 51, agent.status === "waiting" ? "⏳ Menunggu Owner" : "💻 Proses…");
    }
  }

  function drawLounge(inner, room, x0, y0, W, D) {
    // furnitur di sepanjang dinding belakang + meja ping-pong & meja kopi
    box(inner, x0 + 0.6, y0 + 0.6, 0, 5.5, 1.5, 1.0, "#c9b79c");                 // sofa
    box(inner, x0 + 0.6, y0 + 0.6, 1.0, 5.5, 0.45, 0.9, "#b9a586");
    const pingpong = [x0 + W - 9.5, y0 + 4.0, 3.4, 2.0];
    box(inner, pingpong[0], pingpong[1], 0, pingpong[2], pingpong[3], 1.0, "#2f8f5b");
    el("polygon", { points: pts([[pingpong[0] + 1.7, pingpong[1], 1.0], [pingpong[0] + 1.7, pingpong[1] + 2, 1.0], [pingpong[0] + 1.7, pingpong[1] + 2, 1.4], [pingpong[0] + 1.7, pingpong[1], 1.4]]), fill: "#ffffff", opacity: 0.85 }, inner);
    const coffee = [x0 + 9.5, y0 + 4.2, 3.0, 2.2];
    box(inner, coffee[0], coffee[1], 0, coffee[2], coffee[3], 0.8, "#f2ede6");
    box(inner, coffee[0] + 0.8, coffee[1] + 0.4, 0.8, 1.4, 1.4, 0.15, "#3a2b26");
    box(inner, x0 + W - 2.2, y0 + 0.6, 0, 1.5, 0.9, 2.2, "#4b5568");              // arcade
    el("polygon", { points: pts([[x0 + W - 2.0, y0 + 1.5, 1.2], [x0 + W - 1.0, y0 + 1.5, 1.2], [x0 + W - 1.0, y0 + 1.5, 1.9], [x0 + W - 2.0, y0 + 1.5, 1.9]]), fill: "#8fd3ff", class: "screen-glow" }, inner);
    plant(inner, x0 + 0.2, y0 + D - 1.2, 0);
    plant(inner, x0 + 8.2, y0 + 0.4, 0);

    // titik berdiri: dua baris, melewati furnitur
    const blocked = [pingpong, coffee].map(([bx, by, bw, bd]) => [bx - 1, by - 1, bw + 2, bd + 2]);
    const spots = [];
    for (const [row, dy] of [3.0, 5.4, 7.8].entries()) {
      for (let dx = 1.4 + (row % 2) * 1.15; dx < W - 0.8; dx += 2.3) {
        const px = x0 + dx, py = y0 + dy;
        if (!blocked.some(([bx, by, bw, bd]) => px > bx && px < bx + bw && py > by && py < by + bd)) spots.push([px, py]);
      }
    }
    loungeSpots = spots;
    if (!reduceMotion) return;  // agen siaga digambar sebagai pejalan (lihat syncWalkers)
    // gerak dikurangi: agen diam tersebar di Lounge
    const n = Math.min(room.agents.length, spots.length);
    const picked = room.agents.slice(0, n).map((a, i) => [a, i, spots[Math.floor(i * spots.length / n)]]);
    picked.sort((p, q) => (p[2][0] + p[2][1]) - (q[2][0] + q[2][1]));
    picked.forEach(([a, i, [px, py]]) => {
      lounge.push(figure(inner, px, py, 0, PALETTE_SHIRT[i % PALETTE_SHIRT.length], a));
    });
  }

  function drawRoom(svg, room, rect, onOpen) {
    const [cx0, cy0, cw, ch] = rect;
    const x0 = cx0 * CELL + GAP, y0 = cy0 * CELL + GAP;
    const W = cw * CELL - 2 * GAP, D = ch * CELL - 2 * GAP;
    const [accent, floor, wall] = PALETTE[room.color] || PALETTE.blue;

    const g = el("g", { class: "room", tabindex: "0", role: "button", "data-slug": room.slug }, svg);
    g.setAttribute("aria-label", `${room.name}: ${room.agents.length} agen, ${room.task_count} tugas aktif. Tekan Enter untuk detail.`);
    el("polygon", { points: pts([[x0, y0, 0], [x0, y0 + D, 0], [x0, y0 + D, WALL], [x0, y0, WALL]]), fill: wall, opacity: 0.85 }, g);
    el("polygon", { points: pts([[x0, y0, 0], [x0 + W, y0, 0], [x0 + W, y0, WALL], [x0, y0, WALL]]), fill: shade(wall, 10), opacity: 0.9 }, g);
    el("polygon", { class: "floor", points: pts([[x0, y0, 0], [x0 + W, y0, 0], [x0 + W, y0 + D, 0], [x0, y0 + D, 0]]), fill: floor }, g);
    el("polygon", { points: pts([[x0, y0 + D, 0], [x0 + W, y0 + D, 0], [x0 + W, y0 + D, 0.7], [x0, y0 + D, 0.7]]), fill: "#ffffff", opacity: 0.55 }, g);
    el("polygon", { points: pts([[x0 + W, y0, 0], [x0 + W, y0 + D, 0], [x0 + W, y0 + D, 0.7], [x0 + W, y0, 0.7]]), fill: "#ffffff", opacity: 0.45 }, g);

    const inner = el("g", {}, g);
    if (room.slug === "meeting") {
      box(inner, x0 + 3, y0 + 3.2, 0, W - 6, 2.6, 1.0, "#fbfbfd");
      // titik berdiri briefing: baris depan meja, lalu sisi kiri & kanan
      meetSpots = [];
      for (let dx = 2.2; dx < W - 1.2; dx += 2.2) meetSpots.push([x0 + dx, y0 + 7.5]);
      for (const dy of [3.4, 5.4]) meetSpots.push([x0 + 1.4, y0 + dy], [x0 + W - 1.4, y0 + dy]);
      plant(inner, x0 + 0.6, y0 + 0.6, 0);
    } else if (room.slug === "lounge") {
      loungeRect = rect;
      drawLounge(inner, room, x0, y0, W, D);
    } else {
      // satu meja per agen departemen, sebanyak yang muat di ruangan
      const cols = Math.max(1, Math.floor(W / 4.5));   // ruang 1 sel: 2 kolom meja
      const rows = Math.max(1, Math.floor((D - 0.4) / 2.85));
      const n = Math.max(1, Math.min(cols * rows, room.agents.length));
      for (let i = 0; i < n; i++) {
        const dx = x0 + 0.9 + (i % cols) * (W / cols);
        const dy = y0 + 0.4 + Math.floor(i / cols) * 2.85;
        desk(inner, dx, dy, room.agents[i], accent, rect);
      }
      plant(inner, x0 + 0.15, y0 + D - 1.1, 0);
    }

    const open = () => onOpen(room, g);
    g.addEventListener("click", open);
    g.addEventListener("keydown", (e) => {
      if (e.target === g && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); open(); }
    });
  }

  function render(host, data, onOpen) {
    const svg = el("svg", { role: "group", "aria-label": "Peta kantor virtual" });
    lounge = [];
    seats = {};
    loungeSpots = [];
    loungeRect = null;
    meetSpots = [];
    marks = {};
    missions = {};
    roleText = {};
    let seq = 0;
    (data.dispatch || []).forEach((d) => {
      if (marks[d.manager_id] !== "new") marks[d.manager_id] = d.state;
      const crew = [d.manager_id, d.delegate_id, ...(d.team_ids || [])].filter((id, i, a) => id && a.indexOf(id) === i);
      if (d.phase === "new") missions[d.manager_id] = "desk";
      else if (d.phase === "briefing") crew.forEach((id) => { if (!missions[id]) missions[id] = "meet:" + seq++; });
      else if (d.phase === "working") crew.forEach((id) => { if (!missions[id]) missions[id] = "work"; });
      if (d.phase === "working") roleText[d.manager_id] = "📋 Koordinasi";
      if (d.lead_id && (d.phase === "working" || d.phase === "waiting")) {
        missions[d.lead_id] = missions[d.lead_id] || "work";
        roleText[d.lead_id] = "👀 Mengawasi";
      }
    });
    const rects = [];
    let extra = 0;
    data.rooms.forEach((room) => {
      const r = LAYOUT[room.slug] || [extra % 4, 4 + Math.floor(extra++ / 4), 1, 1];
      rects.push([room, r]);
    });
    const maxX = Math.max(...rects.map(([, r]) => r[0] + r[2])) * CELL;
    const maxY = Math.max(...rects.map(([, r]) => r[1] + r[3])) * CELL;
    const base = el("g", {}, svg);
    el("polygon", { points: pts([[-0.6, -0.6, 0], [maxX + 0.6, -0.6, 0], [maxX + 0.6, maxY + 0.6, 0], [-0.6, maxY + 0.6, 0]]), fill: "#f4f6fa" }, base);
    el("polygon", { points: pts([[-0.6, maxY + 0.6, 0], [maxX + 0.6, maxY + 0.6, 0], [maxX + 0.6, maxY + 0.6, -1.4], [-0.6, maxY + 0.6, -1.4]]), fill: "#cfd6e4" }, base);
    el("polygon", { points: pts([[maxX + 0.6, -0.6, 0], [maxX + 0.6, maxY + 0.6, 0], [maxX + 0.6, maxY + 0.6, -1.4], [maxX + 0.6, -0.6, -1.4]]), fill: "#dde3ee" }, base);

    // urutan gambar: dari belakang ke depan menurut sudut terjauh ruangan
    rects.sort((a, b) => (a[1][0] + a[1][2] + a[1][1] + a[1][3]) - (b[1][0] + b[1][2] + b[1][1] + b[1][3]));
    rects.forEach(([room, r]) => drawRoom(svg, room, r, onOpen));

    const [minx] = P(0, maxY, 0), [maxx] = P(maxX, 0, 0);
    const top = P(0, 0, WALL)[1], bottom = P(maxX, maxY, -1.6)[1];
    svg.setAttribute("viewBox", `${(minx - 14).toFixed(0)} ${(top - 10).toFixed(0)} ${(maxx - minx + 28).toFixed(0)} ${(bottom - top + 20).toFixed(0)}`);
    host.replaceChildren(svg);
    const loungeRoom = data.rooms.find((r) => r.slug === "lounge");
    if (!reduceMotion && loungeRoom && loungeSpots.length) {
      walkLayer = el("g", { class: "walkers" }, svg);   // di atas ruangan agar terlihat saat lewat lorong
      syncWalkers(loungeRoom.agents);
      startWalkChatter();
    } else {
      startChatter(svg, lounge);
    }
    roomLegend(host, svg, data.rooms, onOpen);
    applyFilter();
  }

  function roomCount(room) {
    if (room.kind === "facility" && room.agents.length === 0) return "";
    return room.active_count + (room.slug === "lounge" ? " Santai" : room.slug === "meeting" ? " Rapat" : " Aktif");
  }

  // Nama divisi + jumlah aktif di luar peta; klik membuka detail ruangan seperti klik di peta.
  function roomLegend(host, svg, rooms, onOpen) {
    let box = host.nextElementSibling;
    if (!box || !box.classList.contains("room-legend")) {
      box = document.createElement("div");
      box.className = "room-legend";
      host.after(box);
    }
    box.replaceChildren(...rooms.map((room) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "room-tag";
      b.style.setProperty("--accent", (PALETTE[room.color] || PALETTE.blue)[0]);
      const name = document.createElement("strong");
      name.textContent = room.name;
      const count = document.createElement("span");
      count.textContent = roomCount(room);
      count.classList.toggle("on", room.active_count > 0);
      b.append(name, count);
      b.addEventListener("click", () => onOpen(room, svg.querySelector(`.room[data-slug="${room.slug}"]`)));
      return b;
    }));
  }

  // ---------- cari agen: filter divisi & nama, sorot di peta ----------
  const filter = { dept: "", agent: null, text: "" };
  let filterAgents = [];

  function applyFilter() {
    const svg = document.querySelector("[data-office-map] svg");
    if (!svg) return;
    const active = !!(filter.dept || filter.agent);
    svg.classList.toggle("filtering", active);
    const focusAgent = filter.agent && filterAgents.find((a) => a.id === filter.agent);
    svg.querySelectorAll(".agent-fig").forEach((f) => {
      const id = Number(f.dataset.agentId);
      const match = filter.agent ? id === filter.agent : f.dataset.home === filter.dept;
      f.classList.toggle("match", active && match);
      f.classList.toggle("focus", !!filter.agent && match);
      const walker = f.closest(".walker");
      if (walker) walker.classList.toggle("match", active && match);
    });
    const roomSlug = focusAgent ? focusAgent.home : filter.dept;
    svg.querySelectorAll(".room").forEach((r) => r.classList.toggle("match", active && r.dataset.slug === roomSlug));
  }

  function setupFilter(panel) {
    const dept = panel.querySelector("[data-f-dept]");
    const name = panel.querySelector("[data-f-name]");
    const list = panel.querySelector("[data-f-list]");
    const count = panel.querySelector("[data-f-count]");
    const reset = panel.querySelector("[data-f-reset]");
    const focus = panel.querySelector("[data-f-focus]");

    function renderList() {
      const q = filter.text.toLowerCase();
      const shown = filterAgents.filter((a) => (!filter.dept || a.home === filter.dept) &&
        (!q || a.name.toLowerCase().includes(q) || (a.title || "").toLowerCase().includes(q)));
      list.replaceChildren();
      shown.forEach((a) => {
        const li = document.createElement("li");
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "pick" + (a.id === filter.agent ? " on" : "") + (a.is_active ? "" : " off");
        btn.setAttribute("role", "option");
        btn.setAttribute("aria-selected", String(a.id === filter.agent));
        const dot = document.createElement("i");
        dot.className = "dot ag-" + a.status;
        const txt = document.createElement("span");
        const strong = document.createElement("strong");
        strong.textContent = a.name;
        const small = document.createElement("small");
        small.textContent = `${a.title || "Agen"} · ${a.deptName} · ${a.status_label}`;
        txt.append(strong, small);
        btn.append(dot, txt);
        btn.addEventListener("click", () => {
          filter.agent = filter.agent === a.id ? null : a.id;
          update();
        });
        li.append(btn);
        list.append(li);
      });
      if (!shown.length) {
        const li = document.createElement("li");
        li.className = "empty";
        li.textContent = "Tidak ada agen yang cocok.";
        list.append(li);
      }
      count.textContent = `${shown.length} agen`;
    }

    function update() {
      // agen terpilih yang tidak lagi masuk filter divisi dilepas
      const sel = filterAgents.find((a) => a.id === filter.agent);
      if (sel && filter.dept && sel.home !== filter.dept) filter.agent = null;
      reset.hidden = !(filter.dept || filter.agent || filter.text);
      const chosen = filterAgents.find((a) => a.id === filter.agent);
      focus.hidden = !chosen;
      if (chosen) panel.querySelector("[data-f-focus-name]").textContent = `${chosen.name} — ${chosen.deptName}`;
      renderList();
      applyFilter();
    }

    dept.addEventListener("change", () => { filter.dept = dept.value; update(); });
    name.addEventListener("input", () => { filter.text = name.value.trim(); update(); });
    reset.addEventListener("click", () => {
      Object.assign(filter, { dept: "", agent: null, text: "" });
      dept.value = "";
      name.value = "";
      update();
    });
    panel.querySelector("[data-f-profile]").addEventListener("click", (e) => {
      if (filter.agent && window.openAgentProfile) window.openAgentProfile(filter.agent, e.currentTarget);
    });
    return function setData(data) {
      const seen = new Set();
      filterAgents = [];
      data.rooms.filter((r) => r.kind === "department").forEach((r) => r.agents.forEach((a) => {
        if (seen.has(a.id)) return;
        seen.add(a.id);
        filterAgents.push(Object.assign({}, a, { deptName: r.name }));
      }));
      filterAgents.sort((a, b) => a.name.localeCompare(b.name));
      update();
    };
  }

  // ---------- drawer detail ruangan ----------
  function li(list, text, sub, href, badgeCls, badgeText, onClick) {
    const item = document.createElement("li");
    const a = document.createElement(href ? "a" : "span");
    if (href) a.href = href;
    if (onClick) a.addEventListener("click", (e) => { e.preventDefault(); onClick(a); });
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
    document.addEventListener("keydown", (e) => {
      const modal = document.getElementById("agent-modal");
      if (e.key === "Escape" && !drawer.hidden && (!modal || modal.hidden)) close();
    });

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
      room.agents.forEach((a) => li(agents, a.name, a.title + (a.model ? " · " + a.model : ""), a.url,
        "ag-" + a.status, a.status_label,
        window.openAgentProfile ? (anchor) => window.openAgentProfile(a.id, anchor) : null));
      if (!room.agents.length) li(agents, room.slug === "lounge" ? "Tidak ada agen yang santai" : "Belum ada agen", "", null);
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
    const panel = document.getElementById("office-filter");
    const setFilterData = panel ? setupFilter(panel) : null;
    host.innerHTML = '<div class="loading">Memuat peta kantor…</div>';
    let fastTimer = null;
    async function load() {
      try {
        const res = await fetch("/api/office", { cache: "no-store", credentials: "same-origin" });
        if (res.status === 401) { window.location.href = "/login"; return; }
        if (!res.ok) throw new Error(res.status);
        const data = await res.json();
        if (setFilterData) setFilterData(data);
        render(host, data, (room, node) => open && open(room, node, data.pending_approvals));
        if (stamp) stamp.textContent = data.generated_at;
        clearTimeout(fastTimer);   // ada tugas masuk/briefing: segarkan lebih sering agar animasi mengikuti
        if ((data.dispatch || []).some((d) => d.phase === "new" || d.phase === "briefing")) fastTimer = setTimeout(load, 8000);
      } catch (err) {
        host.innerHTML = '<div class="loading">Peta kantor gagal dimuat. Muat ulang halaman.</div>';
      }
    }
    await load();
    window.reloadOfficeMap = load;
    const every = parseInt(document.body.dataset.refresh || "0", 10);
    if (every > 0) {
      setInterval(() => {
        const modal = document.getElementById("agent-modal");
        if ((drawer && !drawer.hidden) || (modal && !modal.hidden)) return;
        load();
      }, every * 1000);
    }
  }

  document.querySelectorAll("[data-office-map]").forEach(init);
})();
