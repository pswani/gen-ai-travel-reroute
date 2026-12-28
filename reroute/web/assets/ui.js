const $ = (id) => document.getElementById(id),
  main = $("main"),
  modal = $("modal");
let trip = null,
  data = null,
  active = "home",
  working = false;
const scenarios = [
  "Last seat disappears",
  "Clean recovery",
  "Flight search times out",
  "Price rises by $30",
  "Quote expires",
  "Seat lost during checkout",
  "Confirmation lost",
  "Resume after restart",
  "Minimum connection",
  "Exact deadline & cap",
  "Budget too low",
  "Short connection",
  "All sources offline",
  "Decline exercise",
  "Confirmation & lookup lost",
  "Duplicate approval exercise",
  "Price falls by $10",
  "Edit budget exercise",
  "Missing deadline",
  "Rail only",
  "Last seat + lost confirmation",
];
const money = (c) =>
  (c / 100).toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: c % 100 ? 2 : 0,
  });
let demoDay;
const addDays = (day, count) => {
  const value = new Date(day + "T12:00Z");
  value.setUTCDate(value.getUTCDate() + count);
  return value.toISOString().slice(0, 10);
};
const time = (x, eastern = false) =>
  new Date(x).toLocaleTimeString("en-US", {
    timeZone: eastern ? "America/New_York" : "America/Chicago",
    hour: "numeric",
    minute: "2-digit",
  }) + (eastern ? " ET" : " CT");
const date = (x) =>
  new Date(x.slice(0, 10) + "T12:00Z").toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
const dur = (m) =>
  (Math.floor(m / 60) ? Math.floor(m / 60) + "h " : "") +
    (m % 60 ? (m % 60) + "m" : "") || "0m";
const key = (a, b) =>
  '<div class="row item"><span class="muted">' +
  a +
  "</span><b>" +
  b +
  "</b></div>";
const btn = (label, action, cls = "btn", v = "") =>
  '<button class="' +
  cls +
  '" data-a="' +
  action +
  '" data-v="' +
  v +
  '">' +
  label +
  "</button>";
const names = {
  air: "Flight",
  rail: "Rail",
  mixed: "Rail + flight",
  model: "LangChain model",
  adaptive: "Adaptive policy",
  direct: "Direct only",
  exhaustive: "Exhaustive",
};
const hero = (day = demoDay, tag = "Flight X0 cancelled") =>
  `<section class="hero"><span class="tag amber">× &nbsp; ${tag}</span><div class="track"><div><b>BOS</b><p>Boston</p></div><div class="dash">✈</div><div><b>CHI</b><p>Chicago</p></div></div><small>${new Date(day + "T12:00Z").toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric", year: "numeric", timeZone: "UTC" })} &nbsp; / &nbsp; 1 traveler &nbsp; / &nbsp; Conference Hall</small></section>`;
const head = (title, desc, actions = "") =>
  `<div class="row head"><div><h1>${title}</h1><p>${desc}</p></div>${actions}</div>`;
