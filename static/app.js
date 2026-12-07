const byId = id => document.getElementById(id);
const createForm = byId("create");
const campaign = byId("campaign");
const streams = byId("streams");
let catalog;
let busy = false;

async function request(path, method = "GET", body) {
  const response = await fetch("/api" + path, {
    method,
    ...(body === undefined ? {} : {
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(body)
    })
  });
  const text = await response.text();
  let data = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = {};
  }
  if (!response.ok) {
    const message = Array.isArray(data.detail)
      ? data.detail.map(item => item.loc.slice(1).join(".") + ": " + item.msg).join(" · ")
      : data.detail;
    throw new Error(message || `Ошибка запроса (HTTP ${response.status})`);
  }
  return data;
}

function element(tag, label, className = "") {
  const node = document.createElement(tag);
  node.textContent = label;
  node.className = className;
  return node;
}

function options(select, rows, placeholder) {
  const saved = select.value;
  select.replaceChildren(new Option(placeholder, ""), ...rows.map(
    row => new Option(row.name + " · #" + row.id, row.id)
  ));
  if (rows.some(row => String(row.id) === saved)) select.value = saved;
}

async function loadCatalog() {
  catalog = await request("/options");
  byId("mode").textContent = catalog.mode === "demo" ? "Локальное демо" : "Подключён Keitaro";
  for (const [name, key] of Object.entries({
    offer_id: "offers", domain_id: "domains", group_id: "groups", traffic_source_id: "traffic_sources"
  })) options(createForm.elements[name], catalog[key], "Выберите");
  options(campaign, catalog.campaigns, "Выберите кампанию");
}

async function run(job, message = "") {
  if (busy) return;
  busy = true;
  const status = byId("status");
  status.className = "";
  status.textContent = "Выполняю запрос…";
  try {
    await job();
    status.textContent = message;
  } catch (error) {
    status.className = "error";
    status.textContent = error.message;
  } finally {
    busy = false;
  }
}

function button(label, handler, secondary = false) {
  const node = element("button", label, secondary ? "secondary" : "");
  node.type = "button";
  node.addEventListener("click", handler);
  return node;
}

async function loadStreams() {
  const selected = campaign.value;
  const data = await request("/campaigns/" + selected + "/streams");
  if (selected !== campaign.value) return;
  streams.replaceChildren(...data.map(renderStream));
  if (!data.length) streams.append(element("p", "У кампании пока нет потоков."));
}

function renderStream(stream) {
  const card = element("article", "", stream.dirty ? "dirty" : "");
  card.append(element("h3", stream.name));
  if (!stream.editable) return card;
  if (stream.conflict) card.append(element("p", "Офферы изменились в Keitaro. Отмените черновик, чтобы загрузить текущие доли."));
  else if (stream.dirty) card.append(element("p", "Есть неопубликованные изменения"));
  const edit = (action, offerId) => run(async () => {
    await request("/streams/" + stream.id + "/draft", "POST", {action, offer_id: offerId});
    await loadStreams();
  });
  const list = element("ul", "");
  for (const offer of stream.offers) {
    const row = element("li", "", offer.removed ? "removed" : "");
    const state = offer.removed ? " · архив" : (offer.state !== "active" ? " · выключен" : "");
    row.append(element("span", offer.name + " · " + offer.share + "%" + state));
    if (!offer.removed && offer.state === "active") {
      row.append(button(offer.pinned ? "Открепить долю" : "Закрепить долю",
        () => edit("pin", offer.offer_id), true));
    }
    row.append(button(offer.removed ? "Вернуть" : "Убрать из потока",
      () => edit(offer.removed ? "restore" : "remove", offer.offer_id), true));
    list.append(row);
  }
  card.append(list);
  const toolbar = element("div", "", "toolbar");
  const add = document.createElement("select");
  add.setAttribute("aria-label", "Оффер для добавления");
  const search = document.createElement("input");
  search.type = "search";
  search.placeholder = "ID или название";
  search.setAttribute("aria-label", "Поиск оффера");
  const available = catalog.offers.filter(o => !stream.offers.some(x => x.offer_id === o.id));
  const filter = () => {
    const query = search.value.trim().toLowerCase().replace(/^#/, "");
    const matches = available.filter(o => String(o.id).includes(query) ||
      o.name.toLowerCase().includes(query));
    options(add, matches, matches.length ? "Оффер" : "Нет совпадений");
  };
  search.addEventListener("input", filter);
  filter();
  toolbar.append(search, add, button("Добавить", () => {
    if (add.value) edit("add", Number(add.value));
    else add.focus();
  }, true));
  for (const [action, label] of [["publish", "Опубликовать"], ["cancel", "Отменить правки"]]) {
    const item = button(label, () => run(async () => {
      await request("/streams/" + stream.id + "/" + action, "POST", {});
      await loadStreams();
    }, action === "publish" ? "Изменения опубликованы." : "Черновик отменён."), action === "cancel");
    item.disabled = !stream.dirty || (stream.conflict && action === "publish");
    toolbar.append(item);
  }
  card.append(toolbar);
  return card;
}

createForm.addEventListener("submit", event => {
  event.preventDefault();
  run(async () => {
    const data = Object.fromEntries(new FormData(createForm));
    for (const key of Object.keys(data)) if (key.endsWith("_id")) data[key] = Number(data[key]);
    const created = await request("/campaigns", "POST", data);
    await loadCatalog();
    campaign.value = created.id;
    await loadStreams();
  }, "Кампания создана.");
});
campaign.addEventListener("change", () => streams.replaceChildren());
byId("load").addEventListener("submit", event => {
  event.preventDefault();
  run(async () => {
    await loadCatalog();
    if (campaign.value) await loadStreams();
  });
});
run(loadCatalog);
