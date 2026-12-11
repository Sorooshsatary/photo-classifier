const toFa = (n) => String(n).replace(/\d/g, (d) => "۰۱۲۳۴۵۶۷۸۹"[d]);
const toEn = (s) =>
  String(s || "")
    .replace(/[۰-۹]/g, (d) => "۰۱۲۳۴۵۶۷۸۹".indexOf(d))
    .replace(/[٠-٩]/g, (d) => "٠١٢٣٤٥٦٧٨٩".indexOf(d));
const $ = (sel) => document.querySelector(sel);

const state = {
  comp: null,
  compPhotos: [],
  compGroups: [],
  compHoldings: [],
  compEvents: [],
  photoSearch: "",
  leaderSearch: "",
  boughtSearch: "",
  boughtTypeFilter: "",
  boughtGroupFilter: "",
  boughtSortKey: "id",
  boughtSortDir: "desc",
  boughtLimit: 250,
  testPhotos: [],
  activeSingleRun: null,
  activeRunAllPoll: false,
  allRunRows: [],
  allRunInProgress: false,
};

// ساعت محلی مرورگر از روی زمان UTC ذخیره‌شده (2026-12-07T13:18:11+00:00)
function fmtLocal(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d)) return escapeHtml(String(iso).slice(0, 19));
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

function isImage(file) {
  const name = (file.name || "").toLowerCase();
  return /\.(jpe?g|png|webp|bmp|gif)$/.test(name) || (file.type || "").startsWith("image/");
}

async function api(url, options) {
  const res = await fetch(url, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || "خطای سرور");
  return data;
}

function activateTab(tabName) {
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("on", b.dataset.tab === tabName));
  document.querySelectorAll(".panel").forEach((panel) => {
    panel.classList.toggle("on", panel.id === `panel-${tabName}`);
  });
}

document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => activateTab(btn.dataset.tab));
});

