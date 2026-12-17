const byId = (id) => document.getElementById(id);
const login = byId("login");
const loginForm = byId("login-form");
const username = byId("username");
const tokenInput = byId("token");
const board = byId("board");
const logout = byId("logout");
const orders = byId("orders");
const feedback = byId("feedback");
const dialog = byId("confirm");
const approve = byId("approve");
const refresh = byId("refresh");
const settings = byId("fee-settings");
const tabs = [...document.querySelectorAll("[data-list]")];
const money = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const dateTime = new Intl.DateTimeFormat("pt-BR", {
  day: "2-digit",
  month: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
});
const methods = { pix: "Pix", cash: "Dinheiro", credit: "Cartão de crédito", debit: "Cartão de débito" };
let csrf = "";
let idleTimer;
let list = "pending";
let revision = 0;
let lastData = "";
let action = null;
let activeRequest = null;

function errorText(id, message = "") {
  const elem = byId(id);
  elem.textContent = message;
  elem.hidden = !message;
}

function element(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

function reset() {
  revision++;
  activeRequest?.abort();
  activeRequest = null;
  clearTimeout(idleTimer);
  csrf = "";
  settings.open = false;
  tokenInput.value = "";
  action = null;
  if (dialog.open) dialog.close();
  byId("confirm-info").textContent = "";
  orders.replaceChildren();
  feedback.textContent = "";
  lastData = "";
  board.hidden = true;
  logout.hidden = true;
  login.hidden = false;
  loginForm.querySelector("button").disabled = false;
  errorText("login-error");
  tokenInput.focus();
}

function signOut() {
  if (csrf) request("logout", { method: "POST", keepalive: true }).catch(() => {});
  reset();
}

function restartIdleTimer() {
  clearTimeout(idleTimer);
  idleTimer = setTimeout(() => {
    signOut();
    errorText("login-error", "Sessão encerrada por inatividade. Entre novamente.");
  }, 15 * 60 * 1000);
}

async function request(path, options = {}) {
  const response = await fetch("/api/staff/" + path, {
    ...options,
    headers: { ...options.headers, ...(csrf && { "X-CSRF-Token": csrf }) },
    cache: "no-store",
    credentials: "same-origin",
    redirect: "error",
  });
  if (response.status === 401 || response.status === 403) {
    const message = path === "login" ? "Confira o usuário e a senha." : "Sessão encerrada. Entre novamente.";
    throw Object.assign(new Error(message), { auth: true });
  }
  if (!response.ok) {
    const message = await response.json().catch(() => ({}));
    throw new Error(message.error || "O servidor não conseguiu concluir a operação.");
  }
  return response.json();
}

function handleFee(form, path, optional = false) {
  const input = form.querySelector("input");
  const button = form.querySelector("button");
  const message = form.querySelector("small");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const value = input.value.trim();
    if ((!optional || value) && !/^\d{1,4}([,.]\d{1,2})?$/.test(value)) {
      message.textContent = "Informe um valor de 0 a 9999,99.";
      return;
    }
    const fee = value ? Math.round(Number(value.replace(",", ".")) * 100) : null;
    const session = csrf;
    button.disabled = input.disabled = true;
    message.textContent = "Salvando…";
    try {
      await request(path, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ fee }),
      });
      if (session !== csrf) return;
      message.textContent = fee === null ? "Taxa a confirmar em cada pedido." : "Taxa salva.";
      if (optional) settings.querySelector("summary").textContent =
        "Taxa de entrega · " + (fee === null ? "A confirmar" : money.format(fee / 100));
      await load(true);
    } catch (error) {
      if (session !== csrf) return;
      if (error.auth) {
        reset();
        errorText("login-error", error.message);
      } else message.textContent = error.message;
    } finally {
      button.disabled = input.disabled = false;
    }
  });
}

handleFee(settings.querySelector("form"), "delivery-fee", true);
settings.addEventListener("toggle", async () => {
  if (!settings.open || !csrf) return;
  const input = settings.querySelector("input");
  const message = settings.querySelector("small");
  input.disabled = settings.querySelector("button").disabled = true;
  message.textContent = "Consultando taxa…";
  try {
    const response = await fetch("/api/config", { cache: "no-store" });
    if (!response.ok) throw new Error();
    const { deliveryFee } = await response.json();
    input.value = deliveryFee == null ? "" : (deliveryFee / 100).toFixed(2).replace(".", ",");
    input.disabled = settings.querySelector("button").disabled = false;
    message.textContent = "";
  } catch {
    message.textContent = "Não foi possível consultar a taxa. Feche e abra de novo para tentar.";
  }
});

