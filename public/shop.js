import { isPizza, minimumOrder, orderName, sizeLabel } from "./catalog.js";
import { enableProfile, preferences, privacyReady, version } from "./privacy.js";

const money = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const formatPrice = (cents) => money.format(cents / 100);
const methods = { pix: "Pix", credit: "Cartão de crédito", debit: "Cartão de débito", cash: "Dinheiro" };
const store = { cart: "emilio.bag.v1", orders: "emilio.orders.v1", attempt: "emilio.checkout.v1" };
const icons = {
  delivery: '<path d="M2 5h12v12H8m-4 0H2V9m12 0h4l4 5v3h-2m-6 0h2M2 8h6M2 11h4"/><circle cx="6" cy="17" r="2.3"/><circle cx="18" cy="17" r="2.3"/>',
  locate: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/><path d="M12 1v3m0 16v3M1 12h3m16 0h3"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  back: '<path d="m14 6-6 6 6 6"/>',
  next: '<path d="m10 6 6 6-6 6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  bag: '<path d="M5 8h14l1 13H4L5 8Z"/><path d="M9 9V7a3 3 0 0 1 6 0v2"/>',
  receipt: '<path d="M5 3h14v18l-3-2-4 2-4-2-3 2V3Z"/><path d="M8 8h8M8 12h5"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
  card: '<rect x="2.5" y="5" width="19" height="14" rx="2.5"/><path d="M3 10h18M7 15h3"/>',
  cash: '<rect x="2.5" y="5.5" width="19" height="13" rx="2"/><circle cx="12" cy="12" r="3"/><path d="M5.5 12h.01M18.5 12h.01"/>',
  pix: '<path d="m3 12 4-4 4 4a1.4 1.4 0 0 0 2 0l4-4 4 4-4 4-4-4a1.4 1.4 0 0 0-2 0l-4 4-4-4Z"/><path d="m8.5 6.5 2-2a2 2 0 0 1 3 0l2 2L12 10l-3.5-3.5ZM8.5 17.5 12 14l3.5 3.5-2 2a2 2 0 0 1-3 0l-2-2Z"/>',
  store:
    '<path d="M4 10v10h16V10M3 9l2-5h14l2 5a2.3 2.3 0 0 1-4 1 2.9 2.9 0 0 1-5 0 2.9 2.9 0 0 1-5 0 2.3 2.3 0 0 1-4-1Z"/><path d="M9 20v-6h6v6"/>',
  refresh: '<path d="M20 10a8 8 0 1 0-1.5 7.1M20 4v6h-6"/>',
};
function icon(name, size = 20) {
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name]}</svg>`;
}
function html(value) {
  return String(value ?? "").replace(
    /[&<>"']/g,
    (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char],
  );
}
function read(key, fallback) {
  try {
    const storage = key === store.orders ? localStorage : sessionStorage;
    return JSON.parse(storage.getItem(key)) ?? fallback;
  } catch {
    return fallback;
  }
}
function save(key, value) {
  try {
    const storage = key === store.orders ? localStorage : sessionStorage;
    if (value === null || (Array.isArray(value) && !value.length)) storage.removeItem(key);
    else storage.setItem(key, JSON.stringify(value));
  } catch {
    /* The active session remains usable without storage. */
  }
}
function newId() {
  return (
    crypto.randomUUID?.() ??
    "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (letter) => {
      const byte = crypto.getRandomValues(new Uint8Array(1))[0];
      return (letter === "x" ? byte & 15 : (byte & 3) | 8).toString(16);
    })
  );
}
async function api(path, options = {}) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 20000);
  try {
    const result = await fetch(path, {
      ...options, cache: "no-store", redirect: "error", mode: "same-origin", signal: controller.signal,
    });
    const data = await result.json().catch(() => ({}));
    if (!result.ok) throw new Error(data.error || "Não foi possível carregar o pedido. Tente novamente.");
    return data;
  } catch (error) {
    if (error instanceof TypeError || error.name === "AbortError")
      throw new Error("Não foi possível conectar à pizzaria. Verifique sua conexão e tente novamente.");
    throw error;
  } finally {
    clearTimeout(timeout);
  }
}

let catalog = new Map();
let cart = [],
  orders = [];
let hooks = {},
  dialog,
  toast,
  toastTimer,
  pollTimer,
  opener;
let flow = "",
  productId,
  originalItem = null,
  activeReceipt = null;
let productQty = 1,
  checkoutBusy = false,
  checkingReceipt = false;
let online = null,
  sandboxMode = false,
  configError = "",
  orderError = "";
let customer = { name: "", phone: "", address: "", method: "pix", change: "", remember: false };
let fulfillment = "delivery";
let deliveryFee = null;
let point = null;
let locationRevision = 0;
let profileReady;
let savedProfile = null;
let attempt = null;
let historyReady;
let attemptReady;

function formatPhone(value) {
  let digits = (value || "").replace(/\D/g, "");
  if (digits.length >= 12 && digits.startsWith("55")) digits = digits.slice(2);
  if (!/^[1-9]\d{9,10}$/.test(digits)) return value || "";
  return `(${digits.slice(0, 2)}) ${digits.slice(2, -4)}-${digits.slice(-4)}`;
}

function profileFields(values, checkout = false) {
  const delivery = checkout && fulfillment === "delivery";
  return `<div class="em-contact">
  <label class="em-field" for="em-name">Nome
    <input id="em-name" type="text" name="name" required autocomplete="name" maxlength="80"
      placeholder="Seu nome" value="${html(values.name)}">
  </label>
  <label class="em-field" for="em-phone">Telefone ${delivery ? "com DDD" : "<span>Opcional</span>"}
    <input id="em-phone" type="tel" inputmode="tel" name="phone" autocomplete="tel" maxlength="22"
      ${delivery ? "required" : ""} placeholder="(91) 99999-9999" value="${html(formatPhone(values.phone))}">
  </label>
  </div>
  ${!checkout || delivery ? `<label class="em-field em-address" for="em-address">
    <strong id="em-address-label">${delivery ? "Endereço de entrega" : "Endereço"}</strong>
    <span id="em-address-optional" ${delivery && !point ? "hidden" : ""}>Opcional</span>
    <textarea id="em-address" name="address" rows="${checkout ? 2 : 3}" maxlength="240" autocomplete="street-address"
      ${delivery && !point ? "required" : ""} placeholder="Rua, número, bairro, cidade e complemento">${html(values.address)}</textarea>
  </label>` : ""}
  ${
    checkout || !preferences().profile
      ? `<label class="em-remember">
    <input type="checkbox" name="remember" ${values.remember ? "checked" : ""} ${checkout ? "" : "required"}>
    ${savedProfile ? "Atualizar meus dados salvos" : "Lembrar meus dados neste navegador por até 180 dias"}
  </label>`
      : ""
  }
  <p class="data-notice">${preferences().profile ? "Você pode excluir o cadastro em Meus dados." : "Ao marcar, você permite um cookie para lembrar nome, telefone e endereço."}
    ${delivery ? "O GPS não fica no cadastro." : ""}
    <a href="/privacidade.html" target="_blank" rel="noopener">Política de privacidade</a>
  </p>`;
}

function useProfile(profile) {
  savedProfile = profile;
  customer.name = profile?.name || "";
  customer.phone = profile?.phone || "";
  customer.address = profile?.address || "";
  customer.remember = Boolean(profile);
}

function loadProfile() {
  if (!preferences().profile) return Promise.resolve();
  return api("/api/profile")
    .then(({ profile }) => {
      if (preferences().profile) useProfile(profile);
    })
    .catch(() => {
      profileReady = null;
    });
}

export async function openProfile() {
  if (checkoutBusy || !dialog) return;
  show(
    "profile",
    "drawer",
    header("Meus dados") + '<div class="em-fields" role="status">Carregando…</div>',
  );
  await privacyReady;
  await (profileReady ??= loadProfile());
  if (!dialog.open || flow !== "profile") return;
  if (!profileReady) {
    show(
      "profile",
      "drawer",
      header("Meus dados") +
        `
      <div class="em-fields"><p>Não foi possível consultar seus dados.</p>
      <button class="em-button" data-shop="profile">Tentar novamente</button></div>`,
    );
    return;
  }
  show(
    "profile",
    "drawer",
    `${header("Meus dados")}
    <form id="em-profile" class="em-checkout-form">
      <div class="em-scroll em-fields">
        ${profileFields(savedProfile || customer)}
        <p class="em-payment-info">Salvar os dados é opcional. Em um aparelho compartilhado, outras pessoas podem vê-los.</p>
        ${savedProfile ? '<button type="button" class="em-text-button" data-shop="forget">Excluir dados salvos</button>' : ""}
        <p class="em-error" role="alert" hidden></p>
      </div>
      <footer class="em-footer"><button class="em-button em-wide" type="submit">Salvar dados</button></footer>
    </form>`,
  );
}

async function saveProfile(values, source = "profile") {
  if (values) await enableProfile(source);
  const { profile } = await api("/api/profile", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ profile: values }),
  });
  useProfile(profile);
  profileReady = Promise.resolve();
}

async function submitProfile(remove = false) {
  if (checkoutBusy) return;
  const form = dialog.querySelector("#em-profile");
  const values = remove ? null : { name: form.elements.name.value, phone: form.elements.phone.value, address: form.elements.address.value };
  if (values && !validatePhone(form)) return;
  checkoutBusy = true;
  try {
    await saveProfile(values);
    checkoutBusy = false;
    closeShop();
    notify(remove ? "Dados salvos excluídos." : "Dados salvos para a próxima compra.");
  } catch (error) {
    checkoutBusy = false;
    const message = form.querySelector(".em-error");
    message.hidden = false;
    message.textContent = error.message;
  }
}

function restoreCart() {
  const saved = read(store.cart, []);
  cart = Array.isArray(saved)
    ? saved.filter(
        (item) =>
          item &&
          catalog.has(item.id) &&
          Number.isInteger(item.qty) &&
          item.qty > 0 &&
          item.qty <= 99 &&
          typeof item.note === "string" &&
          item.note.length <= 250,
      )
    : [];
}
function snapshot() {
  const items = cart.map((row) => {
    const item = catalog.get(row.id);
    return { ...row, name: orderName(item), price: item.price, image: item.image };
  });
  return {
    items,
    count: items.reduce((sum, row) => sum + row.qty, 0),
    total: items.reduce((sum, row) => sum + row.price * row.qty, 0),
  };
}
function publishCart() {
  save(store.cart, cart);
  hooks.onCartChange?.(snapshot());
}
export function adjustItem(id, delta, note = "") {
  if (!catalog.has(id) || !Number.isInteger(delta) || delta === 0 || checkoutBusy) return false;
  if (delta > 0 && snapshot().count + delta > 99) {
    notify("O limite é de 99 itens por pedido.");
    return false;
  }
  const item = cart.find((row) => row.id === id && row.note === note);
  if (item) {
    item.qty += delta;
    if (item.qty <= 0) cart.splice(cart.indexOf(item), 1);
  } else if (delta > 0) {
    cart.push({ id, qty: delta, note });
  }
  publishCart();
  if (dialog?.open && flow === "cart") renderCart();
  return true;
}
function notify(message, link = false) {
  if (!toast) return;
  toast.innerHTML = `<span>${html(message)}</span>${link ? '<button type="button">Ver sacola</button>' : ""}`;
  toast.hidden = false;
  toast.querySelector("button")?.addEventListener("click", openCart);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toast.hidden = true;
  }, 3700);
}
function stopPolling() {
  clearInterval(pollTimer);
  pollTimer = null;
}
function show(view, type, content) {
  if (flow === "checkout" && view !== flow) forgetPoint();
  stopPolling();
  flow = view;
  toast.hidden = true;
  if (!dialog.open) {
    opener = document.activeElement;
    if (!history.state?.emilioDialog) history.pushState({ emilioDialog: true }, "");
  }
  dialog.className = `em-shop em-${type}`;
  dialog.innerHTML = `<div class="em-panel">${content}</div>`;
  if (!dialog.open) {
    dialog.showModal();
    document.documentElement.classList.add("em-shop-open");
  }
  dialog.querySelector("h2")?.focus({ preventScroll: true });
}
function closeShop() {
  if (!checkoutBusy) dialog?.close();
}
function goBack() {
  if (checkoutBusy) return;
  if (flow === "checkout" || (flow === "product" && originalItem !== null)) openCart();
  else if (flow === "receipt") openOrders();
  else closeShop();
}
function header(title, back = "", subtitle = "") {
  return `<header class="em-head">${back ? `<button type="button" class="em-icon-btn" data-shop="${back}" aria-label="Voltar">${icon("back")}</button>` : ""}<div class="em-heading"><h2 tabindex="-1" id="em-title">${html(title)}</h2>${subtitle ? `<span>${html(subtitle)}</span>` : ""}</div><button type="button" class="em-icon-btn" data-shop="close" aria-label="Fechar">${icon("close")}</button></header>`;
}
function stepper(qty, decrease, increase, desc, index = "", min = 0, max = 99) {
  return `<div class="em-stepper" role="group" aria-label="Quantidade de ${html(desc)}"><button type="button" data-shop="${decrease}" data-index="${index}" aria-label="Diminuir quantidade de ${html(desc)}" ${qty <= min ? "disabled" : ""}>${icon("minus", 15)}</button><output>${qty}</output><button type="button" data-shop="${increase}" data-index="${index}" aria-label="Aumentar quantidade de ${html(desc)}" ${qty >= max ? "disabled" : ""}>${icon("plus", 15)}</button></div>`;
}
function emptyState(symbol, heading, message) {
  return `<div class="em-empty"><span class="em-empty-icon">${icon(symbol, 36)}</span><h3>${heading}</h3><p>${message}</p><button type="button" class="em-button" data-shop="browse">Explorar cardápio ${icon("next", 16)}</button></div>`;
}
function initializeProduct(id, note = null) {
  if (!catalog.has(id) || checkoutBusy) return;
  originalItem = note === null ? null : cart.find((row) => row.id === id && row.note === note) || null;
  productQty = originalItem?.qty ?? 1;
  renderProduct(id, note || "");
}

function renderProduct(id, note) {
  productId = id;
  const item = catalog.get(id);
  const max = 99 - snapshot().count + (originalItem?.qty ?? 0);
  const sizes = isPizza(item)
    ? [...catalog.values()].filter((other) => isPizza(other) && other.name === item.name && other.half === item.half)
    : [];
  const options = sizes.length > 1
    ? `<fieldset class="em-sizes"><legend>Tamanho</legend>
      <div>${sizes.map((size) => `<button type="button" data-shop="size" data-id="${html(size.id)}" aria-pressed="${size.id === id}">
        <strong>${size.category === "Grandes" ? "Grande" : "Família"}</strong>
        <small>${sizeLabel(size)}</small><b>${formatPrice(size.price)}</b>
      </button>`).join("")}</div>
    </fieldset>` : "";
  const variant = [item.variant, sizeLabel(item)].filter(Boolean).join(" · ");
  const extra = item.ingredients?.length
    ? `<p class="em-ingredients">Também leva ${html(new Intl.ListFormat("pt-BR").format(item.ingredients).toLowerCase())}.</p>`
    : "";
  const image = item.image
    ? `<div class="em-product-photo"><img src="${html(item.image)}" alt="${html(item.name)}"></div>`
    : "";
  show(
    "product",
    "detail",
    `
    <div class="em-product-scroll">
      <div class="em-product-top">${image}<div class="em-product-controls">${originalItem ? `<button type="button" class="em-icon-btn" data-shop="cart" aria-label="Voltar para a sacola">${icon("back")}</button>` : "<span></span>"}<button type="button" class="em-icon-btn" data-shop="close" aria-label="Fechar">${icon("close")}</button></div></div>
      <div class="em-product-body">
      <div class="em-variant">${html(variant)}</div>
      <div class="em-product-heading"><h2 tabindex="-1" id="em-title">${html(item.name)}</h2>
        <div class="em-unit-price">${item.previousPrice ? `<s>${formatPrice(item.previousPrice)}</s>` : ""}<b>${formatPrice(item.price)}</b></div>
      </div>
      ${item.description ? `<p>${html(item.description)}</p>` : ""}
      ${extra}${options}
      <div class="em-product-form"><label for="em-note">Observações <span>Opcional</span></label><textarea id="em-note" rows="2" maxlength="250" placeholder="Alguma observação sobre este item?">${html(note ?? "")}</textarea></div></div>
    </div><footer class="em-footer em-product-foot">${stepper(productQty, "product-minus", "product-plus", item.name, "", 1, max)}<button type="button" class="em-button em-product-submit" data-shop="add" ${max < 1 ? "disabled" : ""}><span>${originalItem ? "Salvar alterações" : "Adicionar à sacola"}</span><b>${formatPrice(item.price * productQty)}</b></button></footer>`,
  );
}
export function openProduct(id) {
  initializeProduct(id);
}
function changeProduct(delta) {
  const item = catalog.get(productId);
  const max = 99 - snapshot().count + (originalItem?.qty ?? 0);
  productQty = Math.max(1, Math.min(max, productQty + delta));
  const step = dialog.querySelector(".em-stepper");
  step.querySelector("output").textContent = productQty;
  step.querySelector('[data-shop="product-minus"]').disabled = productQty <= 1;
  step.querySelector('[data-shop="product-plus"]').disabled = productQty >= max;
  dialog.querySelector(".em-product-submit b").textContent = formatPrice(item.price * productQty);
}
function addProduct() {
  const note = dialog.querySelector("#em-note").value.trim();
  const item = catalog.get(productId);
  if (snapshot().count - (originalItem?.qty ?? 0) + productQty > 99) {
    notify("O limite é de 99 itens por pedido.");
    return;
  }
  if (originalItem) cart.splice(cart.indexOf(originalItem), 1);
  adjustItem(productId, productQty, note);
  if (originalItem !== null) {
    openCart();
    return;
  }
  closeShop();
  notify(`${orderName(item)} na sacola.`, true);
}
export function openCart() {
  if (!checkoutBusy) renderCart();
}
function renderCart() {
  const bag = snapshot();
  if (!bag.count) {
    show(
      "cart",
      "drawer",
      `${header("Sua sacola")}${emptyState("bag", "Sua sacola está vazia", "Escolha um item para começar seu pedido.")}`,
    );
    return;
  }
  const missing = minimumOrder - bag.total;
  const rows = bag.items
    .map(
      (item, i) =>
        `<article class="em-cart-row">${item.image ? `<button class="em-item-photo" data-shop="edit" data-index="${i}" aria-label="Editar ${html(item.name)}"><img src="${html(item.image)}" alt=""></button>` : ""}<div class="em-row-body"><button class="em-item-name" data-shop="edit" data-index="${i}">${html(item.name)}</button>${item.note ? `<small>${html(item.note)}</small>` : ""}<div class="em-row-controls">${stepper(item.qty, "cart-minus", "cart-plus", item.name, i, 0, 99 - bag.count + item.qty)}<b>${formatPrice(item.price * item.qty)}</b></div></div></article>`,
    )
    .join("");
  show(
    "cart",
    "drawer",
    `${header("Sua sacola", "", `${bag.count} ${bag.count === 1 ? "item" : "itens"}`)}<div class="em-scroll em-cart-list">${rows}<button class="em-text-button em-add-more" type="button" data-shop="browse">${icon("plus", 17)} Adicionar mais itens</button></div><footer class="em-footer"><div class="em-total"><span>Total</span><b>${formatPrice(bag.total)}</b></div>
      ${missing > 0 ? `<p class="em-minimum" role="status">Faltam ${formatPrice(missing)} para o pedido mínimo de ${formatPrice(minimumOrder)}.</p>` : ""}
      <button type="button" class="em-button em-wide" data-shop="checkout" ${missing > 0 ? "disabled" : ""}>Continuar para pagamento ${icon("next", 16)}</button></footer>`,
  );
}
async function loadConfig() {
  configError = "";
  try {
    const data = await api("/api/config");
    if (!data.onlineMethods) throw new Error("Não foi possível consultar as formas de pagamento.");
    online = data.onlineMethods;
    deliveryFee = data.deliveryFee ?? null;
    sandboxMode = data.sandbox;
  } catch (error) {
    online = null;
    configError = error.message;
  }
}
async function openCheckout() {
  if (snapshot().total < minimumOrder) return openCart();
  orderError = "";
  show(
    "checkout",
    "drawer",
    header("Finalizar pedido", "cart") +
      '<p class="em-fields" role="status">Carregando dados do pedido…</p>',
  );
  await privacyReady;
  await Promise.all([loadConfig(), (profileReady ??= loadProfile())]);
  if (!dialog.open || flow !== "checkout") return;
  renderCheckout();
}

function validatePhone(form) {
  const input = form.elements.phone;
  const text = input.value.trim();
  const valid = (!text && !input.required) ||
    (/^(?:\+55\s*)?[0-9 ().-]+$/.test(text) && /^\([1-9]\d\) \d{4,5}-\d{4}$/.test(formatPhone(text)));
  input.setCustomValidity(valid ? "" : "Digite o telefone com DDD, com 10 ou 11 dígitos.");
  if (!valid) input.reportValidity();
  return valid;
}

function forgetPoint() {
  locationRevision++;
  point = null;
}

function fulfillmentFields() {
  const delivery = fulfillment === "delivery";
  return `<fieldset class="em-fulfillment">
    <legend>Como quer receber?</legend>
    <div class="em-modes">
      <label><input type="radio" name="fulfillment" value="delivery" ${delivery ? "checked" : ""}>
        ${icon("delivery", 22)} Entrega</label>
      <label><input type="radio" name="fulfillment" value="pickup" ${!delivery ? "checked" : ""}>
        ${icon("store", 21)} Balcão</label>
    </div>
  </fieldset>
  ${delivery ? `<div class="em-geo" id="em-geo">
    <button type="button" class="em-locate" data-shop="locate" aria-expanded="false" aria-controls="geo-permission">
      ${icon("locate", 22)}<span>Usar minha localização atual</span>${icon("next", 16)}
    </button>
    <div id="geo-permission" hidden>
      <strong>Compartilhar sua localização?</strong>
      <p>Com sua autorização, vamos buscar sua posição uma vez. Ao enviar o pedido, a pizzaria e o entregador poderão usá-la só para esta entrega. Você também pode digitar o endereço.</p>
      <div>
        <button type="button" data-shop="geo-cancel">Cancelar</button>
        <button type="button" data-shop="geo-allow">Permitir e localizar</button>
      </div>
    </div>
    <div class="em-geo-result" hidden>
      ${icon("check", 21)}<div><strong>Localização adicionada</strong><small></small></div>
      <button type="button" class="em-text-button" data-shop="geo-remove">Remover</button>
    </div>
    <p class="em-geo-status" role="status" hidden></p>
    <button type="button" class="em-text-button" data-shop="geo-stop" hidden>Cancelar busca</button>
  </div>` : `<p class="em-counter-info">${icon("store")} Retirada no balcão da Pizza do Emílio</p>`}`;
}

function updatePoint(message = "") {
  const box = dialog.querySelector("#em-geo");
  if (!box) return;
  const status = box.querySelector(".em-geo-status");
  status.textContent = message;
  status.hidden = !message;
  box.querySelector('[data-shop="geo-stop"]').hidden = true;
  const locate = box.querySelector(".em-locate");
  locate.hidden = Boolean(point);
  locate.disabled = false;
  locate.setAttribute("aria-expanded", "false");
  box.querySelector("#geo-permission").hidden = true;
  const result = box.querySelector(".em-geo-result");
  result.hidden = !point;
  if (point) {
    result.querySelector("small").textContent = point.accuracy
      ? `Precisão estimada de ${point.accuracy} m. Confira o endereço.`
      : "Somente para esta entrega.";
  }
  const address = dialog.querySelector("#em-address");
  address.required = !point;
  address.placeholder = point ? "Número, complemento ou referência para o entregador" : "Rua, número, bairro, cidade e complemento";
  dialog.querySelector("#em-address-optional").hidden = !point;
  dialog.querySelector("#em-address-label").textContent = point ? "Endereço ou referência" : "Endereço de entrega";
  dialog.querySelector("#em-checkout [type=submit]").disabled = online === null;
}

function locateOnce() {
  const box = dialog.querySelector("#em-geo");
  if (!box || box.querySelector("#geo-permission").hidden || fulfillment !== "delivery") return;
  const current = ++locationRevision;
  const active = () => current === locationRevision && dialog.open && box.isConnected && fulfillment === "delivery";
  if (!window.isSecureContext || !navigator.geolocation) {
    updatePoint("A localização está indisponível neste navegador. Digite o endereço abaixo.");
    return;
  }
  updatePoint("Buscando sua localização…");
  box.querySelector('[data-shop="geo-stop"]').hidden = false;
  box.querySelector(".em-locate").disabled = true;
  dialog.querySelector("#em-checkout [type=submit]").disabled = true;
  const fail = (error) => {
    if (!active()) return;
    const message = error.code === 1 ? "Permissão negada." : "Não foi possível localizar você.";
    updatePoint(message + " Digite o endereço abaixo ou tente novamente.");
  };
  try {
    navigator.geolocation.getCurrentPosition(({ coords }) => {
      if (!active()) return;
      if (!Number.isFinite(coords.latitude) || !Number.isFinite(coords.longitude)) return fail({});
      point = {
        latitude: Number(coords.latitude.toFixed(6)), longitude: Number(coords.longitude.toFixed(6)),
        accuracy: Math.ceil(coords.accuracy),
      };
      updatePoint();
      box.querySelector('[data-shop="geo-remove"]').focus({ preventScroll: true });
    }, fail, { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 });
  } catch (error) {
    fail(error);
  }
}

function feePending() {
  return fulfillment === "delivery" && deliveryFee === null;
}
function totalDue() {
  return snapshot().total + (fulfillment === "delivery" ? deliveryFee || 0 : 0);
}
function paymentCopy(method) {
  if (feePending()) return "A taxa e a forma de pagamento serão combinadas com a pizzaria. Nenhum valor será cobrado agora.";
  const provider = online?.[method];
  if (provider) {
    const action =
      method === "pix" ? "Escaneie o QR Code ou copie o código Pix" : "Informe os dados do cartão";
    return `${action} na página do ${provider}. O preparo começa após a confirmação.`;
  }
  if (fulfillment === "delivery") return "A pizzaria combinará o pagamento com você. O preparo começa após a confirmação.";
  if (method === "cash") return "A equipe confirma o recebimento no caixa antes de iniciar o preparo.";
  if (method === "pix") return "Pague o Pix no balcão. O preparo começa após a confirmação do caixa.";
  return "Pague na maquininha no balcão. O preparo começa após a confirmação do caixa.";
}

function submitLabel(method) {
  if (feePending()) return "Solicitar entrega";
  if (online?.[method]) return `Pagar com ${online[method]}`;
  return "Confirmar pedido";
}

function renderCheckout() {
  const method = customer.method;
  const delivery = fulfillment === "delivery";
  const pending = feePending();
  const list = Object.entries(methods)
    .map(([id, label]) => {
      const symbol = id === "pix" || id === "cash" ? id : "card";
      return `<label class="em-method">
      <input type="radio" name="method" value="${id}" ${id === method ? "checked" : ""}>
      <span class="em-method-icon">${icon(symbol, 22)}</span><span>${label}</span>
      <small>${!pending && online?.[id] ? "Online" : delivery ? "A combinar" : "No balcão"}</small><i></i>
    </label>`;
    })
    .join("");
  show(
    "checkout",
    "drawer",
    `
    ${header("Finalizar pedido", "cart")}
    <form id="em-checkout" class="em-checkout-form">
      <div class="em-scroll em-fields">
        ${fulfillmentFields()}
        ${profileFields(customer, true)}
        <fieldset class="em-pay"><legend>${pending ? "Preferência de pagamento" : "Forma de pagamento"}</legend>${list}</fieldset>
        <div class="em-change" ${method !== "cash" || pending ? "hidden" : ""}>
          <label class="em-field" for="em-change">Troco para <span>Opcional</span>
            <input id="em-change" name="change" inputmode="decimal" type="text"
              maxlength="12" placeholder="Valor em R$" value="${html(customer.change)}">
          </label>
        </div>
        <p id="em-pay-info" class="em-payment-info">${html(paymentCopy(method))}</p>
        <div id="em-checkout-error" class="em-error" role="alert" ${orderError || configError ? "" : "hidden"}>
          ${html(orderError || configError)}
          ${configError ? '<button type="button" class="em-text-button" data-shop="retry-config">Tentar novamente</button>' : ""}
        </div>
      </div>
      <footer class="em-footer">
        ${sandboxMode ? '<p class="em-sandbox">Ambiente de teste do PagBank</p>' : ""}
        ${delivery ? `<div class="em-fee"><span>Taxa de entrega</span><strong>${pending ? "A confirmar" : deliveryFee === 0 ? "Grátis" : formatPrice(deliveryFee)}</strong></div>` : ""}
        <div class="em-total"><span>${pending ? "Subtotal dos produtos" : "Total a pagar"}</span><b>${formatPrice(totalDue())}</b></div>
        <button type="submit" class="em-button em-wide" ${online === null ? "disabled" : ""}>
          <span id="em-submit-label">${submitLabel(method)}</span>${icon("next", 16)}
        </button>
      </footer>
    </form>`,
  );
  if (delivery) updatePoint();
}
function errorInForm(message) {
  orderError = message;
  const error = dialog.querySelector("#em-checkout-error");
  if (error) {
    error.textContent = message;
    error.hidden = false;
    error.scrollIntoView({ block: "nearest" });
  }
}
function saveOrder(order) {
  orders = [order, ...orders.filter((old) => old.orderId !== order.orderId)]
    .sort((a, b) => Date.parse(b.createdAt) - Date.parse(a.createdAt))
    .slice(0, preferences().history ? 50 : 1);
}

async function migrateHistory() {
  if (!preferences().history) return;
  const old = read(store.orders, null);
  if (!Array.isArray(old)) return;
  const ids = old
    .map((row) => row?.orderId ?? row)
    .filter((id) => typeof id === "string" && /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(id))
    .slice(0, 50);
  // Se estiver sem rede, guarde só as referências para concluir na próxima visita.
  save(store.orders, ids);
  if (ids.length) {
    await api("/api/orders/history", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids }),
    });
  }
  localStorage.removeItem(store.orders);
}

async function digest(id, value) {
  const bytes = new TextEncoder().encode(id + value);
  const hash = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, "0")).join("");
}

async function restoreAttempt() {
  const saved = read(store.attempt, null);
  if (!saved) return;
  const { requestId, fingerprint } = saved;
  if (typeof requestId === "string" && /^[a-f0-9-]{36}$/.test(requestId) && typeof fingerprint === "string") {
    if (/^[a-f0-9]{64}$/.test(fingerprint)) {
      attempt = { requestId, fingerprint };
    } else if (fingerprint.startsWith("{") && crypto.subtle) {
      // Um pedido enviado antes da atualização mantém a mesma chave de repetição.
      attempt = { requestId, fingerprint: await digest(requestId, fingerprint) };
    }
  }
  save(store.attempt, attempt);
}

async function checkoutId(payload) {
  await attemptReady;
  const raw = JSON.stringify(payload);
  // Fora de um contexto seguro, mantenha a tentativa só na memória desta página.
  if (!crypto.subtle) {
    if (attempt?.raw !== raw) attempt = { raw, requestId: newId() };
    return attempt.requestId;
  }
  if (!attempt || attempt.fingerprint !== (await digest(attempt.requestId, raw))) {
    const requestId = newId();
    attempt = { requestId, fingerprint: await digest(requestId, raw) };
    save(store.attempt, attempt);
  }
  return attempt.requestId;
}
function clearOrderedItems(ordered) {
  for (const item of ordered) {
    const pos = cart.findIndex((row) => row.id === item.id && row.note === item.note);
    if (pos < 0) continue;
    cart[pos].qty -= item.quantity;
    if (cart[pos].qty <= 0) cart.splice(pos, 1);
  }
  publishCart();
}
async function submitOrder(event) {
  event.preventDefault();
  if (checkoutBusy || online === null || !cart.length) return;
  const form = event.target;
  const fields = new FormData(form);
  const name = fields.get("name").trim();
  if (!name) {
    errorInForm("Informe o nome para o pedido.");
    dialog.querySelector("#em-name").focus();
    return;
  }
  if (!validatePhone(form)) return;
  const phone = fields.get("phone").trim();
  const delivery = fulfillment === "delivery";
  const address = delivery ? fields.get("address").trim() : "";
  if (delivery && !point && !address) {
    errorInForm("Digite o endereço de entrega ou use sua localização atual.");
    form.elements.address.focus();
    return;
  }
  let changeFor = null;
  if (!feePending() && customer.method === "cash" && customer.change.trim()) {
    const input = customer.change.trim();
    if (!/^\d+([,.]\d{1,2})?$/.test(input)) {
      errorInForm("Informe o valor para troco em reais.");
      return;
    }
    changeFor = Math.round(Number(input.replace(",", ".")) * 100);
    if (!Number.isSafeInteger(changeFor) || changeFor < totalDue()) {
      errorInForm("O valor para troco precisa cobrir o total do pedido.");
      return;
    }
  }
  const payload = {
    name, phone, fulfillment,
    ...(delivery && { address, deliveryFee }),
    ...(delivery && point && {
      location: { latitude: point.latitude, longitude: point.longitude },
      locationConsent: true, locationVersion: version,
    }),
    method: customer.method,
    channel: !feePending() && online[customer.method] ? "online" : "counter",
    items: cart.map(({ id, qty, note }) => ({ id, quantity: qty, note })),
    subtotal: snapshot().total,
    changeFor,
  };
  checkoutBusy = true;
  const submit = form.querySelector('[type="submit"]');
  for (const control of form.elements) control.disabled = true;
  form.setAttribute("aria-busy", "true");
  submit.querySelector("span").textContent = "Registrando pedido…";
  try {
    const requestId = await checkoutId(payload);
    await historyReady;
    const savedAddress = delivery ? address : savedProfile?.address || "";
    if (fields.has("remember") && (name !== savedProfile?.name || savedAddress !== savedProfile?.address ||
        formatPhone(phone) !== formatPhone(savedProfile?.phone))) {
      await saveProfile({ name, phone, address: savedAddress }, "checkout");
    }
    const order = await api("/api/orders", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...payload, requestId }),
    });
    saveOrder(order);
    useProfile(savedProfile);
    customer.change = "";
    fulfillment = "delivery";
    clearOrderedItems(payload.items);
    attempt = null;
    save(store.attempt, null);
    checkoutBusy = false;
    renderReceipt(order);
    const nextUrl =
      !order.collectedAt && order.status === "pending" && order.channel === "online"
        ? paymentUrl(order)
        : null;
    if (nextUrl) window.location.assign(nextUrl);
  } catch (error) {
    checkoutBusy = false;
    renderCheckout();
    errorInForm(error.message);
  }
}
function statusLabel(order) {
  if (order.collectedAt) return order.fulfillment === "delivery" ? "Pedido entregue" : "Pedido retirado";
  if (order.deliveryFee === null) return "Taxa de entrega a confirmar";
  return order.status === "paid" ? "Pagamento confirmado" : "Aguardando pagamento";
}
function paymentUrl(order) {
  try {
    const url = new URL(order.checkoutUrl);
    const trusted =
      order.provider === "PagBank"
        ? /\.(pagbank\.com\.br|pagseguro\.uol\.com\.br|pagseguro\.com\.br)$/
        : /(^|\.)mercadopago\.com(\.br)?$/;
    return url.protocol === "https:" && trusted.test(url.hostname) ? url.href : null;
  } catch {
    return null;
  }
}
function dateLabel(date) {
  return new Intl.DateTimeFormat("pt-BR", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(date));
}
function renderReceipt(order) {
  const paid = order.status === "paid";
  const delivery = order.fulfillment === "delivery";
  const pending = delivery && order.deliveryFee === null;
  const url = !paid && order.channel === "online" ? paymentUrl(order) : null;
  const message = pending
    ? "A pizzaria vai combinar a taxa e o pagamento com você. O subtotal ainda não inclui a entrega."
    : order.collectedAt
    ? delivery ? "Seu pedido foi entregue." : "Seu pedido foi entregue no balcão da pizzaria."
    : paid
      ? "Seu pedido foi liberado para o preparo."
      : delivery && order.channel === "counter"
        ? "Combine o pagamento com a pizzaria. O preparo começa após a confirmação."
        : order.channel === "counter"
        ? `Pague no balcão ${order.method === "cash" ? "em dinheiro" : `com ${methods[order.method]}`}. O preparo começa após a confirmação do caixa.`
        : "O preparo começa assim que a operadora confirmar o pagamento.";
  const list = order.items
    .map(
      (item) =>
        `<li><div><span>${item.quantity} × ${html(item.name)}</span>${item.note ? `<small>${html(item.note)}</small>` : ""}</div><b>${formatPrice(item.price * item.quantity)}</b></li>`,
    )
    .join("");
  show(
    "receipt",
    "drawer",
    `${header(`Pedido #${order.number}`, "orders", dateLabel(order.createdAt))}
    <div class="em-scroll em-receipt">
      <section class="em-status ${paid ? "em-paid" : ""}">
        <div>${icon(paid ? "check" : "clock", 22)}<h3>${statusLabel(order)}</h3></div>
        <p>${html(message)}</p>
        ${url ? `<a class="em-button" href="${html(url)}" rel="noreferrer">Pagar com ${html(methods[order.method])} ${icon("next", 16)}</a>` : ""}
      </section>
      <section class="em-receipt-lines">
        <h3>Resumo do pedido</h3><ul>${list}</ul>
        ${delivery ? `<div class="em-fee"><span>Taxa de entrega</span><b>${pending ? "A confirmar" : order.deliveryFee ? formatPrice(order.deliveryFee) : "Grátis"}</b></div>` : ""}
        <div class="em-total"><span>${pending ? "Subtotal" : "Total"}</span><b>${formatPrice(order.total)}</b></div>
      </section>
      <dl class="em-receipt-details">
        <div><dt>${delivery ? "Entrega" : "Retirada no balcão"}</dt><dd>${html(order.name)}</dd></div>
        <div><dt>${pending ? "Preferência de pagamento" : "Forma de pagamento"}</dt><dd>${html(methods[order.method])}</dd></div>
        ${order.changeFor ? `<div><dt>Troco para</dt><dd>${formatPrice(order.changeFor)}</dd></div>` : ""}
      </dl>
      ${order.hasLocation ? '<button type="button" class="em-text-button" data-shop="revoke-point">Remover localização deste pedido</button>' : ""}
      <p class="em-receipt-feedback" role="status"></p>
    </div>
    <footer class="em-footer">
      ${paid ? '<button type="button" class="em-button em-wide" data-shop="browse">Voltar ao cardápio</button>' : `<button type="button" class="em-button em-outline em-wide" data-shop="refresh">${icon("refresh", 17)} Atualizar status</button>`}
    </footer>`,
  );
  activeReceipt = order.orderId;
  if (!order.collectedAt)
    pollTimer = setInterval(() => {
      if (document.visibilityState === "visible") refreshReceipt(false);
    }, 10000);
}
async function revokePoint(button) {
  if (!window.confirm("Remover o ponto do pedido? Se necessário, combine o endereço com a pizzaria. O entregador pode já ter recebido o ponto.")) return;
  const id = activeReceipt;
  button.disabled = true;
  try {
    const order = await api(`/api/orders/${encodeURIComponent(id)}/remove-location`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
    });
    saveOrder(order);
    if (dialog.open && flow === "receipt" && id === activeReceipt) {
      renderReceipt(order);
      dialog.querySelector(".em-receipt-feedback").textContent = "Localização removida do pedido.";
    }
  } catch (error) {
    if (button.isConnected) {
      button.disabled = false;
      dialog.querySelector(".em-receipt-feedback").textContent = error.message;
    }
  }
}
async function refreshReceipt(manual) {
  if (checkingReceipt || flow !== "receipt" || !dialog.open) return;
  const id = activeReceipt;
  checkingReceipt = true;
  const button = dialog.querySelector('[data-shop="refresh"]');
  if (manual && button) button.disabled = true;
  try {
    const order = await api(`/api/orders/${encodeURIComponent(id)}`);
    const previous = orders.find((row) => row.orderId === id);
    saveOrder(order);
    if (dialog.open && flow === "receipt" && id === activeReceipt) {
      if (
        previous?.status !== order.status ||
        previous?.deliveryFee !== order.deliveryFee ||
        previous?.hasLocation !== order.hasLocation ||
        previous?.collectedAt !== order.collectedAt ||
        previous?.checkoutUrl !== order.checkoutUrl
      )
        renderReceipt(order);
      else if (manual)
        dialog.querySelector(".em-receipt-feedback").textContent =
          `Status atualizado. ${statusLabel(order)}.`;
    }
  } catch (error) {
    if (dialog.open && flow === "receipt" && id === activeReceipt)
      dialog.querySelector(".em-receipt-feedback").textContent = error.message;
  } finally {
    checkingReceipt = false;
    if (button) button.disabled = false;
  }
}
function renderOrders() {
  const rows = orders
    .map(
      (order, i) =>
        `<button type="button" class="em-order-row" data-shop="receipt" data-index="${i}"><span class="em-order-icon">${icon("receipt", 23)}</span><span class="em-order-title"><b>Pedido #${html(order.number)}</b><span>${html(dateLabel(order.createdAt))}</span><small class="${order.status === "paid" ? "em-order-paid" : ""}">${statusLabel(order)}</small></span><span class="em-order-price">${formatPrice(order.total)}</span>${icon("next", 16)}</button>`,
    )
    .join("");
  show(
    "orders",
    "drawer",
    `${header("Meus pedidos")}${orders.length ? `<div class="em-scroll em-orders">${rows}</div>` : emptyState("receipt", "Seus pedidos ficam aqui", "Depois de pedir, acompanhe aqui a confirmação do pagamento.")}`,
  );
}
export async function openOrders() {
  if (checkoutBusy) return;
  if (orders.length) renderOrders();
  else
    show(
      "orders",
      "drawer",
      header("Meus pedidos") + '<div class="em-fields" role="status">Consultando pedidos…</div>',
    );
  try {
    await historyReady;
    const result = await api("/api/orders/history");
    if (!dialog.open || flow !== "orders") return;
    // Preserve os recibos desta aba se o navegador tiver bloqueado os cookies.
    for (const summary of result.orders) saveOrder(summary);
    renderOrders();
  } catch (error) {
    if (dialog.open && flow === "orders")
      show("orders", "drawer", header("Meus pedidos") +
        `<div class="em-empty"><p role="alert">${html(error.message)}</p><button type="button" class="em-button" data-shop="orders">Tentar novamente</button></div>`);
  }
}
async function openReturnedOrder(id) {
  show(
    "return",
    "drawer",
    `${header("Acompanhar pedido")}<div class="em-empty"><p>Consultando o pedido…</p></div>`,
  );
  activeReceipt = id;
  try {
    const order = await api(`/api/orders/${encodeURIComponent(id)}`);
    saveOrder(order);
    if (dialog.open && flow === "return" && activeReceipt === id)
      renderReceipt(order);
  } catch (error) {
    if (dialog.open && flow === "return" && activeReceipt === id)
      show(
        "return",
        "drawer",
        `${header("Acompanhar pedido")}<div class="em-empty"><p role="alert">${html(error.message)}</p><button type="button" class="em-button" data-shop="orders">Ver meus pedidos</button></div>`,
      );
  }
}
function clickAction(event) {
  if (event.target === dialog) {
    closeShop();
    return;
  }
  const button = event.target.closest("[data-shop]");
  if (!button || button.disabled || checkoutBusy) return;
  const index = Number(button.dataset.index);
  const action = button.dataset.shop;
  switch (action) {
    case "locate":
      dialog.querySelector("#geo-permission").hidden = false;
      dialog.querySelector(".em-geo-status").hidden = true;
      button.hidden = true;
      button.setAttribute("aria-expanded", "true");
      dialog.querySelector('[data-shop="geo-allow"]').focus({ preventScroll: true });
      break;
    case "geo-stop":
    case "geo-cancel":
    case "geo-remove":
      forgetPoint();
      updatePoint();
      dialog.querySelector(".em-locate").focus({ preventScroll: true });
      break;
    case "geo-allow":
      locateOnce();
      break;
    case "revoke-point":
      revokePoint(button);
      break;
    case "profile":
      openProfile();
      break;
    case "forget":
      if (window.confirm("Excluir o nome e o endereço salvos para as próximas compras?"))
        submitProfile(true);
      break;
    case "close":
      closeShop();
      break;
    case "browse":
      closeShop();
      hooks.onBrowse?.();
      break;
    case "size": {
      const position = dialog.querySelector(".em-product-scroll").scrollTop;
      renderProduct(button.dataset.id, dialog.querySelector("#em-note").value);
      dialog.querySelector(".em-product-scroll").scrollTop = position;
      dialog.querySelector('.em-sizes [aria-pressed="true"]').focus({ preventScroll: true });
      break;
    }
    case "product-minus":
      changeProduct(-1);
      break;
    case "product-plus":
      changeProduct(1);
      break;
    case "add":
      addProduct();
      break;
    case "cart":
      openCart();
      break;
    case "edit":
      if (cart[index]) initializeProduct(cart[index].id, cart[index].note);
      break;
    case "cart-minus":
    case "cart-plus": {
      const row = cart[index];
      if (!row) break;
      const position = dialog.querySelector(".em-scroll").scrollTop;
      adjustItem(row.id, action === "cart-plus" ? 1 : -1, row.note);
      const scroll = dialog.querySelector(".em-scroll");
      if (scroll) scroll.scrollTop = position;
      dialog
        .querySelector(`[data-shop="${action}"][data-index="${index}"]:not(:disabled)`)
        ?.focus({ preventScroll: true });
      break;
    }
    case "checkout":
      openCheckout();
      break;
    case "retry-config":
      openCheckout();
      break;
    case "orders":
      openOrders();
      break;
    case "receipt":
      if (orders[index]) openReturnedOrder(orders[index].orderId);
      break;
    case "refresh":
      refreshReceipt(true);
      break;
  }
}
function onFormInput(event) {
  const field = event.target;
  if (field.name === "phone") field.setCustomValidity("");
  if (flow !== "checkout") return;
  if (field.name === "fulfillment" && field.value !== fulfillment) {
    forgetPoint();
    fulfillment = field.value;
    orderError = "";
    renderCheckout();
    dialog.querySelector('[name="fulfillment"]:checked').focus({ preventScroll: true });
    return;
  }
  if (field.name === "name") customer.name = field.value;
  if (field.name === "phone") customer.phone = field.value;
  if (field.name === "address") customer.address = field.value;
  if (field.name === "remember") {
    customer.remember = field.checked;
  }
  if (field.name === "change") customer.change = field.value;
  if (field.name === "method") {
    customer.method = field.value;
    dialog.querySelector(".em-change").hidden = field.value !== "cash" || feePending();
    dialog.querySelector("#em-pay-info").textContent =
      online === null ? "Consultando as formas de pagamento…" : paymentCopy(field.value);
    dialog.querySelector("#em-submit-label").textContent = submitLabel(field.value);
  }
  if (orderError) {
    orderError = "";
    dialog.querySelector("#em-checkout-error").hidden = true;
  }
}
export function initShop(menu, callbacks = {}) {
  catalog = new Map(menu.map((item) => [item.id, item]));
  hooks = callbacks;
  // Migre a sacola antiga para a aba atual. O histórico exige autorização própria.
  try {
    for (const key of [store.cart, store.attempt]) {
      const previous = localStorage.getItem(key);
      if (previous && !sessionStorage.getItem(key)) sessionStorage.setItem(key, previous);
      localStorage.removeItem(key);
    }
  } catch {
    // A sacola também funciona só na memória.
  }
  restoreCart();
  historyReady = privacyReady.then(migrateHistory).catch(() => {});
  attemptReady = restoreAttempt().catch(() => save(store.attempt, null));
  hooks.onCartChange?.(snapshot());
  if (dialog) return;
  dialog = document.createElement("dialog");
  dialog.setAttribute("aria-labelledby", "em-title");
  dialog.addEventListener("click", clickAction);
  dialog.addEventListener("cancel", (event) => {
    event.preventDefault();
    goBack();
  });
  window.addEventListener("popstate", () => {
    if (!dialog.open || history.state?.emilioDialog) return;
    goBack();
    if (dialog.open) history.pushState({ emilioDialog: true }, "");
  });
  dialog.addEventListener("close", () => {
    if (dialog.open) return;
    if (history.state?.emilioDialog) history.back();
    stopPolling();
    forgetPoint();
    fulfillment = "delivery";
    flow = "";
    activeReceipt = null;
    document.documentElement.classList.remove("em-shop-open");
    if (opener?.isConnected) opener.focus({ preventScroll: true });
  });
  dialog.addEventListener("input", onFormInput);
  dialog.addEventListener("focusout", ({ target }) => {
    if (target.name === "phone") target.value = formatPhone(target.value);
  });
  dialog.addEventListener("submit", (event) => {
    event.preventDefault();
    if (flow === "profile") submitProfile();
    else if (flow === "checkout") submitOrder(event);
  });
  toast = document.createElement("div");
  toast.className = "em-toast";
  toast.hidden = true;
  toast.setAttribute("role", "status");
  document.body.append(dialog, toast);
  window.addEventListener("privacychange", (event) => {
    if (event.detail === "profile" || event.detail === "checkout") return;
    profileReady = null;
    if (!preferences().profile) useProfile(null);
    if (!preferences().history) orders = [];
    if (event.detail !== "sync") historyReady = migrateHistory().catch(() => {});
    if (!checkoutBusy && dialog.open && (flow === "profile" || flow === "checkout" || flow === "orders")) {
      if (flow === "profile") openProfile();
      else if (flow === "checkout") renderCheckout();
      else openOrders();
    }
  });
  const locationUrl = new URL(window.location.href);
  const hash = new URLSearchParams(locationUrl.hash.slice(1));
  const returning = hash.get("pedido") || locationUrl.searchParams.get("pedido");
  if (returning && /^[0-9a-f-]{36}$/i.test(returning)) {
    hash.delete("pedido");
    locationUrl.hash = hash.toString();
    locationUrl.searchParams.delete("pedido");
    history.replaceState(history.state, "", locationUrl);
    openReturnedOrder(returning);
  }
}