function escapeHtml(text) {
  return String(text)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function setSelectOptions(el, html, fallback = "") {
  const prev = el.value;
  el.innerHTML = html;
  if (prev && Array.from(el.options).some((o) => o.value === prev)) {
    el.value = prev;
  } else if (fallback !== undefined && Array.from(el.options).some((o) => o.value === fallback)) {
    el.value = fallback;
  }
}

loadCompetition().catch((err) => { $("#status").textContent = err.message; });

function renderArchSelects(archs) {
  const items = archs || [];
  if (!items.length) return;
  const def = items.find((a) => a.default)?.key || items[0].key;
  const html = items
    .map((a) => `<option value="${escapeHtml(a.key)}">${escapeHtml(a.display_label || a.label)}</option>`)
    .join("");
  if ($("#run-arch")) setSelectOptions($("#run-arch"), html, def);
  if ($("#all-arch")) setSelectOptions($("#all-arch"), html, def);
}

// ---------------- مسابقه ----------------
async function loadCompetition() {
  const data = await api("/api/competition/state");
  state.comp = data;
  renderArchSelects(data.archs);
  $("#set-capital").value = data.settings.starting_capital;
  if ($("#set-pool1-price")) $("#set-pool1-price").value = data.settings.pool1_price ?? 30;
  if ($("#set-pool2-price")) $("#set-pool2-price").value = data.settings.pool2_price ?? 40;
  $("#set-price").value = data.settings.custom_photo_price ?? data.settings.default_photo_price ?? 60;
  if ($("#set-test-price")) $("#set-test-price").value = data.settings.test_photo_price ?? 100;
  $("#set-sellback").value = data.settings.sellback_rate;
  if ($("#set-question-price")) $("#set-question-price").value = data.settings.question_price ?? 10;
  if ($("#set-max-questions")) $("#set-max-questions").value = data.settings.max_active_questions ?? 3;
  if ($("#set-test-reward")) $("#set-test-reward").value = data.settings.test_reward_per_photo ?? 10;
  if ($("#set-show-per-class")) $("#set-show-per-class").checked = Boolean(data.settings.show_per_class_correct);
  if ($("#set-show-per-class-photos")) $("#set-show-per-class-photos").checked = Boolean(data.settings.show_per_class_photos);
  if ($("#all-reward-per-photo") && document.activeElement !== $("#all-reward-per-photo")) {
    $("#all-reward-per-photo").value = data.settings.test_reward_per_photo ?? 10;
  }
  if ($("#q-price-label")) {
    const qp = data.settings.question_price ?? 10;
    $("#q-price-label").firstChild.textContent = `قیمت هر سوال (خالی = ${toFa(Math.round(qp))})\n              `;
  }
  const groups = await api("/api/competition/groups");
  state.compGroups = groups.groups || [];
  // نوار ۶ آماره بالای صفحه — مثل اسپیس
  const totalWorth = state.compGroups.reduce((s, g) => s + (g.net_worth || 0), 0);
  $("#stat-teams").textContent = toFa(data.groups_count);
  $("#stat-photos").textContent = toFa(data.photos_total);
  $("#stat-bought").textContent = toFa(data.photos_purchases);
  $("#stat-test").textContent = toFa(data.test_total);
  $("#stat-worth").textContent = toFa(Math.round(totalWorth));
  const opts = state.compGroups.map((g) => `<option value="${escapeHtml(g.id)}">${escapeHtml(g.id)}</option>`).join("");
  setSelectOptions($("#buy-group"), opts);
  if ($("#q-group")) setSelectOptions($("#q-group"), opts);
  if ($("#ms-group")) setSelectOptions($("#ms-group"), opts);
  if ($("#buy-test-group")) setSelectOptions($("#buy-test-group"), opts);
  if ($("#bought-group-filter")) setSelectOptions($("#bought-group-filter"), `<option value="">همه تیم‌ها</option>` + opts, "");
  setSelectOptions($("#detail-group"), opts);
  setSelectOptions($("#test-group"), `<option value="">مدل سراسری</option>` + opts, "");
  setSelectOptions($("#run-group"), opts);
  if (state.compGroups.length) {
    showRunDataset(false);
    loadBoughtTestPhotos();
    refreshBuyPoolInfo();
    loadGroupQuestions();
    updateManualScoreTeamStatus();
    loadManualScores();
  }
  syncBuyModeUI();
  $("#buy-class").innerHTML = (data.classes || []).map((n, i) => `<option value="${i}">${escapeHtml(n)}</option>`).join("");
  if ($("#photo-class-filter")) {
    const clsOpts = `<option value="">همه دسته‌های حیوان</option>` +
      (data.classes || []).map((n, i) => `<option value="${i}">${escapeHtml(n)}</option>`).join("");
    setSelectOptions($("#photo-class-filter"), clsOpts, "");
  }
  renderLeaderboard();
  loadAllRunChart();
  const [photos, eventsRes] = await Promise.all([
    api("/api/competition/photos"),
    api("/api/competition/events"),
  ]);
  state.compPhotos = photos.photos || [];
  renderPhotos();
  state.compEvents = eventsRes.items || [];
  renderBoughtPhotos();
  await loadTestset();
  const ledger = await api("/api/competition/ledger?limit=100");
  renderLedger(ledger.items || []);
}

function renderLeaderboard() {
  const q = (state.leaderSearch || "").trim();
  const groups = state.compGroups.filter((g) => !q || String(g.id).includes(q));
  $("#leader-table").innerHTML = groups.map((g) => `<div class="leader-row">
      <span class="rank-circle${g.rank <= 3 ? " top" : ""}">${toFa(g.rank)}</span>
      <div class="leader-main"><b>${escapeHtml(g.id)}</b><span>نقد: ${toFa(Math.round(g.cash))} · عکس: ${toFa(g.holdings_count)} · ارزش عکس‌ها: ${toFa(Math.round(g.holdings_value))}${g.active_questions_count ? " · سوال فعال: " + toFa(g.active_questions_count) : ""}${g.best_accuracy == null ? "" : " · دقت: " + toFa(Math.round(g.best_accuracy * 100)) + "٪"}</span></div>
      <div class="leader-worth"><span>ارزش خالص</span><b>${toFa(Math.round(g.net_worth))}</b></div>
      <button class="mini" type="button" data-ms-group="${escapeHtml(g.id)}">امتیاز +/-</button>
      <button class="mini danger leader-del" type="button" data-del-group="${escapeHtml(g.id)}">حذف</button>
    </div>`).join("") || `<div class="leader-row">تیمی پیدا نشد.</div>`;
}

function renderPhotos() {
  const q = (state.photoSearch || "").trim();
  const clsFilter = $("#photo-class-filter")?.value ?? "";
  const viewMode = $("#photo-view-mode")?.value || "grid";
  const classes = state.comp?.classes || ["دسته ۱", "دسته ۲", "دسته ۳"];
  const items = state.compPhotos.filter((p) => {
    if (q && !String(p.number).includes(q)) return false;
    if (clsFilter !== "" && String(p.class_index) !== clsFilter) return false;
    return true;
  });

  if ($("#photos-summary")) {
    $("#photos-summary").textContent =
      `نمایش ${toFa(items.length)} از ${toFa(state.compPhotos.length)} عکس واقعی (همهٔ این ۱۲۰ عکس با خرید سفارشی قابل انتخاب هستند)`;
  }

  const grid = $("#photos-grid");
  const tblWrap = $("#photos-table-wrap");
  if (grid) grid.hidden = viewMode !== "grid";
  if (tblWrap) tblWrap.hidden = viewMode !== "table";

  if (grid && viewMode === "grid") {
    grid.innerHTML = items.map((p) => {
      const clsName = classes[p.class_index] || `دسته ${p.class_index + 1}`;
      const boughtTxt = (p.purchase_count || 0) > 0 ? ` · خرید: ${toFa(p.purchase_count)}` : "";
      return `<div class="album-item">
        <img src="/api/competition/photos/${p.number}/image?v=${p.class_index}" alt="#${p.number}" loading="lazy" />
        <div class="testset-cap"><b>#${toFa(p.number)}</b> · ${escapeHtml(clsName)}${boughtTxt}</div>
      </div>`;
    }).join("") || `<p class="summary">عکسی با این فیلتر پیدا نشد.</p>`;
  }

  if (viewMode === "table" || !grid) {
    $("#photo-table").innerHTML = `
      <thead><tr><th>شماره</th><th>عکس</th><th>نام دسته</th><th>قیمت سفارشی</th><th>تعداد خرید</th></tr></thead>
      <tbody>${items.map((p) => `<tr>
        <td>${toFa(p.number)}</td>
        <td><img src="/api/competition/photos/${p.number}/image?v=${p.class_index}" alt="" loading="lazy" style="width:56px;height:56px;object-fit:cover;border-radius:10px" /></td>
        <td>${escapeHtml(classes[p.class_index] || `دسته ${p.class_index + 1}`)}</td>
        <td>${toFa(Math.round(p.custom_price ?? p.price))}</td>
        <td>${toFa(p.purchase_count || 0)}</td>
      </tr>`).join("") || `<tr><td colspan="5">عکسی در all-photo نیست.</td></tr>`}</tbody>`;
  }
}

function eventTypeBadge(ev) {
  switch (ev.type) {
    case "buy": return `<span class="badge free">خرید سفارشی</span>`;
    case "buy_pool1": return `<span class="badge free">دسته ۱ (واقعی)</span>`;
    case "buy_pool2": return `<span class="badge free">دسته ۲ (واقعی)</span>`;
    case "buy_pool1_fake": return `<span class="badge sold">دسته ۱ (کفتار/فیک)</span>`;
    case "buy_pool2_fake": return `<span class="badge sold">دسته ۲ (کفتار/فیک)</span>`;
    case "buy_test": return `<span class="badge info">خرید عکس تست</span>`;
    case "sell": return `<span class="badge sold">فروش عکس</span>`;
    case "buy_question": return `<span class="badge info">خرید سوال</span>`;
    case "grade_question": return `<span class="badge free">نمره سوال</span>`;
    case "sell_question": return `<span class="badge sold">فروش سوال</span>`;
    case "manual_add": return `<span class="badge free">افزایش امتیاز دستی</span>`;
    case "manual_sub": return `<span class="badge sold">کاهش امتیاز دستی</span>`;
    case "test_score": return `<span class="badge free">امتیاز تست مدل</span>`;
    default: return `<span class="badge">${escapeHtml(ev.type_label || ev.type || "—")}</span>`;
  }
}

function eventDetailText(ev, classes) {
  const clsName = ev.class_index != null ? (classes[ev.class_index] || `دسته ${ev.class_index + 1}`) : "";
  if (ev.is_fake) {
    return ev.note || "کفتار (فیک — بدون آموزش)";
  }
  if (ev.type === "buy_test") {
    const parts = ["عکس تست"];
    if (clsName) parts.push(clsName);
    if (ev.note) parts.push(ev.note);
    return parts.join(" · ");
  }
  if (ev.category === "question") {
    return ev.note || ev.type_label || "سوال";
  }
  if (ev.category === "manual_score") {
    return ev.note || ev.type_label || "امتیاز دستی";
  }
  if (ev.type === "test_score") {
    return ev.note || ev.type_label || "امتیاز تست مدل";
  }
  const parts = [];
  if (clsName) parts.push(clsName);
  if (ev.note && ev.note !== "خرید سفارشی") parts.push(ev.note);
  return parts.join(" · ") || "—";
}

function eventMediaCell(ev) {
  if (ev.image_url) {
    return `<img class="event-thumb" src="${escapeHtml(ev.image_url)}" alt="" loading="lazy" />`;
  }
  if (ev.type === "buy_question") return `<span class="event-icon buy_question">سوال</span>`;
  if (ev.type === "grade_question") return `<span class="event-icon grade_question">نمره</span>`;
  if (ev.type === "sell_question") return `<span class="event-icon sell_question">فروش</span>`;
  if (ev.type === "manual_add") return `<span class="event-icon manual_add">+امتیاز</span>`;
  if (ev.type === "manual_sub") return `<span class="event-icon manual_sub">-امتیاز</span>`;
  if (ev.type === "test_score") return `<span class="event-icon test_score">+تست</span>`;
  return `<span class="event-icon">—</span>`;
}

function renderBoughtPhotos() {
  const classes = state.comp?.classes || ["روباه", "راکون", "پاندای قرمز"];
  const q = toEn((state.boughtSearch || "").trim()).toLowerCase();
  const typeFilter = state.boughtTypeFilter || "";
  const groupFilter = state.boughtGroupFilter || "";
  const allEvents = state.compEvents || [];

  const filtered = allEvents.filter((ev) => {
    if (typeFilter) {
      if (typeFilter === "photo_buy") {
        if (ev.category !== "photo_buy") return false;
      } else if (typeFilter === "question") {
        if (ev.category !== "question") return false;
      } else if (typeFilter === "manual_score") {
        if (ev.category !== "manual_score") return false;
      } else if (ev.type !== typeFilter) {
        return false;
      }
    }
    if (groupFilter && ev.group_id !== groupFilter) return false;
    if (q) {
      const hay = toEn([
        ev.group_id,
        ev.item_number,
        ev.item_label,
        ev.type_label,
        ev.note,
        eventDetailText(ev, classes),
      ].join(" ")).toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const sortKey = state.boughtSortKey || "id";
  const sortDir = state.boughtSortDir === "asc" ? 1 : -1;
  const sorted = [...filtered].sort((a, b) => {
    let cmp = 0;
    if (sortKey === "id" || sortKey === "item_number" || sortKey === "price" || sortKey === "cash_delta" || sortKey === "balance_after") {
      cmp = (Number(a[sortKey] || 0) - Number(b[sortKey] || 0)) * sortDir;
    } else if (sortKey === "group_id") {
      cmp = String(a.group_id || "").localeCompare(String(b.group_id || ""), undefined, { numeric: true, sensitivity: "base" }) * sortDir;
    } else if (sortKey === "type_label") {
      cmp = String(a.type_label || "").localeCompare(String(b.type_label || ""), "fa") * sortDir;
    } else if (sortKey === "detail") {
      cmp = eventDetailText(a, classes).localeCompare(eventDetailText(b, classes), "fa", { numeric: true }) * sortDir;
    }
    return cmp || (Number(b.id || 0) - Number(a.id || 0));
  });

  const limit = state.boughtLimit > 0 ? state.boughtLimit : sorted.length;
  const visible = sorted.slice(0, limit);

  if ($("#bought-summary")) {
    const photoBuys = filtered.filter((e) => e.category === "photo_buy").length;
    const questionEvs = filtered.filter((e) => e.category === "question").length;
    const manualEvs = filtered.filter((e) => e.category === "manual_score").length;
    const sells = filtered.filter((e) => e.type === "sell").length;
    $("#bought-summary").textContent =
      `نمایش ${toFa(visible.length)} از ${toFa(filtered.length)} اتفاق (کل: ${toFa(allEvents.length)}) · ` +
      `خرید عکس: ${toFa(photoBuys)} · سوال و نمره: ${toFa(questionEvs)} · امتیاز دستی: ${toFa(manualEvs)} · فروش عکس: ${toFa(sells)}`;
  }

  const thSort = (key, label) => {
    const isActive = sortKey === key;
    const ind = isActive ? (state.boughtSortDir === "asc" ? "▲" : "▼") : "⇅";
    return `<th class="sort-th${isActive ? " active" : ""}" data-sort-key="${key}">${label}<span class="sort-ind">${ind}</span></th>`;
  };

  $("#bought-table").innerHTML = `
    <thead><tr>
      ${thSort("item_number", "شماره / مورد")}
      <th>تصویر / نماد</th>
      ${thSort("type_label", "نوع اتفاق")}
      ${thSort("detail", "دسته / جزئیات")}
      ${thSort("price", "مبلغ / نمره")}
      ${thSort("balance_after", "موجودی بعد")}
      ${thSort("group_id", "تیم")}
      ${thSort("id", "زمان")}
    </tr></thead>
    <tbody>${visible.map((ev) => {
      const detail = eventDetailText(ev, classes);
      const amount = Math.round(Number(ev.price || 0) * 10) / 10;
      const isPositive = Number(ev.cash_delta || 0) > 0;
      const amountText = amount === 0 ? "۰" : `${isPositive ? "+" : "-"}${toFa(amount)}`;
      const amountClass = amount === 0 ? "" : (isPositive ? "delta-pos" : "delta-neg");
      return `<tr>
        <td><b>${escapeHtml(toFa(ev.item_label || `#${ev.item_number}`))}</b></td>
        <td>${eventMediaCell(ev)}</td>
        <td>${eventTypeBadge(ev)}</td>
        <td>${escapeHtml(detail)}</td>
        <td><span class="${amountClass}">${amountText}</span></td>
        <td>${toFa(Math.round(ev.balance_after || 0))}</td>
        <td><b>${escapeHtml(ev.group_id || "—")}</b></td>
        <td>${fmtLocal(ev.created_at)}</td>
      </tr>`;
    }).join("") || `<tr><td colspan="8">اتفاقی با این فیلتر پیدا نشد.</td></tr>`}</tbody>`;

  if ($("#bought-more-wrap")) {
    const hasMore = sorted.length > visible.length;
    $("#bought-more-wrap").hidden = !hasMore;
  }
}

async function loadTestset() {
  const set = state.testsetSet || "test";
  if (set === "both") {
    const [main, hard] = await Promise.all([
      api("/api/competition/test-photos?test_set=test"),
      api("/api/competition/test-photos?test_set=hard"),
    ]);
    state.testPhotos = [...(main.photos || []), ...(hard.photos || [])];
  } else {
    const testPhotos = await api(`/api/competition/test-photos?test_set=${set}`);
    state.testPhotos = testPhotos.photos || [];
  }
  renderTestset();
}

$("#testset-set").addEventListener("change", () => {
  state.testsetSet = $("#testset-set").value;
  loadTestset();
});

function renderTestset() {
  const el = $("#testset-grid");
  if (!el) return;
  el.innerHTML = (state.testPhotos || []).map((t) => {
    const hardBadge = (state.testsetSet === "both" && t.test_set === "hard") ? " · سخت" : "";
    return `<div class="album-item">
      <img src="/api/competition/test-photos/image?file=${encodeURIComponent(t.file)}&test_set=${t.test_set || state.testsetSet || "test"}" alt="" />
      <div class="testset-cap">${t.number != null ? `#${toFa(t.number)} · ` : ""}${t.class_index == null ? "بدون دسته" : "دسته " + toFa(t.class_index + 1)} · ${escapeHtml(t.name)}${hardBadge}</div>
    </div>`;
  }).join("") || `<p class="summary">عکس تستی نیست.</p>`;
}

async function loadBoughtTestPhotos() {
  const sel = $("#buy-test-group");
  const el = $("#bought-test-grid");
  if (!sel || !el || !sel.value) return;
  try {
    const data = await api(`/api/competition/groups/${encodeURIComponent(sel.value)}/test-photos`);
    const photos = data.photos || [];
    el.innerHTML = photos.map((t) => `<div class="album-item">
      <img src="/api/competition/test-photos/image?file=${encodeURIComponent(t.file)}&test_set=test" alt="" />
      <div class="testset-cap">${t.number != null ? `#${toFa(t.number)} · ` : ""}${t.class_index == null ? "بدون دسته" : "دسته " + toFa(t.class_index + 1)} · ${escapeHtml(t.name)}</div>
    </div>`).join("") || `<p class="summary">این گروه هنوز عکس تستی نخریده است.</p>`;
  } catch (ex) {
    el.innerHTML = `<p class="summary">${escapeHtml(ex.message)}</p>`;
  }
}

if ($("#buy-test-group")) {
  $("#buy-test-group").addEventListener("change", loadBoughtTestPhotos);
}

if ($("#buy-test-btn")) {
  $("#buy-test-btn").addEventListener("click", async () => {
    const err = $("#buy-test-error");
    err.hidden = true;
    $("#buy-test-msg").textContent = "";
    const body = new FormData();
    body.append("group_id", $("#buy-test-group").value);
    body.append("numbers", $("#buy-test-numbers").value);
    if ($("#buy-test-price").value) body.append("price", $("#buy-test-price").value);
    try {
      const data = await api("/api/competition/test-photos/buy", { method: "POST", body });
      $("#buy-test-msg").textContent =
        `${toFa(data.bought.length)} عکس تست خریداری شد · مجموع ${toFa(Math.round(data.total))} · موجودی بعد ${toFa(Math.round(data.cash_after))}`;
      $("#buy-test-numbers").value = "";
      await loadCompetition();
      await loadBoughtTestPhotos();
    } catch (ex) {
      err.hidden = false;
      err.textContent = ex.message;
    }
  });
}

function renderLedger(items) {
  const typeBadge = (t) => {
    if (t.type === "buy") return `<span class="badge free">خرید سفارشی</span>`;
    if (t.type === "buy_pool1") return `<span class="badge free">دسته ۱ (واقعی)</span>`;
    if (t.type === "buy_pool2") return `<span class="badge free">دسته ۲ (واقعی)</span>`;
    if (t.type === "buy_pool1_fake") return `<span class="badge sold">دسته ۱ (کفتار/فیک)</span>`;
    if (t.type === "buy_pool2_fake") return `<span class="badge sold">دسته ۲ (کفتار/فیک)</span>`;
    if (t.type === "buy_test") return `<span class="badge">خرید عکس تست</span>`;
    if (t.type === "buy_question") return `<span class="badge free">خرید سوال</span>`;
    if (t.type === "grade_question") return `<span class="badge free">نمره سوال</span>`;
    if (t.type === "sell_question") return `<span class="badge sold">فروش سوال</span>`;
    if (t.type === "manual_add") return `<span class="badge free">افزایش امتیاز دستی</span>`;
    if (t.type === "manual_sub") return `<span class="badge sold">کاهش امتیاز دستی</span>`;
    return `<span class="badge sold">فروش به بانک</span>`;
  };
  $("#ledger-table").innerHTML = `
    <thead><tr><th>گروه</th><th>شماره / جایگاه</th><th>نوع</th><th>قیمت</th><th>موجودی بعد</th><th>توضیحات</th><th>تاریخ</th></tr></thead>
    <tbody>${items.map((t) => `<tr>
      <td>${escapeHtml(t.group_id)}</td><td>${(t.type === "manual_add" || t.type === "manual_sub") ? "—" : toFa(t.photo_number)}</td>
      <td>${typeBadge(t)}</td><td>${toFa(Math.round(t.price))}</td>
      <td>${toFa(Math.round(t.balance_after))}</td>
      <td>${escapeHtml(t.note || "—")}</td>
      <td>${fmtLocal(t.created_at)}</td>
    </tr>`).join("") || `<tr><td colspan="7">هنوز خریدی ثبت نشده.</td></tr>`}</tbody>`;
}

async function showGroupDetail() {
  const id = $("#detail-group").value;
  if (!id) return;
  const g = await api(`/api/competition/groups/${encodeURIComponent(id)}`);
  $("#detail-summary").textContent =
    `${g.id} · موجودی ${toFa(Math.round(g.cash))} · ${toFa(g.holdings_count)} عکس · ارزش دارایی ${toFa(Math.round(g.holdings_value))} · ارزش خالص ${toFa(Math.round(g.net_worth))} · کل خرید ${toFa(Math.round(g.total_spent))}`;
  $("#detail-table").innerHTML = `
    <thead><tr><th>شماره عکس</th><th>تعداد</th><th>ارزش کل</th><th>دسته</th><th>فایل</th></tr></thead>
    <tbody>${g.holdings.map((h) => `<tr>
      <td>${toFa(h.number)}</td><td>${toFa(h.quantity)}</td><td>${toFa(Math.round(h.bought_price || 0))}</td>
      <td>${toFa(h.class_index + 1)}</td><td>${escapeHtml(h.filename)}</td>
    </tr>`).join("") || `<tr><td colspan="5">این گروه هنوز عکسی ندارد.</td></tr>`}</tbody>`;
}

// دسته عکس‌ها از روی شماره‌شان: ۱–۴۰ دسته ۱، ۴۱–۸۰ دسته ۲، ۸۱–۱۲۰ دسته ۳.
// اگر همه شماره‌های نوشته‌شده یک دسته باشند، همان دسته برمی‌گردد.
function numbersClass(text) {
  const nums = [];
  for (const part of String(text || "").split(",")) {
    const p = part.trim();
    if (!p) continue;
    const m = p.match(/^(\d+)\s*-\s*(\d+)$/);
    if (m) {
      const a = parseInt(m[1], 10), b = parseInt(m[2], 10);
      for (let n = Math.min(a, b); n <= Math.max(a, b); n++) nums.push(n);
    } else if (/^\d+$/.test(p)) {
      nums.push(parseInt(p, 10));
    } else {
      return null;
    }
  }
  if (!nums.length) return null;
  const cls = nums.map((n) => (n >= 1 && n <= 40 ? 0 : n >= 41 && n <= 80 ? 1 : n >= 81 && n <= 120 ? 2 : null));
  if (cls.includes(null)) return null;
  return cls.every((c) => c === cls[0]) ? cls[0] : null;
}

function syncBuyModeUI() {
  const mode = $("#buy-mode")?.value || "pool1";
  const isCustom = mode === "custom";
  if ($("#buy-random-fields")) $("#buy-random-fields").hidden = isCustom;
  if ($("#buy-custom-fields")) $("#buy-custom-fields").hidden = !isCustom;
  updatePoolInfoText();
}

function updatePoolInfoText() {
  const el = $("#buy-pool-info");
  const mode = $("#buy-mode")?.value || "pool1";
  if (!el || mode === "custom") return;
  const pool = state.poolStatus?.pools?.[mode];
  if (!pool) {
    el.textContent = "در حال بارگذاری وضعیت دسته...";
    return;
  }
  const count = Math.max(1, parseInt($("#buy-count")?.value || "1", 10) || 1);
  const override = $("#buy-random-price")?.value;
  const unitPrice = override ? Number(override) : Number(pool.price);
  const total = Math.round(unitPrice * count);
  el.textContent =
    `${pool.label} · باقیمانده برای این گروه: ${toFa(pool.remaining)} از ${toFa(pool.total_slots)} عکس` +
    ` · قیمت هر عکس: ${toFa(Math.round(unitPrice))} · مجموع ${toFa(count)} عکس: ${toFa(total)}`;
}

async function refreshBuyPoolInfo() {
  const gid = $("#buy-group")?.value;
  if (!gid) return;
  try {
    const data = await api(`/api/competition/pools?group_id=${encodeURIComponent(gid)}`);
    state.poolStatus = data;
    if ($("#buy-mode")) {
      const p1 = data.pools?.pool1?.price ?? 30;
      const p2 = data.pools?.pool2?.price ?? 40;
      const pc = data.custom_price ?? 60;
      const opts = $("#buy-mode").options;
      if (opts[0]) opts[0].textContent = `دسته ۱ — خرید تصادفی (۴۰ عکس · ۴۰٪ کفتار/فیک · قیمت ${toFa(Math.round(p1))})`;
      if (opts[1]) opts[1].textContent = `دسته ۲ — خرید تصادفی (۸۰ عکس · ۲۰٪ کفتار/فیک · قیمت ${toFa(Math.round(p2))})`;
      if (opts[2]) opts[2].textContent = `خرید سفارشی از بین ۱۲۰ عکس واقعی (۰٪ فیک · قیمت ${toFa(Math.round(pc))})`;
    }
    updatePoolInfoText();
  } catch (_) {}
}

async function doRandomPoolBuy() {
  const err = $("#buy-error");
  err.hidden = true;
  $("#buy-msg").textContent = "";
  if ($("#buy-draw-results")) $("#buy-draw-results").innerHTML = "";
  const mode = $("#buy-mode")?.value || "pool1";
  const count = Math.max(1, parseInt($("#buy-count")?.value || "1", 10) || 1);
  const body = new FormData();
  body.append("group_id", $("#buy-group").value);
  body.append("pool_id", mode);
  body.append("count", String(count));
  if ($("#buy-random-price")?.value) body.append("price", $("#buy-random-price").value);
  try {
    const data = await api("/api/competition/buy-random", { method: "POST", body });
    const classes = state.comp?.classes || ["روباه", "راکون", "پاندای قرمز"];
    const drawn = data.drawn || [];
    const itemsText = drawn.map((item) =>
      item.is_fake
        ? `کفتار/فیک (جایگاه ${toFa(item.slot)})`
        : `#${toFa(item.photo_number)} (${classes[item.class_index] || "نامشخص"})`
    ).join("، ");
    $("#buy-msg").textContent =
      `${data.pool_label} · عکس‌های آمده: ${itemsText} · ` +
      `(${toFa(data.real_count)} واقعی وارد آموزش، ${toFa(data.fake_count)} کفتار کنار گذاشته شد) · ` +
      `مجموع ${toFa(Math.round(data.total))} · موجودی بعد ${toFa(Math.round(data.cash_after))}`;
    if ($("#buy-draw-results")) {
      $("#buy-draw-results").innerHTML = drawn.map((item) => {
        const cap = item.is_fake
          ? `جایگاه ${toFa(item.slot)} · کفتار (فیک — بدون آموزش ❌)`
          : `جایگاه ${toFa(item.slot)} · عکس #${toFa(item.photo_number)} (${escapeHtml(classes[item.class_index] || "")}) ✅`;
        return `<div class="album-item">
          <img src="${escapeHtml(item.image_url)}" alt="" />
          <div class="testset-cap">${cap}</div>
        </div>`;
      }).join("");
    }
    await loadCompetition();
    await showGroupDetail();
  } catch (ex) {
    err.hidden = false;
    err.textContent = ex.message;
  }
}

async function doBuyOrSell(kind) {
  const err = $("#buy-error");
  err.hidden = true;
  $("#buy-msg").textContent = "";
  if ($("#buy-draw-results")) $("#buy-draw-results").innerHTML = "";
  const body = new FormData();
  body.append("group_id", $("#buy-group").value);
  body.append("numbers", $("#buy-numbers").value);
  if (kind === "buy") {
    body.append("class_index", $("#buy-class").value);
    if ($("#buy-price").value) body.append("price", $("#buy-price").value);
  }
  try {
    const data = await api(kind === "buy" ? "/api/competition/buy" : "/api/competition/sell", { method: "POST", body });
    const classes = state.comp?.classes || ["روباه", "راکون", "پاندای قرمز"];
    if (kind === "buy") {
      const bought = data.bought || [];
      const itemsText = bought.map((p) => `#${toFa(p.number)} (${classes[p.class_index] || "نامشخص"})`).join("، ");
      $("#buy-msg").textContent =
        `${toFa(bought.length)} عکس سفارشی خریده شد: ${itemsText} · مجموع ${toFa(Math.round(data.total))} · موجودی بعد ${toFa(Math.round(data.cash_after))}`;
      if ($("#buy-draw-results")) {
        $("#buy-draw-results").innerHTML = bought.map((p) => `<div class="album-item">
          <img src="/api/competition/photos/${p.number}/image?v=${p.class_index}" alt="" />
          <div class="testset-cap">عکس #${toFa(p.number)} (${escapeHtml(classes[p.class_index] || "")}) ✅</div>
        </div>`).join("");
      }
    } else {
      const soldText = (data.sold || []).map((s) => `#${toFa(s.number)}`).join("، ");
      $("#buy-msg").textContent =
        `${toFa(data.sold.length)} عکس فروخته شد (${soldText}) · مجموع ${toFa(Math.round(data.total))} · موجودی بعد ${toFa(Math.round(data.cash_after))}`;
    }
    await loadCompetition();
    await showGroupDetail();
  } catch (ex) {
    err.hidden = false;
    err.textContent = ex.message;
  }
}

$("#save-settings").addEventListener("click", async () => {
  const body = new FormData();
  body.append("starting_capital", $("#set-capital").value);
  if ($("#set-pool1-price")) body.append("pool1_price", $("#set-pool1-price").value);
  if ($("#set-pool2-price")) body.append("pool2_price", $("#set-pool2-price").value);
  body.append("custom_photo_price", $("#set-price").value);
  body.append("default_photo_price", $("#set-price").value);
  if ($("#set-test-price")) body.append("test_photo_price", $("#set-test-price").value);
  body.append("sellback_rate", $("#set-sellback").value);
  if ($("#set-question-price")) body.append("question_price", $("#set-question-price").value);
  if ($("#set-max-questions")) body.append("max_active_questions", $("#set-max-questions").value);
  if ($("#set-test-reward")) body.append("test_reward_per_photo", $("#set-test-reward").value);
  if ($("#set-show-per-class")) body.append("show_per_class_correct", $("#set-show-per-class").checked ? "1" : "0");
  if ($("#set-show-per-class-photos")) body.append("show_per_class_photos", $("#set-show-per-class-photos").checked ? "1" : "0");
  try {
    await api("/api/competition/settings", { method: "POST", body });
    await loadCompetition();
    alert("تنظیمات ذخیره شد.");
  } catch (ex) { alert(ex.message); }
});
$("#rescan-btn").addEventListener("click", async () => { await api("/api/competition/rescan", { method: "POST" }); await loadCompetition(); });
if ($("#buy-mode")) $("#buy-mode").addEventListener("change", syncBuyModeUI);
if ($("#buy-group")) $("#buy-group").addEventListener("change", refreshBuyPoolInfo);
if ($("#buy-count")) $("#buy-count").addEventListener("input", updatePoolInfoText);
if ($("#buy-random-price")) $("#buy-random-price").addEventListener("input", updatePoolInfoText);
if ($("#buy-random-btn")) $("#buy-random-btn").addEventListener("click", doRandomPoolBuy);
$("#buy-btn").addEventListener("click", () => doBuyOrSell("buy"));
$("#sell-btn").addEventListener("click", () => doBuyOrSell("sell"));
$("#buy-numbers").addEventListener("input", (e) => {
  const c = numbersClass(e.target.value);
  if (c !== null) $("#buy-class").value = String(c);
});
async function deleteGroup(id) {
  if (!id) return false;
  if (!confirm(`تیم «${id}» حذف شود؟ این کار برگشت‌ناپذیر است. تیمی که عکس دارد اول باید عکس‌هایش را به بانک پس بدهد.`)) return false;
  try {
    await api(`/api/competition/groups/${encodeURIComponent(id)}`, { method: "DELETE" });
    if ($("#detail-group").value === id) {
      $("#detail-summary").textContent = `تیم ${id} حذف شد.`;
      $("#detail-table").innerHTML = "";
    }
    await loadCompetition();
    return true;
  } catch (ex) {
    alert(ex.message);
    return false;
  }
}

$("#detail-btn").addEventListener("click", showGroupDetail);
$("#delete-group-btn").addEventListener("click", () => deleteGroup($("#detail-group").value));
$("#leader-table").addEventListener("click", (e) => {
  const msBtn = e.target.closest("[data-ms-group]");
  if (msBtn) {
    const gid = msBtn.dataset.msGroup;
    activateTab("manual-score");
    if ($("#ms-group")) {
      $("#ms-group").value = gid;
      if ($("#ms-error")) $("#ms-error").hidden = true;
      if ($("#ms-msg")) $("#ms-msg").textContent = "";
      updateManualScoreTeamStatus();
      loadManualScores();
    }
    if ($("#ms-amount")) $("#ms-amount").focus();
    return;
  }
  const btn = e.target.closest("[data-del-group]");
  if (!btn) return;
  deleteGroup(btn.dataset.delGroup);
});
$("#photo-search").addEventListener("input", (e) => { state.photoSearch = e.target.value; renderPhotos(); });
if ($("#photo-class-filter")) $("#photo-class-filter").addEventListener("change", renderPhotos);
if ($("#photo-view-mode")) $("#photo-view-mode").addEventListener("change", renderPhotos);
$("#leader-search").addEventListener("input", (e) => { state.leaderSearch = e.target.value; renderLeaderboard(); });
$("#bought-search").addEventListener("input", (e) => {
  state.boughtSearch = e.target.value;
  state.boughtLimit = 250;
  renderBoughtPhotos();
});
if ($("#bought-type-filter")) {
  $("#bought-type-filter").addEventListener("change", (e) => {
    state.boughtTypeFilter = e.target.value;
    state.boughtLimit = 250;
    renderBoughtPhotos();
  });
}
if ($("#bought-group-filter")) {
  $("#bought-group-filter").addEventListener("change", (e) => {
    state.boughtGroupFilter = e.target.value;
    state.boughtLimit = 250;
    renderBoughtPhotos();
  });
}
if ($("#bought-sort")) {
  $("#bought-sort").addEventListener("change", (e) => {
    const [key, dir] = String(e.target.value || "id:desc").split(":");
    state.boughtSortKey = key || "id";
    state.boughtSortDir = dir === "asc" ? "asc" : "desc";
    renderBoughtPhotos();
  });
}
if ($("#bought-table")) {
  $("#bought-table").addEventListener("click", (e) => {
    const th = e.target.closest("th[data-sort-key]");
    if (!th) return;
    const key = th.dataset.sortKey;
    if (state.boughtSortKey === key) {
      state.boughtSortDir = state.boughtSortDir === "asc" ? "desc" : "asc";
    } else {
      state.boughtSortKey = key;
      state.boughtSortDir = (key === "group_id" || key === "type_label" || key === "detail" || key === "item_number") ? "asc" : "desc";
    }
    const sortSel = $("#bought-sort");
    const val = `${state.boughtSortKey}:${state.boughtSortDir}`;
    if (sortSel && Array.from(sortSel.options).some((o) => o.value === val)) {
      sortSel.value = val;
    }
    renderBoughtPhotos();
  });
}
if ($("#bought-show-more")) {
  $("#bought-show-more").addEventListener("click", () => {
    state.boughtLimit = (state.boughtLimit || 250) + 250;
    renderBoughtPhotos();
  });
}
if ($("#bought-show-all")) {
  $("#bought-show-all").addEventListener("click", () => {
    state.boughtLimit = 0;
    renderBoughtPhotos();
  });
}
$("#create-team-btn").addEventListener("click", async () => {
  const err = $("#new-team-error");
  err.hidden = true;
  $("#new-team-msg").textContent = "";
  const id = $("#new-team-id").value.trim();
  if (!id) { err.hidden = false; err.textContent = "شناسه تیم را بنویس."; return; }
  const body = new FormData();
  body.append("group_id", id);
  const name = $("#new-team-name").value.trim();
  if (name) body.append("name", name);
  const capital = $("#new-team-capital").value;
  if (capital) body.append("capital", capital);
  try {
    await api("/api/competition/groups", { method: "POST", body });
    $("#new-team-msg").textContent = `تیم ${id} ساخته شد.`;
    $("#new-team-id").value = ""; $("#new-team-name").value = ""; $("#new-team-capital").value = "";
    await loadCompetition();
  } catch (ex) { err.hidden = false; err.textContent = ex.message; }
});
$("#train-group-btn").addEventListener("click", async () => {
  const id = $("#test-group").value;
  if (!id) { alert("برای آموزش مدل گروه، اول یک گروه انتخاب کن."); return; }
  const body = new FormData(); body.append("epochs", "12"); body.append("batch_size", "8");
  try { await api(`/api/competition/train/${encodeURIComponent(id)}`, { method: "POST", body }); $("#comp-test-summary").textContent = "آموزش مدل گروه شروع شد؛ چند دقیقه صبر کن و بعد تست را بزن."; }
  catch (ex) { alert(ex.message); }
});
$("#test-folder-btn").addEventListener("click", async () => {
  const body = new FormData();
  if ($("#test-group").value) body.append("group_id", $("#test-group").value);
  body.append("test_set", state.testsetSet || "test");
  try {
    const data = await api("/api/competition/test-folder", { method: "POST", body });
    const acc = data.accuracy == null ? "" : ` · دقت ${toFa(Math.round(data.accuracy * 100))}٪ روی ${toFa(data.scored)} عکس دارای برچسب واقعی`;
    $("#comp-test-summary").textContent = `${data.model} · ${toFa(data.results.length)} عکس تست${acc}`;
    $("#comp-test-results").innerHTML = data.results.map((item) => `<article class="result">
      <img src="${item.thumb || ""}" alt="" />
      <div class="meta"><b>${escapeHtml(item.label)} · ${toFa(Math.round(item.confidence * 100))}٪</b>
      <div>عکس ${item.number == null ? "؟" : toFa(item.number)} · ${escapeHtml(item.file || "")}</div></div>
    </article>`).join("");
    await loadCompetition();
  } catch (ex) { alert(ex.message); }
});

// ---------------- اجرای تست یک تیم ----------------
// clearResults فقط موقع عوض کردن تیم یا شروع اجرای تازه؛
// موقع رفرش کلی صفحه (loadCompetition) نتیجه‌ها پاک نمی‌شوند.
async function showRunDataset(clearResults = true) {
  const id = $("#run-group").value;
  if (!id) return;
  if (clearResults) {
    $("#run-results").innerHTML = "";
    $("#run-photos-summary").textContent = "عکس‌های تست";
  }
  try {
    const d = await api(`/api/competition/groups/${encodeURIComponent(id)}/dataset`);
    $("#run-dataset").textContent =
      `${id} · ${d.classes.map((c) => `${escapeHtml(c.name)}: ${toFa(c.count)} عکس`).join(" · ")} · مجموع ${toFa(d.total)} عکس — ${d.message}`;
  } catch (ex) {
    $("#run-dataset").textContent = ex.message;
  }
  renderRunHistory();
  if (!state.activeSingleRun) {
    try {
      const st = await api(`/api/competition/train/${encodeURIComponent(id)}/status`);
      if (st && st.running) {
        monitorGroupRun(id, { runTestAfter: false });
      } else {
        $("#run-btn").disabled = false;
        $("#run-cancel-btn").disabled = true;
      }
    } catch (_) {}
  }
}

// کارت نتیجه یک عکس تست — هم برای اجرای تازه، هم برای دیدن اجرای قبلی از جدول
function resultCard(item, classes) {
  const predIndex = item.index ?? item.predicted_index;
  const photoNum = item.number ?? item.photo_number;
  const ok = item.truth != null && predIndex === item.truth;
  const truth = item.truth == null ? "؟" : escapeHtml((classes || [])[item.truth] || ("دسته " + (item.truth + 1)));
  const set = item.test_set || "test";
  const thumb = item.thumb || `/api/competition/test-photos/image?file=${encodeURIComponent(item.file || "")}&test_set=${set}`;
  return `<article class="result">
      <img src="${thumb}" alt="" />
      <div class="meta"><b>${escapeHtml(item.label)} · ${toFa(Math.round((item.confidence || 0) * 100))}٪</b>
      <div>عکس ${photoNum == null ? "؟" : toFa(photoNum)} · برچسب واقعی: ${truth} ${item.truth != null ? (ok ? "✅" : "❌") : ""}</div></div>
    </article>`;
}

function parseRunArch(modelLabel) {
  const m = String(modelLabel || "").match(/\(([^)]+)\)\s*$/);
  return m ? m[1] : "SmallCNN";
}

function testSetLabel(s) {
  return s === "hard" ? "تست سخت" : s === "both" ? "معمولی + سخت" : "معمولی";
}

async function renderRunHistory() {
  const id = $("#run-group").value;
  const data = await api("/api/competition/test-runs");
  const items = (data.items || []).filter((r) => !id || r.group_id === id);
  $("#run-history").innerHTML = `
    <thead><tr><th>تاریخ</th><th>مدل</th><th>معماری</th><th>مجموعه</th><th>دقت</th><th>درست / دارای برچسب</th><th>دور آموزش</th><th></th></tr></thead>
    <tbody>${items.map((r) => `<tr>
      <td>${fmtLocal(r.created_at)}</td>
      <td>${escapeHtml(r.model || "")}</td>
      <td>${escapeHtml(parseRunArch(r.model))}</td>
      <td>${testSetLabel(r.test_set)}</td>
      <td>${r.accuracy == null ? "—" : toFa(Math.round(r.accuracy * 100)) + "٪"}</td>
      <td>${toFa(r.correct || 0)} / ${toFa(r.scored || 0)}</td>
      <td>${r.epochs == null ? "—" : toFa(r.epochs)}</td>
      <td><button class="mini" type="button" data-run-id="${r.id}">عکس‌ها</button></td>
    </tr>`).join("") || `<tr><td colspan="8">هنوز تستی برای این تیم ثبت نشده.</td></tr>`}</tbody>`;
}

// دیدن عکس‌های یک اجرای قبلی از جدول
$("#run-history").addEventListener("click", async (e) => {
  const btn = e.target.closest("[data-run-id]");
  if (!btn) return;
  btn.disabled = true;
  try {
    const data = await api(`/api/competition/test-runs/${btn.dataset.runId}/items`);
    const items = data.items || [];
    $("#run-photos-summary").textContent = `عکس‌های تست (${toFa(items.length)} عکس)`;
    $("#run-results").innerHTML = items.map((item) => resultCard(item, data.classes || [])).join("")
      || `<p class="summary">عکسی برای این اجرا ذخیره نشده.</p>`;
    $("#run-photos-details").open = true;
    $("#run-photos-details").scrollIntoView({ behavior: "smooth", block: "nearest" });
  } catch (ex) { alert(ex.message); }
  finally { btn.disabled = false; }
});

$("#run-epochs").addEventListener("input", (e) => { $("#run-epochs-val").textContent = toFa(e.target.value); });
$("#run-group").addEventListener("change", () => showRunDataset(true));

async function monitorGroupRun(id, opts = {}) {
  if (state.activeSingleRun) return;
  const runTestAfter = opts.runTestAfter !== false;
  const btn = $("#run-btn");
  const cancelBtn = $("#run-cancel-btn");
  const runCtx = { groupId: id, cancelledByUser: false, abortController: null };
  state.activeSingleRun = runCtx;
  btn.disabled = true;
  cancelBtn.disabled = false;
  const setProgress = (pct, msg) => {
    $("#run-progress").style.width = `${Math.max(0, Math.min(100, pct))}%`;
    $("#run-log").textContent = msg;
  };
  try {
    let st = await api(`/api/competition/train/${encodeURIComponent(id)}/status`);
    for (let i = 0; i < 600; i++) {
      const pct = st.total ? (st.epoch / st.total) * 90 : 10;
      setProgress(pct, st.cancel ? (st.message || "در حال لغو آموزش...") : `در حال آموزش مدل ${id}... ${st.message}`);
      if (!st.running) break;
      await new Promise((r) => setTimeout(r, 1200));
      st = await api(`/api/competition/train/${encodeURIComponent(id)}/status`);
    }
    if ((st && st.cancelled) || runCtx.cancelledByUser) {
      setProgress(0, st?.message || "آموزش توسط کاربر لغو شد.");
      return;
    }
    if (!st || st.error) throw new Error(st?.error || "آموزش تمام نشد.");
    if (!st.done) throw new Error("آموزش در زمان مورد انتظار تمام نشد؛ دوباره تلاش کن.");
    if (!runTestAfter) {
      setProgress(100, st.message || "آموزش تمام شد.");
      return;
    }
    setProgress(92, "آموزش تمام شد؛ در حال اجرای تست‌ها...");
    const tBody = new FormData();
    tBody.append("group_id", id);
    tBody.append("epochs", opts.epochs || $("#run-epochs").value);
    tBody.append("test_set", opts.testSet || $("#run-testset").value);
    runCtx.abortController = new AbortController();
    const data = await api("/api/competition/test-folder", {
      method: "POST",
      body: tBody,
      signal: runCtx.abortController.signal,
    });
    setProgress(100, "تمام شد.");
    const acc = data.accuracy == null ? "" : ` · دقت ${toFa(Math.round(data.accuracy * 100))}٪ روی ${toFa(data.scored)} عکس دارای برچسب واقعی (${toFa(data.correct)} درست)`;
    $("#run-summary").textContent = `${data.model} · ${toFa(data.results.length)} عکس تست${acc}`;
    $("#run-photos-summary").textContent = `عکس‌های تست (${toFa(data.results.length)} عکس)`;
    $("#run-results").innerHTML = data.results.map((item) => resultCard(item, data.classes)).join("");
    $("#run-photos-details").open = true;
    state.activeSingleRun = null;
    await loadCompetition();
    renderRunHistory();
  } catch (ex) {
    if (ex.name === "AbortError" || runCtx.cancelledByUser) {
      setProgress(0, "اجرا توسط کاربر لغو شد.");
      return;
    }
    setProgress(0, ex.message);
    alert(ex.message);
  } finally {
    state.activeSingleRun = null;
    btn.disabled = false;
    cancelBtn.disabled = true;
  }
}

$("#run-cancel-btn").addEventListener("click", async () => {
  const ctx = state.activeSingleRun;
  const id = ctx?.groupId || $("#run-group").value;
  if (!id) return;
  const cancelBtn = $("#run-cancel-btn");
  cancelBtn.disabled = true;
  if (ctx) {
    ctx.cancelledByUser = true;
    if (ctx.abortController) ctx.abortController.abort();
  }
  try {
    const st = await api(`/api/competition/train/${encodeURIComponent(id)}/cancel`, { method: "POST" });
    $("#run-log").textContent = st.message || "در حال لغو آموزش...";
  } catch (ex) {
    cancelBtn.disabled = false;
    alert(ex.message);
  }
});

$("#run-btn").addEventListener("click", async () => {
  const id = $("#run-group").value;
  if (!id) { alert("اول یک تیم انتخاب کن."); return; }
  if (state.activeSingleRun) return;
  $("#run-results").innerHTML = "";
  $("#run-photos-summary").textContent = "عکس‌های تست";
  $("#run-summary").textContent = "";
  $("#run-progress").style.width = "5%";
  $("#run-log").textContent = `در حال شروع آموزش مدل ${id}...`;
  try {
    const body = new FormData();
    body.append("epochs", $("#run-epochs").value);
    body.append("batch_size", "8");
    body.append("arch", $("#run-arch").value);
    await api(`/api/competition/train/${encodeURIComponent(id)}`, { method: "POST", body });
    await monitorGroupRun(id, {
      runTestAfter: true,
      epochs: $("#run-epochs").value,
      testSet: $("#run-testset").value,
    });
  } catch (ex) {
    $("#run-progress").style.width = "0%";
    $("#run-log").textContent = ex.message;
    alert(ex.message);
  }
});

function fmtScore(val) {
  const num = Math.round(Number(val || 0) * 100) / 100;
  return toFa(num);
}

function getAllRewardPerPhoto() {
  const input = $("#all-reward-per-photo");
  if (!input) return null;
  const raw = toEn(input.value).trim();
  if (raw === "") return null;
  const num = Number(raw);
  if (!Number.isFinite(num) || num < 0) return null;
  return num;
}

function computeAllRunScoring(rows) {
  const list = rows || [];
  const validRows = list.filter((r) => Number(r.scored || 0) > 0 && r.correct != null);
  const minCorrect = validRows.length
    ? Math.min(...validRows.map((r) => Number(r.correct || 0)))
    : null;
  const reward = getAllRewardPerPhoto();
  const groupMap = new Map((state.compGroups || []).map((g) => [g.id, g]));
  let totalPending = 0;
  let pendingCount = 0;

  const computed = list.map((r) => {
    const scored = Number(r.scored || 0);
    const hasScore = scored > 0 && r.correct != null && minCorrect != null;
    const extra = hasScore ? Math.max(0, Number(r.correct) - minCorrect) : null;
    const earned = hasScore && reward != null ? Math.round(extra * reward * 100) / 100 : null;
    const alreadyAwarded = r.awarded_score != null;
    if (hasScore && !alreadyAwarded) {
      pendingCount += 1;
      if (earned != null) totalPending += earned;
    }
    const g = groupMap.get(r.group_id);
    const cashBefore = g ? Number(g.cash || 0) : null;
    const cashAfter = cashBefore != null && earned != null ? cashBefore + earned : null;
    return {
      row: r,
      hasScore,
      extra,
      earned,
      alreadyAwarded,
      cashBefore,
      cashAfter,
    };
  });

  return {
    minCorrect,
    reward,
    validCount: validRows.length,
    pendingCount,
    totalPending: Math.round(totalPending * 100) / 100,
    computed,
  };
}

// ---------------- تست همه تیم‌ها و نمودار ----------------
function renderAllChart(rows, metaText = "") {
  const el = $("#all-chart");
  const meta = $("#all-chart-meta");
  if (!el) return;
  if (meta) meta.textContent = metaText;
  if (!rows || !rows.length) {
    el.innerHTML = `<p class="summary">هنوز نتیجهٔ تستی برای رسم نمودار ثبت نشده است.</p>`;
    return;
  }

  const barW = 46;
  const gap = 16;
  const padL = 44;
  const padR = 20;
  const padT = 28;
  const padB = 64;
  const plotH = 220;
  const width = Math.max(520, padL + padR + rows.length * (barW + gap));
  const height = padT + plotH + padB;

  const grid = [0, 25, 50, 75, 100].map((pct) => {
    const y = padT + plotH - (pct / 100) * plotH;
    return `<line x1="${padL}" y1="${y}" x2="${width - padR}" y2="${y}" stroke="var(--border)" stroke-dasharray="${pct === 0 ? "0" : "4 4"}" />
      <text x="${padL - 8}" y="${y + 4}" text-anchor="end" font-size="11" fill="var(--dim)">${toFa(pct)}٪</text>`;
  }).join("");

  const classes = state.comp?.classes || ["دسته ۱", "دسته ۲", "دسته ۳"];
  const showPerClass = Boolean(state.comp?.settings?.show_per_class_correct);
  const bars = rows.map((r, idx) => {
    const pct = r.accuracy == null ? 0 : Math.round(r.accuracy * 1000) / 10;
    const h = Math.max(2, (pct / 100) * plotH);
    const x = padL + idx * (barW + gap) + gap / 2;
    const y = padT + plotH - h;
    const color = pct >= 75 ? "var(--accent)" : pct >= 50 ? "var(--amber)" : "var(--red)";
    const photosLabel = r.photos_total == null ? "" : `${toFa(r.photos_total)} عکس`;
    const cpcTip = showPerClass && Array.isArray(r.correct_per_class)
      ? " | درست هر دسته: " + r.correct_per_class.map((c, i) => {
          const name = classes[i] || `دسته ${i + 1}`;
          const tot = Array.isArray(r.scored_per_class) && r.scored_per_class[i] != null ? `/${r.scored_per_class[i]}` : "";
          return `${name}: ${c}${tot}`;
        }).join("، ")
      : "";
    const tip = `${r.group_id} | دقت: ${pct}% (${r.correct ?? "?"}/${r.scored ?? "?"}) | عکس‌ها: ${r.photos_total ?? "?"}${cpcTip}`;
    return `<g class="chart-bar">
      <title>${escapeHtml(tip)}</title>
      <rect x="${x}" y="${y}" width="${barW}" height="${h}" rx="6" fill="${color}" />
      <text x="${x + barW / 2}" y="${y - 6}" text-anchor="middle" font-size="11" font-weight="700" fill="var(--text)">${toFa(Math.round(pct))}٪</text>
      <text x="${x + barW / 2}" y="${padT + plotH + 16}" text-anchor="middle" font-size="11" font-weight="700" fill="var(--text)">${escapeHtml(r.group_id)}</text>
      <text x="${x + barW / 2}" y="${padT + plotH + 32}" text-anchor="middle" font-size="10" fill="var(--dim)">${photosLabel}</text>
    </g>`;
  }).join("");

  el.innerHTML = `<svg class="chart-svg" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" role="img" aria-label="نمودار دقت تست تیم‌ها">${grid}${bars}</svg>`;
}

function renderAllScorePreviewTable() {
  const tbl = $("#all-score-table");
  if (!tbl) return;
  const scoring = computeAllRunScoring(state.allRunRows);
  const { minCorrect, reward, computed, pendingCount } = scoring;

  tbl.innerHTML = `
    <thead><tr>
      <th>انتخاب</th>
      <th>تیم</th>
      <th>درست تست</th>
      <th>کف (حداقل)</th>
      <th>درست اضافه</th>
      <th>امتیاز گرفته شده (بلوط)</th>
      <th>موجودی فعلی</th>
      <th>موجودی جدید</th>
      <th>وضعیت</th>
    </tr></thead>
    <tbody>${computed.map((item) => {
      const r = item.row;
      const disabled = !item.hasScore || item.alreadyAwarded || state.allRunInProgress;
      const checked = item.hasScore && !item.alreadyAwarded ? "checked" : "";
      const statusBadge = !item.hasScore
        ? `<span class="badge">بدون تست معتبر</span>`
        : item.alreadyAwarded
          ? `<span class="badge free">ثبت‌شده (+${fmtScore(r.awarded_score)})</span>`
          : `<span class="badge info">آماده ثبت</span>`;
      const earnedText = item.earned == null
        ? "—"
        : item.earned > 0
          ? `<span class="delta-pos">+${fmtScore(item.earned)}</span>`
          : fmtScore(0);
      return `<tr>
        <td><input type="checkbox" class="all-score-chk" data-group="${escapeHtml(r.group_id)}" ${checked} ${disabled ? "disabled" : ""} /></td>
        <td><b>${escapeHtml(r.group_id)}</b></td>
        <td>${item.hasScore ? `${toFa(r.correct)} / ${toFa(r.scored)}` : "—"}</td>
        <td>${minCorrect == null ? "—" : toFa(minCorrect)}</td>
        <td>${item.extra == null ? "—" : (item.extra > 0 ? `+${toFa(item.extra)}` : toFa(0))}</td>
        <td><b>${earnedText}</b></td>
        <td>${item.cashBefore == null ? "—" : fmtScore(item.cashBefore)}</td>
        <td>${item.cashAfter == null ? "—" : `<b>${fmtScore(item.cashAfter)}</b>`}</td>
        <td>${statusBadge}</td>
      </tr>`;
    }).join("") || `<tr><td colspan="9">هنوز نتیجه‌ای برای محاسبه امتیاز وجود ندارد.</td></tr>`}</tbody>`;

  const confirmBtn = $("#all-confirm-award-btn");
  if (confirmBtn) {
    confirmBtn.disabled = state.allRunInProgress || pendingCount === 0 || reward == null;
  }
}

function renderAllTable(rows) {
  state.allRunRows = rows || [];
  const tbl = $("#all-table");
  if (!tbl) return;
  const classes = state.comp?.classes || ["دسته ۱", "دسته ۲", "دسته ۳"];
  const showPerClass = Boolean(state.comp?.settings?.show_per_class_correct);
  const showPerClassPhotos = Boolean(state.comp?.settings?.show_per_class_photos);
  const perClassPhotoHeader = showPerClassPhotos ? `<th>عکس هر دسته</th>` : "";
  const clsHeaders = showPerClass
    ? classes.map((c, i) => `<th>درست ${escapeHtml(c || `دسته ${i + 1}`)}</th>`).join("")
    : "";
  const colSpan = 7 + (showPerClassPhotos ? 1 : 0) + (showPerClass ? classes.length : 0);
  const scoring = computeAllRunScoring(state.allRunRows);

  if ($("#all-floor-info")) {
    if (scoring.minCorrect == null) {
      $("#all-floor-info").textContent = "هنوز نتیجهٔ تستی برای محاسبه امتیاز وجود ندارد.";
    } else {
      const rewardTxt = scoring.reward == null
        ? " · مقدار پاداش را وارد کن"
        : ` · مجموع قابل ثبت: ${fmtScore(scoring.totalPending)} بلوط`;
      $("#all-floor-info").textContent =
        `کف (کمترین درست بین ${toFa(scoring.validCount)} تیم): ${toFa(scoring.minCorrect)} عکس${rewardTxt}`;
    }
  }

  const awardBtn = $("#all-award-btn");
  if (awardBtn) {
    awardBtn.disabled = state.allRunInProgress || scoring.validCount === 0;
  }
  const previewBtn = $("#all-preview-score-btn");
  if (previewBtn) {
    previewBtn.disabled = scoring.validCount === 0;
  }

  tbl.innerHTML = `
    <thead><tr><th>تیم</th><th>تعداد عکس</th>${perClassPhotoHeader}<th>مدل</th><th>دقت آموزش</th>${clsHeaders}<th>درست / کل تست</th><th>دقت تست</th><th>امتیاز گرفته شده</th></tr></thead>
    <tbody>${scoring.computed.map((item) => {
      const r = item.row;
      const pct = r.accuracy == null ? "—" : `${toFa(Math.round(r.accuracy * 1000) / 10)}٪`;
      const perCls = Array.isArray(r.per_class) ? r.per_class.map((c) => toFa(c)).join(" / ") : "—";
      const perClassPhotoCell = showPerClassPhotos ? `<td>${perCls}</td>` : "";
      const trainAcc = r.train_acc == null ? "—" : `${toFa(Math.round(r.train_acc * 100))}٪`;
      const score = r.scored ? `${toFa(r.correct || 0)} / ${toFa(r.scored)}` : "—";
      const cpc = Array.isArray(r.correct_per_class) ? r.correct_per_class : null;
      const spc = Array.isArray(r.scored_per_class) ? r.scored_per_class : null;
      const clsCells = showPerClass
        ? classes.map((_, i) => {
            if (!cpc || cpc[i] == null) return `<td>—</td>`;
            const cVal = toFa(cpc[i]);
            const sVal = spc && spc[i] ? ` / ${toFa(spc[i])}` : "";
            return `<td>${cVal}${sVal}</td>`;
          }).join("")
        : "";
      let earnedCell = "—";
      if (item.earned != null) {
        const extraHint = item.extra > 0 ? ` <span class="summary" style="font-size:12px">(+${toFa(item.extra)})</span>` : "";
        const valHtml = item.earned > 0
          ? `<b class="delta-pos">+${fmtScore(item.earned)}</b>${extraHint}`
          : `<b>${fmtScore(0)}</b>`;
        const awardedBadge = item.alreadyAwarded
          ? ` <span class="badge free">ثبت‌شده (${fmtScore(r.awarded_score)})</span>`
          : "";
        earnedCell = `${valHtml}${awardedBadge}`;
      } else if (item.alreadyAwarded) {
        earnedCell = `<span class="badge free">ثبت‌شده (${fmtScore(r.awarded_score)})</span>`;
      }
      return `<tr>
        <td><b>${escapeHtml(r.group_id)}</b></td>
        <td>${r.photos_total == null ? "—" : toFa(r.photos_total)}</td>
        ${perClassPhotoCell}
        <td>${escapeHtml(r.arch_label || r.arch || "—")}</td>
        <td>${trainAcc}</td>
        ${clsCells}
        <td>${score}</td>
        <td><b>${pct}</b></td>
        <td>${earnedCell}</td>
      </tr>`;
    }).join("") || `<tr><td colspan="${colSpan}">هنوز تستی برای نمایش وجود ندارد.</td></tr>`}</tbody>`;

  renderAllScorePreviewTable();
}

async function loadAllRunChart() {
  try {
    const st = await api("/api/competition/run-all/status");
    if (st && st.running) {
      state.allRunInProgress = true;
      const pct = st.total ? (st.completed / st.total) * 100 : 5;
      $("#all-progress").style.width = `${Math.max(0, Math.min(100, pct))}%`;
      $("#all-log").textContent = st.message || "";
      if ((st.results || []).length) {
        renderAllChart(st.results, `${toFa(st.completed)} از ${toFa(st.total)} تیم`);
        renderAllTable(st.results);
      }
      monitorRunAll();
      return;
    }
    state.allRunInProgress = false;
    if (st && (st.results || []).length) {
      renderAllChart(st.results, `${toFa(st.results.length)} تیم تست‌شده (${escapeHtml(st.arch || "")})`);
      renderAllTable(st.results);
      if (st.message) $("#all-log").textContent = st.message;
      $("#run-all-btn").disabled = false;
      $("#run-all-cancel-btn").disabled = true;
      return;
    }
  } catch (_) {}
  state.allRunInProgress = false;
  const fallback = (state.compGroups || [])
    .filter((g) => g.best_accuracy != null)
    .map((g) => {
      const perClass = [0, 0, 0];
      for (const h of g.holdings || []) {
        if (h.class_index >= 0 && h.class_index < 3) {
          perClass[h.class_index] += Number(h.quantity || 0);
        }
      }
      return {
        run_id: g.best_run_id,
        group_id: g.id,
        photos_total: g.holdings_count,
        per_class: perClass,
        correct: g.best_correct,
        scored: g.best_scored,
        correct_per_class: g.best_correct_per_class,
        scored_per_class: g.best_scored_per_class,
        accuracy: g.best_accuracy,
        awarded_score: g.best_awarded_score,
        arch_label: "آخرین تست ثبت‌شده",
      };
    });
  renderAllChart(fallback, fallback.length ? `${toFa(fallback.length)} تیم دارای سابقهٔ تست` : "");
  renderAllTable(fallback);
}

$("#all-epochs").addEventListener("input", (e) => { $("#all-epochs-val").textContent = toFa(e.target.value); });

async function submitAwardTestScores() {
  const err = $("#all-award-error");
  const msg = $("#all-award-msg");
  if (err) err.hidden = true;
  if (msg) msg.textContent = "";

  if (state.allRunInProgress) {
    if (err) {
      err.hidden = false;
      err.textContent = "تست همه تیم‌ها هنوز در حال اجراست؛ پس از پایان امتیاز را ثبت کن.";
    }
    return;
  }

  const reward = getAllRewardPerPhoto();
  if (reward == null) {
    if (err) {
      err.hidden = false;
      err.textContent = "مقدار پاداش معتبر (۰ یا بیشتر) به ازای هر عکس درست بیشتر وارد کن.";
    }
    $("#all-reward-per-photo")?.focus();
    return;
  }

  const scoring = computeAllRunScoring(state.allRunRows);
  const chkMap = new Map();
  document.querySelectorAll("#all-score-table .all-score-chk").forEach((chk) => {
    chkMap.set(chk.dataset.group, chk.checked);
  });

  const payloadItems = [];
  let selectedCount = 0;
  let selectedTotal = 0;
  for (const item of scoring.computed) {
    if (!item.hasScore) continue;
    const r = item.row;
    const isChecked = chkMap.has(r.group_id) ? chkMap.get(r.group_id) : !item.alreadyAwarded;
    const include = Boolean(isChecked) && !item.alreadyAwarded;
    if (include) {
      selectedCount += 1;
      selectedTotal += Number(item.earned || 0);
    }
    payloadItems.push({
      group_id: r.group_id,
      run_id: r.run_id ?? null,
      correct: Number(r.correct || 0),
      scored: Number(r.scored || 0),
      include,
    });
  }

  if (selectedCount === 0) {
    if (err) {
      err.hidden = false;
      err.textContent = "هیچ تیمی برای ثبت امتیاز انتخاب نشده (یا امتیاز همه تیم‌های این دور قبلاً ثبت شده است).";
    }
    return;
  }

  selectedTotal = Math.round(selectedTotal * 100) / 100;
  const ok = confirm(
    `آیا مطمئن هستید امتیاز تست برای ${toFa(selectedCount)} تیم (کف ${toFa(scoring.minCorrect)} درست · مجموع ${fmtScore(selectedTotal)} بلوط) تایید و به موجودی تیم‌ها اضافه شود؟`
  );
  if (!ok) return;

  const confirmBtn = $("#all-confirm-award-btn");
  const awardBtn = $("#all-award-btn");
  if (confirmBtn) confirmBtn.disabled = true;
  if (awardBtn) awardBtn.disabled = true;

  try {
    const res = await api("/api/competition/award-test-scores", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        reward_per_photo: reward,
        items: payloadItems,
      }),
    });
    if (msg) {
      msg.textContent =
        `امتیاز تست برای ${toFa((res.awarded || []).length)} تیم ثبت شد (کف: ${toFa(res.min_correct)} درست · پاداش هر عکس: ${fmtScore(res.reward_per_photo)} · مجموع اضافه‌شده: ${fmtScore(res.total_awarded)} بلوط).`;
    }
    await loadCompetition();
  } catch (ex) {
    if (err) {
      err.hidden = false;
      err.textContent = ex.message;
    }
  } finally {
    if (confirmBtn) confirmBtn.disabled = false;
    if (awardBtn) awardBtn.disabled = false;
  }
}

