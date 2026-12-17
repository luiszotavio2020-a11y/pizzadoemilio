// Produtos e quantidades podem ser restaurados sem acessar as observações do cliente.
const bagName = "emilio.bag.v1";
const encoder = new TextEncoder();
let pendingKey;
let revision = 0;

function noteKey() {
  if (!pendingKey) {
    pendingKey = (async () => {
      const candidate = await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
      return new Promise((resolve, reject) => {
        const open = indexedDB.open("emilio-sacola", 1);
        open.onupgradeneeded = () => open.result.createObjectStore("keys");
        open.onerror = open.onblocked = () => reject(new Error());
        open.onsuccess = () => {
          const db = open.result;
          const tx = db.transaction("keys", "readwrite");
          const store = tx.objectStore("keys");
          const request = store.get("notes");
          request.onsuccess = () => {
            if (!request.result) store.add(candidate, "notes");
          };
          tx.oncomplete = () => resolve(request.result || candidate);
          tx.onabort = () => reject(new Error());
          db.close();
        };
      });
    })();
  }
  return pendingKey;
}

function params(items, iv) {
  return { name: "AES-GCM", iv, additionalData: encoder.encode(JSON.stringify(items)) };
}

export async function saveBag(cart) {
  const current = ++revision;
  try {
    if (!cart.length) return sessionStorage.removeItem(bagName);
    const items = cart.map(({ id, qty }) => ({ id, qty }));
    const notes = cart.map(({ note }) => note);
    sessionStorage.setItem(bagName, JSON.stringify({ items }));
    if (!notes.some(Boolean)) return;
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const data = await crypto.subtle.encrypt(params(items, iv), await noteKey(), encoder.encode(JSON.stringify(notes)));
    if (revision === current)
      sessionStorage.setItem(bagName, JSON.stringify({ items, iv: [...iv], data: [...new Uint8Array(data)] }));
  } catch {
    // Se o armazenamento seguro estiver bloqueado, as observações ficam só na memória.
  }
}

export async function loadBag(catalog) {
  let saved;
  try {
    saved = JSON.parse(sessionStorage.getItem(bagName));
  } catch {
    return [];
  }
  const legacy = Array.isArray(saved);
  const items = legacy ? saved : saved?.items;
  if (!Array.isArray(items) || items.length > 99) return [];
  let notes = [];
  if (legacy) {
    sessionStorage.removeItem(bagName);
    notes = items.map((item) => item?.note);
  } else if (Array.isArray(saved.data) && saved.data.length < 120000) {
    try {
      const data = await crypto.subtle.decrypt(params(items, new Uint8Array(saved.iv)), await noteKey(), new Uint8Array(saved.data));
      notes = JSON.parse(new TextDecoder().decode(data));
    } catch {
      // Se a chave tiver sido apagada, restaure apenas os produtos.
    }
  }
  const cart = items.flatMap((item, i) => {
    if (!catalog.has(item?.id) || !Number.isInteger(item.qty) || item.qty < 1 || item.qty > 99) return [];
    const note = typeof notes?.[i] === "string" && notes[i].length <= 250 ? notes[i] : "";
    return [{ id: item.id, qty: item.qty, note }];
  });
  if (legacy) await saveBag(cart);
  return cart;
}