function show(html, tab = "home") {
  active = tab;
  main.innerHTML = html;
  document
    .querySelectorAll("nav button")
    .forEach((b) => b.classList.toggle("on", b.dataset.a === tab));
  window.scrollTo(0, 0);
  main.focus({ preventScroll: true });
}
async function api(path, payload) {
  const r = await fetch(
    path,
    payload
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        }
      : {},
  );
  const x = await r.json().catch(() => ({}));
  if (!r.ok)
    throw Error(
      typeof x.detail === "string"
        ? x.detail
        : "Could not finish. Open My trips to recover before restarting.",
    );
  return x;
}
function fields(l = {}) {
  const day = l.now?.slice(0, 10) || demoDay;
  return `<div class="two"><label>Extra budget · USD<input id="cap" type="number" min="0" max="100000" step=".01" value="${(l.cap_cents ?? 60000) / 100}"></label>
 <label>Arrive by · Chicago time<input id="due" type="datetime-local" min="${day}T15:00" max="${addDays(day, 4)}T23:59" value="${(l.deadline || addDays(day, 1) + "T09:00").slice(0, 16)}"></label>
 <label>Allowed travel<select id="modes"><option value="air,rail">Flight &amp; rail</option><option value="air" ${l.modes + "" === "air" ? "selected" : ""}>Flight only</option><option value="rail" ${l.modes + "" === "rail" ? "selected" : ""}>Rail only</option></select></label>
 <label>Prioritize<select id="pref">${Object.entries({
   fewest_changes: "Fewer changes",
   cheapest: "Lowest cost",
   earliest: "Earliest arrival",
 })
   .map(
     ([k, v]) =>
       `<option value="${k}" ${k === l.preference ? "selected" : ""}>${v}</option>`,
   )
   .join("")}</select></label></div>`;
}
function changes() {
  if (
    !$("cap").value ||
    !$("due").value ||
    !$("cap").checkValidity() ||
    !$("due").checkValidity()
  )
    throw Error(
      "Check the budget and choose an arrival within the four-day demo window.",
    );
  return {
    cap_cents: Math.round(Number($("cap").value) * 100),
    local_deadline: $("due").value,
    modes: $("modes").value.split(","),
    preference: $("pref").value,
  };
}
async function home() {
  demoDay = (await api("/demo")).day;
  trip = null;
  show(
    head(
      "Recover your trip",
      "Find a replacement that gets you to the venue on time.",
      btn("Reset demo", "home"),
    ) +
      hero() +
      `
 <div class="grid"><section class="panel stack"><div class="row"><h2>Trip requirements</h2><span class="pill">Ready at 4:30 PM ET</span></div>
 <div id="fields">${fields()}</div>
 <details><summary class="link">Describe your trip instead</summary><p>Tomorrow means the day after the simulated cancellation. Review the fields before searching.</p><label class="spacer">Travel request<textarea id="request">Get me to Chicago tomorrow by 9 AM for up to $600.</textarea></label>${btn("Fill in requirements", "parse", "ghost")}</details>
 <div class="row"><small>You'll approve any reservation.</small>${btn("Find alternatives &nbsp; →", "start", "primary")}</div></section>
 <aside class="panel stack"><div class="row"><h2>Simulation</h2><span class="tag">4:00 PM ET start</span></div>
 <label>Scenario<select id="scenario">${scenarios.map((x, i) => `<option value="${i + 1}" ${i === 20 ? "selected" : ""}>C${String(i + 1).padStart(2, "0")} · ${x}</option>`).join("")}</select></label>
 <label>Search planner<select id="method"><option value="adaptive">Adaptive policy · offline</option><option value="model" selected>LangChain · model + fallback</option></select></label><small id="hint">Watch how ReRoute handles a sold-out seat and a missing confirmation.</small></aside></div>`,
  );
  $("scenario").onchange = () => {
    const n = +$("scenario").value;
    $("fields").innerHTML = fields({
      modes: n === 20 ? ["rail"] : undefined,
      cap_cents: n === 10 ? 26000 : n === 11 ? 25999 : 60000,
    });
    $("hint").textContent =
      {
        19: "The deadline will be withheld for clarification.",
        14: "Choose Decline on the review screen.",
        18: "Change your budget to $400 during review.",
        8: "Reopen the case from My trips.",
        16: "The test runner exercises duplicate requests.",
      }[n] || "Scripted inventory changes apply only to this simulation.";
  };
}
function legs(q) {
  return (
    q.legs
      .map(
        (l, i) =>
          `${i ? '<div class="sub">Connection at HUB · ' + dur((Date.parse(l.depart) - Date.parse(q.legs[i - 1].arrive)) / 60000) + "</div>" : ""}<div class="segment"><span class="icon">${l.mode === "air" ? "✈" : "⇆"}</span><div><b>${l.origin} → ${l.destination}</b><div class="sub">${names[l.mode]} · ${date(l.depart)}</div></div><div class="right"><strong>${time(l.depart, true)} → ${time(l.arrive, l.destination !== "CHI")}</strong><div class="sub">Arrives ${date(l.arrive)}</div></div></div>`,
      )
      .join("") +
    `<div class="segment"><span class="icon">↳</span><div><b>Conference Hall</b><div class="sub">${q.transfer_minutes} min ground transfer</div></div><div class="right"><strong>${time(q.venue)}</strong><div class="sub">${date(q.venue)} · ${dur(q.slack)} early</div></div></div>`
  );
}
function card(q, i, review = true) {
  return `<article class="panel route"><div class="row"><div><span class="eyebrow">Bundle ${q.id} · v${q.version}</span><h2>${q.legs.length === 2 ? "Rail + connecting flight" : q.legs[0].mode === "air" ? "Nonstop flight" : "Direct train"}</h2></div><div class="right"><div class="price"><strong>${money(q.total)}</strong></div><small>All in · USD</small></div></div>
 ${legs(q)}<div class="line"></div><div class="row"><div><b>${money(trip.limits.cap_cents - q.total)} under budget</b><div class="sub">Fare ${money(q.fare_cents)} · Fees ${money(q.fees_cents)} · Transfer ${money(q.transfer_cents)}</div></div>
 ${review ? btn("Review & approve →", "review", "primary", i) : ""}</div>${review ? '<p class="tiny">Quote valid until ' + time(q.expires, true) + " · Simulated clock</p>" : ""}</article>`;
}
// Display the server's decision and its inputs. Eligibility stays in Journey.
function exclusion(q, limits) {
  const last = q.legs.at(-1);
  const rail = last.mode === "rail";
  const mode = q.legs.length > 1 ? "Connection" : rail ? "Train" : "Flight";
  let evidence = "";
  if (q.slack !== null && q.slack < 0 && q.reason.endsWith(" late")) {
    evidence = `
      <div class="calculation">
        <div><small>${rail ? "Station" : "Airport"} arrival</small><b>${time(last.arrive)}</b><small>${date(last.arrive)}</small></div>
        <span>+</span><div><small>Ground transfer</small><b>${q.transfer_minutes} min</b></div>
        <span>=</span><div><small>Conference Hall</small><b>${time(q.venue)}</b><small>${date(q.venue)}</small></div>
      </div>
      <div class="sub">Venue deadline · ${date(limits.deadline)} at ${time(limits.deadline)}</div>`;
  } else if (q.reason.endsWith("over budget")) {
    evidence = `<div class="sub">Total ${money(q.total)} · Budget ${money(limits.cap_cents)}</div>`;
  }
  return `<div class="exclusion"><div class="row"><b>Bundle ${q.id} · ${mode} · ${money(q.total)}</b><span class="tag amber">${q.reason}</span></div>${evidence}</div>`;
}