if ($("#all-reward-per-photo")) {
  $("#all-reward-per-photo").addEventListener("input", () => {
    renderAllTable(state.allRunRows);
  });
}

if ($("#all-preview-score-btn")) {
  $("#all-preview-score-btn").addEventListener("click", () => {
    const wrap = $("#all-score-preview-wrap");
    if (!wrap) return;
    wrap.hidden = !wrap.hidden;
    if (!wrap.hidden) {
      renderAllScorePreviewTable();
      wrap.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  });
}

if ($("#all-cancel-preview-btn")) {
  $("#all-cancel-preview-btn").addEventListener("click", () => {
    const wrap = $("#all-score-preview-wrap");
    if (wrap) wrap.hidden = true;
  });
}

if ($("#all-award-btn")) {
  $("#all-award-btn").addEventListener("click", () => {
    const wrap = $("#all-score-preview-wrap");
    if (wrap && wrap.hidden) {
      wrap.hidden = false;
      renderAllScorePreviewTable();
      wrap.scrollIntoView({ behavior: "smooth", block: "nearest" });
      if ($("#all-award-msg")) {
        $("#all-award-msg").textContent = "جدول زیر را بررسی کرده و برای ثبت نهایی روی «تایید و ثبت نهایی امتیازها» کلیک کن.";
      }
      return;
    }
    submitAwardTestScores();
  });
}

if ($("#all-confirm-award-btn")) {
  $("#all-confirm-award-btn").addEventListener("click", submitAwardTestScores);
}

async function monitorRunAll() {
  if (state.activeRunAllPoll) return;
  state.activeRunAllPoll = true;
  state.allRunInProgress = true;
  const btn = $("#run-all-btn");
  const cancelBtn = $("#run-all-cancel-btn");
  btn.disabled = true;
  const setProgress = (pct, msg) => {
    $("#all-progress").style.width = `${Math.max(0, Math.min(100, pct))}%`;
    $("#all-log").textContent = msg;
  };
  try {
    let st = await api("/api/competition/run-all/status");
    cancelBtn.disabled = !st.running || Boolean(st.cancel);
    for (let i = 0; i < 2400; i++) {
      const pct = st.total ? (st.completed / st.total) * 100 : 5;
      setProgress(pct, st.message || "");
      cancelBtn.disabled = !st.running || Boolean(st.cancel);
      if ((st.results || []).length) {
        renderAllChart(st.results, `${toFa(st.completed)} از ${toFa(st.total)} تیم`);
        renderAllTable(st.results);
      }
      if (!st.running) break;
      await new Promise((r) => setTimeout(r, 1200));
      st = await api("/api/competition/run-all/status");
    }
    state.allRunInProgress = false;
    if (!st || st.error) throw new Error(st?.error || "اجرای تست همه تیم‌ها کامل نشد.");
    if (st.cancelled) {
      setProgress(st.total ? (st.completed / st.total) * 100 : 0, st.message || "اجرا لغو شد.");
      $("#all-summary").textContent = st.message || "اجرا لغو شد.";
      state.activeRunAllPoll = false;
      await loadCompetition();
      renderAllChart(st.results || [], `${toFa((st.results || []).length)} تیم انجام‌شده قبل از لغو`);
      renderAllTable(st.results || []);
      return;
    }
    setProgress(100, st.message || "تمام شد.");
    const skippedCount = (st.skipped || []).length;
    const avgAcc = (st.results || []).length
      ? Math.round((st.results.reduce((s, r) => s + (r.accuracy || 0), 0) / st.results.length) * 1000) / 10
      : 0;
    $("#all-summary").textContent =
      `${toFa((st.results || []).length)} تیم با موفقیت تست شد · میانگین دقت: ${toFa(avgAcc)}٪` +
      (skippedCount ? ` · ${toFa(skippedCount)} تیم بدون عکس کافی رد شدند.` : "");
    state.activeRunAllPoll = false;
    await loadCompetition();
    renderAllChart(st.results || [], `${toFa((st.results || []).length)} تیم تست‌شده`);
    renderAllTable(st.results || []);
  } catch (ex) {
    setProgress(0, ex.message);
    alert(ex.message);
  } finally {
    state.allRunInProgress = false;
    state.activeRunAllPoll = false;
    btn.disabled = false;
    cancelBtn.disabled = true;
  }
}

$("#run-all-cancel-btn").addEventListener("click", async () => {
  const cancelBtn = $("#run-all-cancel-btn");
  cancelBtn.disabled = true;
  try {
    const st = await api("/api/competition/run-all/cancel", { method: "POST" });
    $("#all-log").textContent = st.message || "در حال لغو...";
    if (st.running && !state.activeRunAllPoll) {
      monitorRunAll();
    }
  } catch (ex) {
    cancelBtn.disabled = false;
    alert(ex.message);
  }
});

$("#run-all-btn").addEventListener("click", async () => {
  if (state.activeRunAllPoll) return;
  $("#all-summary").textContent = "";
  $("#all-progress").style.width = "5%";
  $("#all-log").textContent = "در حال شروع...";
  try {
    const body = new FormData();
    body.append("arch", $("#all-arch").value);
    body.append("epochs", $("#all-epochs").value);
    body.append("batch_size", "8");
    body.append("test_set", $("#all-testset").value);
    body.append("prefix", $("#all-prefix").value.trim());
    await api("/api/competition/run-all", { method: "POST", body });
    await monitorRunAll();
  } catch (ex) {
    $("#all-progress").style.width = "0%";
    $("#all-log").textContent = ex.message;
    alert(ex.message);
  }
});

// ---------------- خرید سوال و نمره‌دهی مصحح ----------------
async function loadGroupQuestions() {
  const sel = $("#q-group");
  if (!sel || !sel.value) return;
  try {
    const data = await api(`/api/competition/groups/${encodeURIComponent(sel.value)}/questions`);
    const maxQ = data.max_active_questions ?? 3;
    const active = data.active || [];
    const submitted = data.submitted || [];
    const pending = data.pending || [...active, ...submitted];
    const graded = data.graded || [];
    const rate = data.sellback_rate ?? 0.8;

    if ($("#q-team-status")) {
      const fullBadge = active.length >= maxQ ? " (سقف پر شده)" : "";
      const subText = submitted.length ? ` · تحویل‌شده (در انتظار نمره): ${toFa(submitted.length)}` : "";
      $("#q-team-status").textContent =
        `تیم ${data.group} · موجودی: ${toFa(Math.round(data.cash))} · سوال فعال: ${toFa(active.length)} از ${toFa(maxQ)}${subText}${fullBadge} · مجموع نمره سوال‌ها: ${toFa(Math.round(data.total_score * 10) / 10)}`;
    }
    if ($("#q-active-summary")) {
      if (pending.length) {
        const subNote = submitted.length ? ` · ${toFa(submitted.length)} تحویل‌شده در انتظار نمره` : "";
        $("#q-active-summary").textContent =
          `سوال فعال: ${toFa(active.length)} از ${toFa(maxQ)}${subNote}`;
      } else {
        $("#q-active-summary").textContent =
          `این تیم الان سوال فعالی ندارد (ظرفیت: ${toFa(maxQ)} سوال همزمان).`;
      }
    }
    if ($("#q-active-list")) {
      $("#q-active-list").innerHTML = pending.map((q) => {
        const isSub = q.status === "submitted";
        const refund = Math.round(q.bought_price * rate * 10) / 10;
        const badge = isSub
          ? `<span class="badge info">تحویل داده شده · جزو فعال نیست</span>`
          : `<span class="badge free">فعال · قیمت خرید: ${toFa(Math.round(q.bought_price))}</span>`;
        const subMeta = q.submitted_at ? ` · زمان تحویل: ${fmtLocal(q.submitted_at)}` : "";
        const sellBtnHtml = isSub
          ? ""
          : `<button class="ghost-btn danger q-sell-btn" type="button" data-qid="${q.id}">فروش و حذف (+${toFa(refund)})</button>`;
        return `<div class="q-item${isSub ? " is-submitted" : ""}" data-qid="${q.id}">
          <div class="q-item-head">
            <b>سوال #${toFa(q.question_number)}</b>
            ${badge}
          </div>
          <div class="q-item-meta">زمان خرید: ${fmtLocal(q.bought_at)}${subMeta}</div>
          <label class="q-submitted-toggle">
            <input class="q-submitted-chk" type="checkbox" data-qid="${q.id}" ${isSub ? "checked" : ""} />
            <span>تحویل داده شده (جزو فعال حساب نشود)</span>
          </label>
          <div class="q-item-actions">
            <input class="q-score-input" type="number" min="0" step="0.5" placeholder="نمره مصحح" />
            <button class="primary q-grade-btn" type="button" data-qid="${q.id}">ثبت نمره</button>
            ${sellBtnHtml}
          </div>
        </div>`;
      }).join("") || "";
    }
    if ($("#q-history-table")) {
      $("#q-history-table").innerHTML = `
        <thead><tr><th>شماره سوال</th><th>وضعیت</th><th>قیمت خرید</th><th>نمره مصحح</th><th>زمان خرید</th><th>زمان تحویل</th><th>زمان نمره‌دهی</th></tr></thead>
        <tbody>${[...pending, ...graded].map((q) => {
          const badge = q.status === "active"
            ? `<span class="badge free">فعال</span>`
            : q.status === "submitted"
              ? `<span class="badge info">تحویل داده شده</span>`
              : `<span class="badge">نمره‌داده‌شده</span>`;
          return `<tr>
            <td>#${toFa(q.question_number)}</td>
            <td>${badge}</td>
            <td>${toFa(Math.round(q.bought_price))}</td>
            <td>${q.score == null ? "—" : `<b>${toFa(q.score)}</b>`}</td>
            <td>${fmtLocal(q.bought_at)}</td>
            <td>${q.submitted_at ? fmtLocal(q.submitted_at) : "—"}</td>
            <td>${q.graded_at ? fmtLocal(q.graded_at) : "—"}</td>
          </tr>`;
        }).join("") || `<tr><td colspan="7">این تیم هنوز سوالی نخریده است.</td></tr>`}</tbody>`;
    }
  } catch (ex) {
    if ($("#q-active-summary")) $("#q-active-summary").textContent = ex.message;
  }
}

if ($("#q-group")) {
  $("#q-group").addEventListener("change", () => {
    if ($("#q-error")) $("#q-error").hidden = true;
    if ($("#q-msg")) $("#q-msg").textContent = "";
    loadGroupQuestions();
  });
}

if ($("#q-buy-btn")) {
  $("#q-buy-btn").addEventListener("click", async () => {
    const err = $("#q-error");
    err.hidden = true;
    $("#q-msg").textContent = "";
    const body = new FormData();
    body.append("group_id", $("#q-group").value);
    body.append("numbers", $("#q-numbers").value);
    if ($("#q-price").value) body.append("price", $("#q-price").value);
    try {
      const data = await api("/api/competition/questions/buy", { method: "POST", body });
      const numsText = (data.bought || []).map((q) => `#${toFa(q.question_number)}`).join("، ");
      $("#q-msg").textContent =
        `${toFa(data.bought.length)} سوال خریداری شد (${numsText}) · مجموع ${toFa(Math.round(data.total))} · موجودی بعد ${toFa(Math.round(data.cash_after))}`;
      $("#q-numbers").value = "";
      await loadCompetition();
    } catch (ex) {
      err.hidden = false;
      err.textContent = ex.message;
    }
  });
}

if ($("#q-active-list")) {
  $("#q-active-list").addEventListener("change", async (e) => {
    const chk = e.target.closest(".q-submitted-chk");
    if (!chk) return;
    const err = $("#q-error");
    err.hidden = true;
    const submitted = chk.checked;
    chk.disabled = true;
    try {
      const body = new FormData();
      body.append("submitted", submitted ? "true" : "false");
      const data = await api(`/api/competition/questions/${chk.dataset.qid}/submitted`, {
        method: "POST",
        body,
      });
      $("#q-msg").textContent = data.submitted
        ? `سوال #${toFa(data.question_number)} تحویل داده شد و از سقف سوال‌های فعال کم شد (فعال فعلی: ${toFa(data.active_count)}).`
        : `تیک تحویل سوال #${toFa(data.question_number)} برداشته شد و دوباره فعال شد (فعال فعلی: ${toFa(data.active_count)}).`;
      await loadCompetition();
    } catch (ex) {
      chk.checked = !submitted;
      err.hidden = false;
      err.textContent = ex.message;
    } finally {
      chk.disabled = false;
    }
  });

  $("#q-active-list").addEventListener("click", async (e) => {
    const gradeBtn = e.target.closest(".q-grade-btn");
    const sellBtn = e.target.closest(".q-sell-btn");
    const err = $("#q-error");
    err.hidden = true;
    if (gradeBtn) {
      const card = gradeBtn.closest(".q-item");
      const scoreInput = card?.querySelector(".q-score-input");
      const rawScore = toEn(scoreInput?.value ?? "").trim();
      if (rawScore === "" || Number(rawScore) < 0 || Number.isNaN(Number(rawScore))) {
        err.hidden = false;
        err.textContent = "نمره معتبر (۰ یا بیشتر) وارد کن.";
        return;
      }
      gradeBtn.disabled = true;
      try {
        const body = new FormData();
        body.append("score", rawScore);
        const data = await api(`/api/competition/questions/${gradeBtn.dataset.qid}/grade`, { method: "POST", body });
        $("#q-msg").textContent =
          `سوال #${toFa(data.question_number)} با نمره ${toFa(data.score)} ثبت شد · موجودی بعد ${toFa(Math.round(data.cash_after))}`;
        await loadCompetition();
      } catch (ex) {
        err.hidden = false;
        err.textContent = ex.message;
      } finally {
        gradeBtn.disabled = false;
      }
      return;
    }
    if (sellBtn) {
      sellBtn.disabled = true;
      try {
        const data = await api(`/api/competition/questions/${sellBtn.dataset.qid}/sell`, { method: "POST" });
        $("#q-msg").textContent =
          `سوال #${toFa(data.question_number)} فروخته و حذف شد · بازگشت ${toFa(Math.round(data.refund * 10) / 10)} · موجودی بعد ${toFa(Math.round(data.cash_after))}`;
        await loadCompetition();
      } catch (ex) {
        err.hidden = false;
        err.textContent = ex.message;
      } finally {
        sellBtn.disabled = false;
      }
    }
  });
}

// ---------------- امتیاز دستی (افزایش / کاهش) ----------------
function updateManualScoreTeamStatus() {
  const sel = $("#ms-group");
  const statusEl = $("#ms-team-status");
  if (!sel || !statusEl) return;
  const gid = sel.value;
  const g = (state.compGroups || []).find((item) => item.id === gid);
  if (!g) {
    statusEl.textContent = "تیمی انتخاب نشده است.";
    return;
  }
  statusEl.textContent =
    `تیم ${g.id} · موجودی نقد فعلی: ${toFa(Math.round(g.cash))} · ارزش عکس‌ها: ${toFa(Math.round(g.holdings_value))} · ارزش خالص: ${toFa(Math.round(g.net_worth))}`;
}

async function loadManualScores() {
  const tbl = $("#ms-history-table");
  if (!tbl) return;
  const filterMode = $("#ms-history-filter")?.value || "all";
  const gid = $("#ms-group")?.value || "";
  const url = filterMode === "selected" && gid
    ? `/api/competition/manual-scores?group_id=${encodeURIComponent(gid)}`
    : "/api/competition/manual-scores";
  try {
    const data = await api(url);
    const items = data.items || [];
    tbl.innerHTML = `
      <thead><tr><th>تیم</th><th>نوع</th><th>تغییر امتیاز</th><th>موجودی بعد</th><th>توضیحات</th><th>زمان</th></tr></thead>
      <tbody>${items.map((item) => {
        const isAdd = item.type === "manual_add";
        const amount = Math.round(Number(item.amount || 0) * 10) / 10;
        const deltaText = `${isAdd ? "+" : "-"}${toFa(amount)}`;
        const badge = isAdd
          ? `<span class="badge free">افزایش امتیاز</span>`
          : `<span class="badge sold">کاهش امتیاز</span>`;
        return `<tr>
          <td><b>${escapeHtml(item.group_id)}</b></td>
          <td>${badge}</td>
          <td><span class="${isAdd ? "delta-pos" : "delta-neg"}">${deltaText}</span></td>
          <td>${toFa(Math.round(item.balance_after || 0))}</td>
          <td>${escapeHtml(item.note || "—")}</td>
          <td>${fmtLocal(item.created_at)}</td>
        </tr>`;
      }).join("") || `<tr><td colspan="6">هنوز امتیاز دستی ثبت نشده است.</td></tr>`}</tbody>`;
  } catch (ex) {
    tbl.innerHTML = `<tbody><tr><td colspan="6">${escapeHtml(ex.message)}</td></tr></tbody>`;
  }
}

async function submitManualScore(sign) {
  const err = $("#ms-error");
  const msg = $("#ms-msg");
  if (!err || !msg) return;
  err.hidden = true;
  msg.textContent = "";
  const gid = $("#ms-group")?.value;
  if (!gid) {
    err.hidden = false;
    err.textContent = "اول یک تیم انتخاب کن.";
    return;
  }
  const raw = toEn($("#ms-amount")?.value ?? "").trim();
  const amount = Number(raw);
  if (!raw || !Number.isFinite(amount) || amount <= 0) {
    err.hidden = false;
    err.textContent = "مقدار امتیاز معتبر (بزرگ‌تر از صفر) وارد کن.";
    return;
  }
  const delta = sign * amount;
  const note = ($("#ms-note")?.value ?? "").trim();
  const addBtn = $("#ms-add-btn");
  const subBtn = $("#ms-sub-btn");
  if (addBtn) addBtn.disabled = true;
  if (subBtn) subBtn.disabled = true;
  try {
    const body = new FormData();
    body.append("group_id", gid);
    body.append("delta", String(delta));
    body.append("note", note);
    const data = await api("/api/competition/manual-score", { method: "POST", body });
    const roundedAmt = Math.round(Number(data.amount || 0) * 10) / 10;
    const actionLabel = data.delta > 0 ? `+${toFa(roundedAmt)} افزایش` : `-${toFa(roundedAmt)} کاهش`;
    msg.textContent =
      `برای تیم ${data.group} مقدار ${actionLabel} ثبت شد (${toFa(Math.round(data.cash_before))} ← ${toFa(Math.round(data.cash_after))}).`;
    if ($("#ms-amount")) $("#ms-amount").value = "";
    if ($("#ms-note")) $("#ms-note").value = "";
    await loadCompetition();
  } catch (ex) {
    err.hidden = false;
    err.textContent = ex.message;
  } finally {
    if (addBtn) addBtn.disabled = false;
    if (subBtn) subBtn.disabled = false;
  }
}

if ($("#ms-group")) {
  $("#ms-group").addEventListener("change", () => {
    if ($("#ms-error")) $("#ms-error").hidden = true;
    if ($("#ms-msg")) $("#ms-msg").textContent = "";
    updateManualScoreTeamStatus();
    if ($("#ms-history-filter")?.value === "selected") {
      loadManualScores();
    }
  });
}

if ($("#ms-history-filter")) {
  $("#ms-history-filter").addEventListener("change", loadManualScores);
}

document.querySelectorAll(".ms-chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    if ($("#ms-amount")) {
      $("#ms-amount").value = chip.dataset.amount || "";
      $("#ms-amount").focus();
    }
  });
});

if ($("#ms-add-btn")) {
  $("#ms-add-btn").addEventListener("click", () => submitManualScore(1));
}
if ($("#ms-sub-btn")) {
  $("#ms-sub-btn").addEventListener("click", () => submitManualScore(-1));
}
