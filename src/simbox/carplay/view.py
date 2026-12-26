"""Loopback browser view for the phone screen and the CarPlay display."""

from __future__ import annotations

VIEW_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Simbox CarPlay</title>
<style>
  :root {
    color-scheme: dark; --bg:#12141a; --panel:#1c2029; --text:#f4f1ea;
    --muted:#c8c2b6; --line:#3a4150; --focus:#f0c36a;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; background: var(--bg); color: var(--text);
    font: 16px/1.45 "Segoe UI", sans-serif;
  }
  main { max-width: 1120px; margin: 0 auto; padding: 28px 20px 48px; }
  h1 { margin: 0 0 8px; font-size: 1.7rem; letter-spacing: -0.02em; }
  p { margin: 0 0 18px; color: var(--muted); max-width: 68ch; }
  form { display: flex; flex-wrap: wrap; gap: 12px; margin-bottom: 22px; }
  label { display: grid; gap: 6px; color: var(--muted); font-size: 0.92rem; }
  input {
    min-width: 220px; padding: 8px 10px; border: 1px solid var(--line);
    border-radius: 8px; background: #0e1016; color: var(--text);
  }
  button {
    align-self: end; padding: 9px 14px; border: 0; border-radius: 8px;
    background: var(--focus); color: #1a1408; font-weight: 650;
  }
  button:focus-visible, input:focus-visible {
    outline: 2px solid var(--focus); outline-offset: 2px;
  }
  .panes { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }
  figure {
    margin: 0; background: var(--panel); border: 1px solid var(--line);
    border-radius: 14px; padding: 14px; min-height: 280px;
  }
  figcaption { margin-bottom: 10px; font-weight: 650; }
  img { display: block; width: 100%; height: auto; background: #0b0d12; border-radius: 8px; }
  img[hidden] { display: none; }
  .empty { color: var(--muted); padding: 36px 8px; }
  #status { min-height: 1.4em; }
  @media (max-width: 800px) { .panes { grid-template-columns: 1fr; } }
</style>
</head>
<body>
<main>
  <h1>Phone and CarPlay</h1>
  <p>This view shows frames already captured for a leased session.
  It does not invent a phone screenshot or a CarPlay frame.</p>
  <form id="load">
    <label>Session <input id="session" name="session" autocomplete="off" required></label>
    <label>Lease <input id="lease" name="lease" type="password" autocomplete="off" required></label>
    <button type="submit">Show frames</button>
  </form>
  <p id="status" role="status"></p>
  <div class="panes">
    <figure>
      <figcaption>Phone</figcaption>
      <img id="phone" alt="Phone screen" hidden>
      <div class="empty" id="phone-empty">No phone frame in this session.</div>
    </figure>
    <figure>
      <figcaption>CarPlay</figcaption>
      <img id="carplay" alt="CarPlay display" hidden>
      <div class="empty" id="carplay-empty">No accepted CarPlay frame in this session.</div>
    </figure>
  </div>
</main>
<script>
const status = document.getElementById("status");
function show(kind, blob) {
  const img = document.getElementById(kind);
  const empty = document.getElementById(kind + "-empty");
  if (!blob) { img.hidden = true; empty.hidden = false; return; }
  img.src = URL.createObjectURL(blob);
  img.hidden = false;
  empty.hidden = true;
}
document.getElementById("load").addEventListener("submit", async (event) => {
  event.preventDefault();
  const session = document.getElementById("session").value.trim();
  const lease = document.getElementById("lease").value;
  status.textContent = "Loading session frames.";
  const headers = { "X-Simbox-Lease": lease };
  try {
    const phone = await fetch("/v1/sessions/" + session + "/phone.png", { headers });
    const carplay = await fetch("/v1/sessions/" + session + "/carplay.png", { headers });
    show("phone", phone.ok ? await phone.blob() : null);
    show("carplay", carplay.ok ? await carplay.blob() : null);
    if (!phone.ok && !carplay.ok) {
      status.textContent = "No phone or CarPlay frame is available for this session and lease.";
    } else if (!carplay.ok) {
      status.textContent = "Phone frame loaded. No accepted CarPlay frame is available.";
    } else if (!phone.ok) {
      status.textContent = "CarPlay frame loaded. No phone frame is available.";
    } else {
      status.textContent = "Showing the captured frames.";
    }
  } catch (err) {
    status.textContent = "The view could not load frames.";
  }
});
</script>
</body>
</html>
"""
