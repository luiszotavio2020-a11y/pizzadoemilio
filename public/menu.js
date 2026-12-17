import { groupProducts, orderName, minimumOrder } from "./catalog.js";
import { initShop, openProduct, openCart, openOrders, openProfile, adjustItem } from "./shop.js";

const paths = {
  person: '<circle cx="12" cy="7.5" r="4"/><path d="M4.5 20c0-4 3.3-6 7.5-6s7.5 2 7.5 6"/>',
  book: '<path d="M3 4.5c3.2-1.5 6-.7 9 1.2 3-1.9 5.8-2.7 9-1.2v14.2c-3.2-1.4-6-.5-9 1.3-3-1.8-5.8-2.7-9-1.3zM12 5.7V20"/>',
  receipt:
    '<path d="M5 3l2 1.3L9.5 3 12 4.3 14.5 3 17 4.3 19 3v18l-2-1.3-2.5 1.3-2.5-1.3L9.5 21 7 19.7 5 21zM9 8h6M9 12h6M9 16h4"/>',
  bag: '<path d="M5 7.5h14l1 12.3a1.5 1.5 0 0 1-1.5 1.7h-13A1.5 1.5 0 0 1 4 19.8zM8.5 9V6a3.5 3.5 0 0 1 7 0v3"/>',
  grid: '<rect x="3.5" y="3.5" width="6.6" height="6.6" rx="1.1"/><rect x="13.9" y="3.5" width="6.6" height="6.6" rx="1.1"/><rect x="3.5" y="13.9" width="6.6" height="6.6" rx="1.1"/><rect x="13.9" y="13.9" width="6.6" height="6.6" rx="1.1"/>',
  pizza:
    '<path d="m3.2 20.8 4.6-17a19.5 19.5 0 0 1 13 13zM7 7.3a16 16 0 0 1 10 10"/><circle cx="9.4" cy="13.2" r="1.2"/><path d="M7 17h.01"/>',
  family: '<circle cx="12" cy="12" r="9.3"/><path d="M12 3v18M3 12h18M5.6 5.6l12.8 12.8m0-12.8L5.6 18.4"/>',
  drink: '<path d="M5 7h14l-2 14H7zM4 7h16M12 7l2-5h4M8 12h8"/>',
  combo: '<path d="M3 11h11l-1 9H4zM2 11l3-3h7l3 3m-5-3V5h11l-2 14h-3M16 5l1-3h3M7 15h3"/>',
  sparkles:
    '<path d="m13.1 4 1.9 5.3 5 1.9-5 1.9-1.9 5.3-2-5.3-5-1.9 5-1.9zM5 2v4m-2-2h4M5 16v5m-2.5-2.5h5"/>',
  half: '<circle cx="12" cy="12" r="8.7"/><path d="M12 3.3v17.4"/><circle cx="16" cy="10" r=".7"/><path d="M15.2 14.5h.01"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.6"/><path d="m15.3 15.3 4.8 4.8"/>',
  "arrow-up": '<path d="M12 20V5m-6 6 6-6 6 6"/>',
  "arrow-right": '<path d="M4 12h15m-6-6 6 6-6 6"/>',
  plus: '<path d="M5 12h14M12 5v14"/>',
  minus: '<path d="M5 12h14"/>',
  x: '<path d="m6 6 12 12M18 6 6 18"/>',
};
function icon(name) {
  return '<svg class="ui-icon" viewBox="0 0 24 24" aria-hidden="true">' + (paths[name] || "") + "</svg>";
}
for (const element of document.querySelectorAll("[data-icon]")) {
  element.innerHTML = icon(element.dataset.icon);
}

const byId = (id) => document.getElementById(id);
const money = (cents) => (cents / 100).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
const plural = (count) => (count === 1 ? "1 item" : count + " itens");
const escapeHtml = (value) =>
  String(value).replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
let catalog = [];
let category = "Todos";
let cart = { count: 0, total: 0, items: [] };
const emptySideMarkup = byId("side-body").innerHTML;
const menuTools = document.querySelector(".menu-tools");
if ("ResizeObserver" in window) {
  new ResizeObserver(() => {
    byId("products").style.setProperty("--filter-height", menuTools.offsetHeight + "px");
  }).observe(menuTools);
}