function addDestination(card, order) {
  const delivery = order.fulfillment === "delivery";
  const title = element("p", delivery ? "Entrega" : "Retirada no balcão");
  title.className = "destination";
  card.append(title);
  if (order.phone) {
    const phone = element("a", order.phone.replace(/^(\d{2})(\d{4,5})(\d{4})$/, "($1) $2-$3"));
    phone.href = "tel:+55" + order.phone;
    card.append(phone);
  }
  if (!delivery) return;
  if (order.address) card.append(element("p", order.address));
  if (!order.hasLocation && !order.address) {
    card.append(element("p", "Confirme o endereço com o cliente. A localização não está disponível."));
    return;
  }
  if (list !== "kitchen") {
    if (order.hasLocation) card.append(element("p", "Localização enviada pelo cliente."));
    return;
  }
  let url = "";
  if (order.location) {
    const { latitude, longitude } = order.location;
    url = "https://www.google.com/maps/search/?api=1&query=" + encodeURIComponent(latitude + "," + longitude);
    const link = element("button", "Abrir no Google Maps");
    link.type = "button";
    link.className = "secondary";
    link.addEventListener("click", () => window.open(url, "_blank", "noopener,noreferrer"));
    const line = document.createElement("p");
    line.append(link);
    card.append(line);
  }
  const text = ["Entrega #" + order.number + " · " + order.name.split(" ")[0],
    "+55" + order.phone, order.address, url].filter(Boolean).join("\n");
  const button = element("button", navigator.share ? "Compartilhar com entregador" : "Copiar dados da entrega");
  button.type = "button";
  button.className = "secondary";
  button.addEventListener("click", async () => {
    try {
      if (navigator.share) await navigator.share({ text });
      else {
        await navigator.clipboard.writeText(text);
        button.textContent = "Dados copiados";
      }
    } catch (error) {
      if (error.name === "AbortError") return;
      const field = document.createElement("textarea");
      field.readOnly = true;
      field.value = text;
      field.setAttribute("aria-label", "Dados da entrega para copiar");
      button.replaceWith(field);
      field.select();
    }
  });
  card.append(button);
}

function ask(order) {
  if (list === "pending" && order.channel !== "counter") return;
  const receiving = list === "pending";
  action = { id: order.orderId, type: receiving ? "confirm" : "collect" };
  byId("confirm-title").textContent = receiving ? "O pagamento foi recebido?" :
    order.fulfillment === "delivery" ? "O pedido foi entregue?" : "O pedido foi retirado?";
  const detail = "Pedido #" + order.number + " de " + order.name + ". ";
  byId("confirm-info").textContent =
    detail +
    (receiving
      ? "Confirme o recebimento de " +
        money.format(order.total / 100) +
        " em " +
        (methods[order.method] || order.method) +
        " para liberar o preparo."
      : "Confirme que o pedido foi entregue para removê-lo da fila da cozinha.");
  approve.textContent = receiving ? "Recebi o pagamento" : "Pedido entregue";
  approve.disabled = false;
  dialog.showModal();
}

function orderCard(order) {
  const card = document.createElement("article");
  card.className = "team-card";
  const head = document.createElement("header");
  const stamp = new Date(order.createdAt);
  const time = element("time", Number.isNaN(stamp.valueOf()) ? "" : dateTime.format(stamp));
  time.dateTime = order.createdAt;
  head.append(element("h3", "Pedido #" + order.number), time);
  card.append(head, element("p", order.name));
  addDestination(card, order);
  const items = document.createElement("ul");
  for (const item of order.items) {
    const li = element("li", item.quantity + " × " + item.name);
    if (item.note) li.append(element("small", "Observação: " + item.note));
    items.append(li);
  }
  const pendingFee = order.deliveryFee === null;
  const amount = element("p", (methods[order.method] || order.method) + (pendingFee ? " · Subtotal " : " · "));
  amount.append(element("strong", money.format(order.total / 100)));
  card.append(items, amount);
  if (pendingFee) {
    const form = document.createElement("form");
    form.className = "fee-form";
    const label = element("label", "Taxa combinada (R$)");
    const input = document.createElement("input");
    input.inputMode = "decimal";
    input.maxLength = 7;
    input.required = true;
    label.append(input);
    const save = element("button", "Definir taxa");
    save.className = "secondary";
    const message = element("small", "Combine o valor com o cliente antes de salvar. Use zero para entrega grátis.");
    message.setAttribute("role", "status");
    form.append(label, save, message);
    handleFee(form, "orders/" + encodeURIComponent(order.orderId) + "/fee");
    card.append(form);
    return card;
  }
  if (order.fulfillment === "delivery") card.append(element("small",
    order.deliveryFee ? "Inclui " + money.format(order.deliveryFee / 100) + " de entrega" : "Entrega grátis"));
  if (list === "pending" && order.channel === "online") {
    card.append(element("p", "Aguardando confirmação do " + order.provider + "."));
  }
  if (order.changeFor != null) {
    card.append(
      element(
        "p",
        "Troco para " +
          money.format(order.changeFor / 100) +
          " · devolver " +
          money.format((order.changeFor - order.total) / 100),
      ),
    );
  }
  if (list === "kitchen" || order.channel === "counter") {
    const button = element("button", list === "pending" ? "Confirmar pagamento" :
      order.fulfillment === "delivery" ? "Registrar entrega" : "Registrar retirada");
    button.className = "primary";
    button.type = "button";
    button.addEventListener("click", () => ask(order));
    card.append(button);
  }
  return card;
}

