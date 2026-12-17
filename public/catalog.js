export const minimumOrder = 2000;

export function orderName(item) {
  return item.name + (item.category === "Bebidas" ? " " : " · ") + item.variant;
}

export function isPizza(item) {
  return item.category === "Grandes" || item.category === "Família";
}

export function sizeLabel(item) {
  if (item.category === "Grandes") return "35 cm · 8 fatias";
  if (item.category === "Família") return "12 fatias";
  return "";
}

function normalize(value) {
  return value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
    .replace(/\b3\s*queijo/g, "tres queijo")
    .replace(/\b(mucarela|mozarela|muzzarela|mozzarella)\b/g, "mussarela")
    .replace(/(\d)\s*([a-z])/g, "$1 $2").replace(/(\d)\.(\d)/g, "$1,$2")
    .replace(/[+/·-]/g, " ").trim();
}

export function groupProducts(catalog, category, search) {
  const tokens = normalize(search).split(/\s+/).filter(word => word && word !== "e");
  const groups = new Map();
  for (const item of catalog) {
    if (category !== "Todos" && category !== item.category) continue;
    const title = isPizza(item)
      ? (item.category === "Grandes" ? "Pizzas grandes" : "Pizzas família") + (item.half ? " meio a meio" : "")
      : item.category === "Bebidas" ? "Refrigerantes" : item.category;
    const meta = sizeLabel(item);
    const terms = normalize([item.category, title, meta, orderName(item), item.description,
      item.featured ? "destaques" : "", ...(item.ingredients || [])].join(" "));
    if (!tokens.every(word => terms.includes(word))) continue;
    if (!groups.has(title)) groups.set(title, { title, meta, products: [] });
    groups.get(title).products.push(item);
  }
  return Array.from(groups.values());
}