function render(s) {
  trip = s;
  const l = s.limits,
    old = s.approvals.at(-1)?.quote,
    q = s.choices[0],
    stage = s.status;
  const review = stage === "review",
    done = stage === "confirmed",
    editable = ["review", "clarify", "incomplete", "infeasible"].includes(
      stage,
    );
  let body = "";
  if (review && old && q) {
    const delta = q.total - old.total,
      mins = (Date.parse(q.venue) - Date.parse(old.venue)) / 60000;
    body = `<div class="note warn"><h3>${q.id !== old.id ? "Seat unavailable" : "Quote changed"} · Approval required again</h3><p>${old.id} v${old.version} (${money(old.total)}) → ${q.id} v${q.version} (${money(q.total)})</p><p>${delta >= 0 ? "+" : "−"}${money(Math.abs(delta))} · ${mins ? dur(Math.abs(mins)) + (mins > 0 ? " later" : " earlier") : "Same arrival"} · ${q.legs.length - old.legs.length >= 0 ? "+" : ""}${q.legs.length - old.legs.length} connection${Math.abs(q.legs.length - old.legs.length) === 1 ? "" : "s"}</p></div>`;
  }
  if (review)
    body +=
      s.choices.map((x, i) => card(x, i)).join("") +
      (l.modes.length === 2 && ![...s.covered, ...s.missed].includes("mixed")
        ? btn("Compare connecting routes", "expand")
        : "") +
      btn("Decline and close trip", "decline", "ghost");
  else if (done)
    body +=
      `<div class="note"><h2>✓ &nbsp; Simulated reservation confirmed</h2><p>${s.receipt.confirmation} · 1 reservation · ${s.approvals.length} approval(s)</p><p>Decision ${s.receipt.key.slice(0, 8)} · ${s.stats.lookups ? "Verified by ledger lookup" : "Supplier confirmed"}</p></div>` +
      card(old, 0, false) +
      btn("Download case summary", "export");
  else {
    const msg =
      {
        clarify: "What time do you need to arrive?",
        incomplete: "Search incomplete. Inventory could not be fully verified.",
        infeasible: "No eligible journey in this timetable.",
        pending:
          "Outcome unknown. Do not reserve again. Check the ledger or hand off to a human.",
        declined: "Trip closed without a reservation.",
      }[stage] || "Recovery paused. Resume this case before starting another.";
    body = `<div class="panel stack"><h2>${msg}</h2>${editable ? btn("Edit requirements", "edit", "primary") : stage === "pending" ? btn("Check reservation status", "refresh") : stage === "declined" ? btn("New search", "home") : btn("Recover trip", "recover")}</div>`;
  }
  if (s.excluded.length)
    body += `<details class="panel checks" ${review ? "open" : ""}><summary>Why excluded? · ${s.excluded.length}</summary>
    <p class="sub">Fixed rules check the full journey against your arrival deadline and budget.</p>
    ${[...s.excluded]
      .sort((a, b) => a.total - b.total)
      .map((x) => exclusion(x, l))
      .join("")}</details>`;
  const aside = `<aside class="stack"><section class="panel"><div class="row"><h2>Trip limits</h2>${editable ? btn("Edit", "edit", "link") : ""}</div>${key("Budget", money(l.cap_cents))}${key("Arrive by", l.deadline ? date(l.deadline) + " · " + time(l.deadline) : "Missing")}${key("Travel", l.modes.map((x) => names[x]).join(" + "))}${key("Rank by", l.preference.replace("_", " "))}${key("Demo clock", time(l.now, true))}</section>
 <section class="panel"><h2>Recovery log</h2><p class="sub">${s.method === "model" ? "LangChain offers search tools to the model. LangGraph routes each step." : "The offline policy selects searches. LangGraph routes each step."}</p><p class="tiny">${names[s.method]} · ${s.stats.reads} reads · ${s.stats.valid}/${s.stats.calls} model calls valid · ${s.stats.fallbacks} fallbacks</p><ol class="timeline">${s.timeline.map((t) => "<li>" + t + "</li>").join("")}</ol></section></aside>`;
  show(
    head(
      done
        ? "Recovered journey"
        : review
          ? "Compare alternatives"
          : "Trip status",
      s.scenario +
        " · " +
        scenarios[+s.scenario.slice(1) - 1] +
        " · Case " +
        s.id.slice(0, 8),
      btn("New trip", "home"),
    ) +
      hero(l.now.slice(0, 10)) +
      `<div class="grid"><div class="stack">${body}<small>Checked: ${s.covered.join(", ") || "none"} · ${s.missed.length ? "Unavailable: " + s.missed.join(", ") : s.covered.length < (l.modes.length === 2 ? 3 : 1) ? "Limited search scope" : "All scopes checked"}</small></div>${aside}</div>`,
  );
}
function dialog(content) {
  modal.innerHTML = '<div class="stack">' + content + "</div>";
  modal.showModal();
}
async function historyPage() {
  const rows = await api("/cases");
  show(
    head(
      "My trips",
      "Reopen a saved trip or resume a pending decision.",
      btn("New trip", "home", "primary"),
    ) +
      '<div class="stack">' +
      (rows
        .map(
          (s) =>
            `<div class="panel row"><div><h3>${s.scenario} · ${scenarios[+s.scenario.slice(1) - 1]}</h3><small>${s.id.slice(0, 8)} · ${new Date(s.updated * 1000).toLocaleString()}</small></div><div class="actions"><span class="tag">${s.status}</span>${btn("Open", "open", "btn", s.id)}${btn("Delete", "remove", "ghost", s.id + "/" + s.version)}</div></div>`,
        )
        .join("") ||
        '<div class="panel">Your saved cases will appear here.</div>') +
      "<small>Closed trips expire after seven days. Unresolved reservations stay until reconciled.</small></div>",
    "history",
  );
}
async function lab() {
  data = await api("/results");
  show(
    head(
      "Evaluation lab",
      "Recorded runs · 20 benchmark scenarios · " +
        data.rows.length +
        " trials",
    ) +
      `<div class="stack"><section class="panel"><h2>Search strategy comparison</h2><p>Primary recovery measures C01–10 within 120 active seconds. Exact match includes outcome, offer, amount and approval count.</p>
 <div class="scroll"><table><thead><tr><th>Strategy</th><th>Primary</th><th>Exact</th><th>Violations</th><th>Reads</th><th>p95</th><th>Fallbacks</th></tr></thead><tbody>${Object.entries(
   data.summary,
 )
   .map(
     ([m, x]) =>
       `<tr><td>${names[m]}</td><td>${x.primary}/${x.primary_n}</td><td>${x.exact}/${x.n}</td><td>${x.safety}</td><td>${x.reads}</td><td>${x.p95}s</td><td>${x.fallbacks}</td></tr>`,
   )
   .join(
     "",
   )}</tbody></table></div><p class="tiny">Model: ${data.model || "No results"} · Adaptive policy uses rules only. Model results include fallback.</p></section>
 <section class="panel stack"><h2>Inspect a trial</h2><select aria-label="Trial" id="trial">${data.rows.map((r, i) => `<option value="${i}">${r.case} · ${names[r.method]} · Run ${r.rep} · ${r.exact ? "Match" : "Mismatch"}</option>`).join("")}</select><div id="trace"></div></section></div>`,
    "lab",
  );
  $("trial").onchange = () => {
    const r = data.rows[$("trial").value];
    if (r)
      $("trace").innerHTML =
        key("Outcome", r.status) +
        key("Approvals / receipts", r.approvals + " / " + r.receipts) +
        key("Model calls / tokens", r.calls + " / " + r.tokens) +
        '<ol class="timeline">' +
        r.timeline.map((x) => "<li>" + x + "</li>").join("") +
        "</ol>";
  };
  $("trial").onchange();
}
async function act(a, v) {
  if (a === "home") return home();
  if (a === "history") return historyPage();
  if (a === "lab") return lab();
  if (a === "close") return modal.close();
  if (a === "parse") {
    $("fields").innerHTML = fields(
      await api("/interpret", { demo_day: demoDay, text: $("request").value }),
    );
    return;
  }
  if (a === "start") {
    const n = +$("scenario").value,
      x = changes();
    if (n === 19) delete x.local_deadline;
    return render(
      await api("/cases", {
        scenario: n,
        demo_day: demoDay,
        changes: x,
        method: $("method").value,
      }),
    );
  }
  if (a === "open") return render(await api("/cases/" + v));
  if (a === "remove")
    return dialog(
      "<h2>Delete local trip and checkpoints?</h2>" +
        btn("Delete trip", "delete", "btn", v) +
        btn("Cancel", "close"),
    );
  if (a === "delete") {
    modal.close();
    const [id, version] = v.split("/");
    await api("/cases/" + id, { kind: a, version: +version });
    return historyPage();
  }
  if (a === "edit")
    return dialog(
      "<h2>Edit requirements</h2>" +
        fields(trip.limits) +
        btn("Search again", "save", "primary") +
        btn("Cancel", "close"),
    );
  if (a === "review") {
    const q = trip.choices[v];
    return dialog(
      `<h2>Approve bundle ${q.id} · v${q.version}?</h2><div>${legs(q)}</div><p>Approval applies only to this quote. No real tickets or payments. We'll verify availability again before reserving.</p>${btn("Approve simulated reservation for " + money(q.total), "approve", "primary", q.id)}${btn("Go back", "close")}`,
    );
  }
  if (a === "export") {
    const link = document.createElement("a");
    link.download = "ReRoute-" + trip.scenario + ".json";
    link.href = URL.createObjectURL(
      new Blob([JSON.stringify(trip, null, 2)], { type: "application/json" }),
    );
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 5000);
    return;
  }
  const x = a === "save" ? changes() : {};
  modal.close();
  render(
    await api("/cases/" + trip.id, {
      kind: a === "save" ? "edit" : a,
      version: trip.version,
      changes: x,
      offer: v || "",
    }),
  );
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-a]");
  if (!b || working) return;
  const { a, v } = b.dataset;
  working = true;
  $("error").hidden = true;
  if (
    ["start", "expand", "approve", "save", "recover", "refresh"].includes(a)
  ) {
    $("message").textContent =
      a === "approve" ? "Rechecking your quote…" : "Checking journey options…";
    $("busy").hidden = false;
  }
  try {
    await act(a, v);
  } catch (err) {
    if (modal.open) {
      const p = document.createElement("p");
      p.textContent = err.message;
      modal.append(p);
    } else {
      $("error").textContent = err.message;
      $("error").hidden = false;
      setTimeout(() => ($("error").hidden = true), 6200);
    }
  } finally {
    working = false;
    $("busy").hidden = true;
  }
});
home().catch(() => {
  $("error").textContent =
    "Could not load the timetable. Restart ReRoute and refresh this page.";
  $("error").hidden = false;
});