async function load(manual = false) {
  if (!csrf) return;
  if (manual) restartIdleTimer();
  activeRequest?.abort();
  const controller = new AbortController();
  activeRequest = controller;
  const current = ++revision;
  if (manual) feedback.textContent = "Atualizando…";
  try {
    const { orders: rows, sandbox } = await request(list, {
      signal: controller.signal,
      headers: manual ? {} : { "X-Emilio-Poll": "1" },
    });
    if (current !== revision) return;
    login.hidden = true;
    logout.hidden = false;
    board.hidden = false;
    tokenInput.value = "";
    errorText("board-error");
    // Somente o estado da fila pode mudar enquanto um pedido permanece nela.
    const data = list + JSON.stringify(rows.map((row) => [
      row.orderId, row.status, row.deliveryFee, row.hasLocation,
    ]));
    if (data !== lastData) {
      lastData = data;
      if (rows.length) orders.replaceChildren(...rows.map(orderCard));
      else {
        const p = element(
          "p",
          list === "pending" ? "Nenhum pagamento pendente." : "Nenhum pedido na fila da cozinha.",
        );
        p.className = "empty-list";
        orders.replaceChildren(p);
      }
    }
    const count = rows.length === 1 ? "1 pedido" : rows.length + " pedidos";
    feedback.textContent = sandbox ? "Ambiente de teste · " + count : count;
  } catch (error) {
    if (current !== revision || error.name === "AbortError") return;
    const entering = !login.hidden;
    if (error.auth || entering) reset();
    const message =
      error instanceof TypeError ? "Sem conexão com o servidor. Tente novamente." : error.message;
    errorText(login.hidden ? "board-error" : "login-error", message);
    feedback.textContent = "";
  } finally {
    if (activeRequest === controller) activeRequest = null;
  }
}

function selectList(value) {
  list = value;
  for (const tab of tabs) {
    const selected = tab.dataset.list === value;
    tab.setAttribute("aria-pressed", String(selected));
    if (selected) byId("list-heading").textContent = tab.textContent;
  }
  orders.replaceChildren();
  lastData = "";
  load(true);
}

window.addEventListener("pagehide", signOut);
loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!username.value.trim() || !tokenInput.value) {
    errorText("login-error", "Preencha o usuário e a senha.");
    return;
  }
  errorText("login-error");
  loginForm.querySelector("button").disabled = true;
  const current = ++revision;
  const pending = request("login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: username.value.trim(), password: tokenInput.value }),
  });
  tokenInput.value = "";
  try {
    const result = await pending;
    if (current !== revision) return;
    csrf = result.csrf;
    selectList("pending");
  } catch (error) {
    if (current !== revision) return;
    reset();
    errorText("login-error", error instanceof TypeError ? "Sem conexão com o servidor." : error.message);
  }
});
logout.addEventListener("click", signOut);
for (const tab of tabs) tab.addEventListener("click", () => selectList(tab.dataset.list));
refresh.addEventListener("click", () => load(true));
byId("cancel").addEventListener("click", () => dialog.close());
dialog.addEventListener("close", () => {
  action = null;
});
approve.addEventListener("click", async () => {
  if (!action || approve.disabled) return;
  const current = action;
  approve.disabled = true;
  try {
    await request("orders/" + encodeURIComponent(current.id) + "/" + current.type, { method: "POST" });
  } catch (error) {
    if (error.auth) {
      reset();
      errorText("login-error", error.message);
      return;
    }
    if (action === current) {
      dialog.close();
      errorText(
        "board-error",
        "Não foi possível verificar a operação. Atualize a fila antes de tentar novamente.",
      );
    }
    return;
  }
  if (action === current) dialog.close();
  if (csrf) await load(true);
});
setInterval(() => {
  if (csrf && !board.hidden && !document.hidden && !dialog.open && !activeRequest) load();
}, 15000);