function quantityButtons(product) {
  const count = cart.items.find((item) => item.id === product.id && !item.note)?.qty || 0;
  const name = escapeHtml(orderName(product));
  const less = count
    ? '<button type="button" class="card-minus" data-step="-1" aria-label="Remover uma unidade de ' +
      name +
      '">' +
      icon("minus") +
      "</button><b>" +
      count +
      "</b>"
    : "";
  return (
    less +
    '<button type="button" class="quick-add" data-step="1" aria-label="Adicionar uma unidade de ' +
    name +
    '">' +
    icon("plus") +
    "</button>"
  );
}

function productCard(product, index) {
  const photo = product.image
    ? `<div class="food-picture"><img src="${escapeHtml(product.image)}" alt="" loading="${index < 3 ? "eager" : "lazy"}" decoding="async"></div>`
    : "";
  const badge = product.featured ? `<span class="highlight">${icon("sparkles")} Destaque</span>` : "";
  const combo = product.category === "Combos"
    ? `<span class="combo-detail">${escapeHtml(product.variant)}</span>` : "";
  const title = product.category === "Bebidas" ? orderName(product) : product.name;
  const description = product.description ? `<p>${escapeHtml(product.description)}</p>` : "";
  const before = product.previousPrice ? `<s>${money(product.previousPrice)}</s>` : "";
  return `<article class="pizza-card${photo ? " has-photo" : ""}" data-product="${escapeHtml(product.id)}">
    ${photo}
    <div class="pizza-info">
      ${badge}
      <h3><button type="button" class="open-product" aria-label="${escapeHtml(orderName(product))}">${escapeHtml(title)}</button></h3>
      ${combo}${description}
      <div class="price-line">
        <div class="prices">${before}<strong>${money(product.price)}</strong></div>
        <div class="card-quantity">${quantityButtons(product)}</div>
      </div>
    </div>
  </article>`;
}

function resetFilters() {
  byId("search").value = "";
  category = "Todos";
  renderProducts();
  byId("search").focus();
}

function renderProducts() {
  const groups = groupProducts(catalog, category, byId("search").value);
  const count = groups.reduce((n, group) => n + group.products.length, 0);
  for (const filter of document.querySelectorAll(".filter")) {
    const selected = filter.dataset.filter === category;
    filter.classList.toggle("active", selected);
    filter.setAttribute("aria-pressed", String(selected));
  }
  byId("clear-search").hidden = !byId("search").value;
  let index = 0;
  byId("products").innerHTML = count
    ? groups.map(({ title, meta, products }, i) => `
      <section class="menu-group" aria-labelledby="section-${i}">
        <div class="group-title">
          <h2 id="section-${i}">${escapeHtml(title)}</h2>
          ${meta ? `<span>${meta}</span>` : ""}
        </div>
        <div class="product-grid">${products.map(product => productCard(product, index++)).join("")}</div>
      </section>`).join("")
    : '<div class="no-results"><h2>Nenhum item encontrado</h2><button type="button" data-reset>Ver todo o cardápio</button></div>';
  byId("catalog-status").textContent = count === 1 ? "1 item encontrado" : count + " itens encontrados";
  byId("products").setAttribute("aria-busy", "false");
  if (byId("cardapio").getBoundingClientRect().top < 0) {
    byId("cardapio").scrollIntoView({ behavior: "instant" });
  }
}

function sidebarItem(item, index) {
  const note = item.note ? '<p class="side-note">' + escapeHtml(item.note) + "</p>" : "";
  return (
    '<div class="side-item" data-index="' +
    index +
    '"><div class="side-item-head">' +
    (item.image ? '<img src="' + escapeHtml(item.image) + '" alt="">' : "") +
    "<strong>" +
    escapeHtml(item.name) +
    "</strong></div>" +
    note +
    '<div class="side-item-foot"><div class="side-steps"><button data-step="-1" aria-label="Diminuir quantidade de ' +
    escapeHtml(item.name) +
    '">' +
    icon("minus") +
    "</button><b>" +
    item.qty +
    '</b><button data-step="1" aria-label="Aumentar quantidade de ' +
    escapeHtml(item.name) +
    '">' +
    icon("plus") +
    "</button></div><strong>" +
    money(item.price * item.qty) +
    "</strong></div></div>"
  );
}

