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
const tabs = [...document.querySelectorAll("[data-list]")];
const money = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const dateTime = new Intl.DateTimeFormat("pt-BR", {
  day: "2-digit",
  month: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
});
const methods = { pix: "Pix", cash: "Dinheiro", credit: "Cartão de crédito", debit: "Cartão de débito" };
let token = "";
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
  token = "";
  tokenInput.value = "";
  action = null;
  if (dialog.open) dialog.close();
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

async function request(path, options = {}) {
  const response = await fetch("/api/staff/" + path, {
    ...options,
    headers: { Authorization: "Basic " + token },
    cache: "no-store",
    credentials: "omit",
    redirect: "error",
  });
  if (response.status === 401 || response.status === 403) {
    throw Object.assign(new Error("Confira o usuário e a senha."), { auth: true });
  }
  if (!response.ok) {
    const message = await response.json().catch(() => ({}));
    throw new Error(message.error || "O servidor não conseguiu concluir a operação.");
  }
  return response.json();
}

function ask(order) {
  if (list === "pending" && order.channel !== "counter") return;
  const receiving = list === "pending";
  action = { id: order.orderId, type: receiving ? "confirm" : "collect" };
  byId("confirm-title").textContent = receiving ? "O pagamento foi recebido?" : "O pedido foi retirado?";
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
  const items = document.createElement("ul");
  for (const item of order.items) {
    const li = element("li", item.quantity + " × " + item.name);
    if (item.note) li.append(element("small", "Observação: " + item.note));
    items.append(li);
  }
  const amount = element("p", (methods[order.method] || order.method) + " · ");
  amount.append(element("strong", money.format(order.total / 100)));
  card.append(items, amount);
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
    const button = element("button", list === "pending" ? "Confirmar pagamento" : "Registrar retirada");
    button.className = "primary";
    button.type = "button";
    button.addEventListener("click", () => ask(order));
    card.append(button);
  }
  return card;
}

async function load(manual = false) {
  if (!token) return;
  activeRequest?.abort();
  const controller = new AbortController();
  activeRequest = controller;
  const current = ++revision;
  if (manual) feedback.textContent = "Atualizando…";
  try {
    const { orders: rows, sandbox } = await request(list, { signal: controller.signal });
    if (current !== revision) return;
    login.hidden = true;
    logout.hidden = false;
    board.hidden = false;
    tokenInput.value = "";
    errorText("board-error");
    const data = list + JSON.stringify(rows);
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

window.addEventListener("pagehide", reset);
loginForm.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!username.value.trim() || !tokenInput.value) {
    errorText("login-error", "Preencha o usuário e a senha.");
    return;
  }
  const credentials = new TextEncoder().encode(username.value.trim() + ":" + tokenInput.value);
  token = btoa(String.fromCharCode(...credentials));
  errorText("login-error");
  loginForm.querySelector("button").disabled = true;
  selectList("pending");
});
logout.addEventListener("click", reset);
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
  if (token) await load(true);
});
setInterval(() => {
  if (token && !board.hidden && !document.hidden && !dialog.open && !activeRequest) load();
}, 15000);