function updateCart(next) {
  const lastCount = cart.count;
  cart = next;
  byId("bag-count").textContent = cart.count;
  byId("bag").setAttribute("aria-label", "Minha sacola, " + plural(cart.count));
  byId("side-count").textContent = plural(cart.count);
  byId("side-total").textContent = money(cart.total);
  byId("side-body").innerHTML = cart.count
    ? '<div class="side-items">' + cart.items.map(sidebarItem).join("") + "</div>"
    : emptySideMarkup;
  const minimum = byId("side-minimum");
  minimum.hidden = cart.total >= minimumOrder;
  minimum.textContent = cart.count && cart.total < minimumOrder
    ? "Faltam " + money(minimumOrder - cart.total) + " para o pedido mínimo"
    : "Pedido mínimo de " + money(minimumOrder);
  byId("review").disabled = !cart.count;
  byId("mobile-bag").hidden = !cart.count;
  byId("mobile-count").textContent = "(" + cart.count + ")";
  byId("mobile-total").textContent = money(cart.total);
  for (const card of document.querySelectorAll("[data-product]")) {
    const product = catalog.find((p) => p.id === card.dataset.product);
    const focused = card.contains(document.activeElement) && document.activeElement.dataset.step;
    card.querySelector(".card-quantity").innerHTML = quantityButtons(product);
    if (focused)
      (card.querySelector('[data-step="' + focused + '"]') || card.querySelector(".quick-add")).focus({
        preventScroll: true,
      });
  }
  if (cart.count !== lastCount)
    byId("cart-update").textContent = "Sacola com " + plural(cart.count) + ". Total " + money(cart.total);
}

function browse() {
  byId("cardapio").scrollIntoView({ block: "start" });
}

byId("search").addEventListener("input", renderProducts);
byId("search").addEventListener("keydown", (event) => {
  if (event.key === "Enter") event.currentTarget.blur();
});
byId("clear-search").addEventListener("pointerdown", (event) => event.preventDefault());
byId("clear-search").addEventListener("click", () => {
  byId("search").value = "";
  byId("search").focus();
  renderProducts();
});
document.querySelector(".filter-bar").addEventListener("click", (event) => {
  const filter = event.target.closest("[data-filter]");
  if (!filter) return;
  category = filter.dataset.filter;
  renderProducts();
});
byId("products").addEventListener("click", (event) => {
  if (event.target.closest("[data-reset]")) return resetFilters();
  const productId = event.target.closest("[data-product]")?.dataset.product;
  if (!productId) return;
  const change = event.target.closest("[data-step]");
  if (change) adjustItem(productId, Number(change.dataset.step));
  else if (event.target.closest(".open-product")) openProduct(productId);
});
byId("side-body").addEventListener("click", (event) => {
  const button = event.target.closest("[data-step]");
  if (!button) return;
  const item = cart.items[Number(button.closest("[data-index]").dataset.index)];
  adjustItem(item.id, Number(button.dataset.step), item.note);
});
for (const id of ["bag", "review", "mobile-bag"]) byId(id).addEventListener("click", openCart);
byId("orders").addEventListener("click", openOrders);
byId("profile").addEventListener("click", openProfile);

// The gesture only opens the login page. The server authorizes all staff operations.
const brand = byId("footer-brand");
let pressTimer;
function cancelPress() {
  clearTimeout(pressTimer);
  pressTimer = null;
}
function startPress() {
  if (pressTimer) return;
  pressTimer = setTimeout(() => {
    cancelPress();
    window.location.assign("/equipe.html");
  }, 6000);
}
brand.addEventListener("pointerdown", (event) => {
  if (event.isPrimary && event.button === 0) startPress();
  else cancelPress();
});
brand.addEventListener("pointermove", (event) => {
  if (!pressTimer) return;
  const { left, right, top, bottom } = brand.getBoundingClientRect();
  if (event.clientX < left || event.clientX > right || event.clientY < top || event.clientY > bottom)
    cancelPress();
});
brand.addEventListener("contextmenu", (event) => event.preventDefault());
brand.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" && event.key !== " ") return;
  event.preventDefault();
  if (!event.repeat) startPress();
});
for (const type of ["pointerup", "pointercancel", "pointerleave", "lostpointercapture", "keyup", "blur"])
  brand.addEventListener(type, cancelPress);
window.addEventListener("blur", cancelPress);
window.addEventListener("pagehide", cancelPress);
document.addEventListener("visibilitychange", cancelPress);

async function loadMenu() {
  try {
    const response = await fetch("/menu.json", { cache: "no-cache" });
    if (!response.ok) throw new Error();
    catalog = await response.json();
    await initShop(catalog, { onCartChange: updateCart, onBrowse: browse });
    renderProducts();
  } catch {
    byId("products").setAttribute("aria-busy", "false");
    byId("products").innerHTML =
      '<div class="no-results"><h2>Não foi possível abrir o cardápio</h2><button id="retry" type="button">Tentar novamente</button></div>';
    byId("retry").addEventListener("click", loadMenu);
  }
}
loadMenu();
