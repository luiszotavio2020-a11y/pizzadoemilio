import test from "node:test";
import assert from "node:assert/strict";
import { randomUUID, webcrypto } from "node:crypto";

if (!globalThis.crypto) globalThis.crypto = webcrypto;
const storage = new Map();
globalThis.sessionStorage = {
  getItem: (key) => storage.get(key) ?? null,
  setItem: (key, value) => storage.set(key, value),
  removeItem: (key) => storage.delete(key),
};
const name = "emilio.bag.v1";
const catalog = new Map([["teste", {}]]);
const items = [{ id: "teste", qty: 2, note: randomUUID() }];
const simple = [{ ...items[0], note: "" }];
let savedKey;

// Simular somente a persistência. Usar a implementação Web Crypto real do Node.
globalThis.indexedDB = {
  open() {
    const open = {};
    const tx = {
      objectStore: () => ({
        get() {
          const request = { result: savedKey };
          queueMicrotask(() => {
            request.onsuccess();
            tx.oncomplete();
          });
          return request;
        },
        add(value) { savedKey = value; },
      }),
    };
    open.result = { transaction: () => tx, close() {} };
    queueMicrotask(() => open.onsuccess());
    return open;
  },
};

test("a observação volta ao recarregar sem ficar legível no armazenamento da aba", async () => {
  const bag = await import("../public/bag.js");
  await bag.saveBag(items);
  assert.equal(storage.get(name).includes(items[0].note), false);
  assert.equal(savedKey.extractable, false);
  const fresh = await import("../public/bag.js?recarregar");
  assert.deepEqual(await fresh.loadBag(catalog), items);
  const altered = JSON.parse(storage.get(name));
  altered.data[0] ^= 1;
  storage.set(name, JSON.stringify(altered));
  assert.deepEqual(await fresh.loadBag(catalog), simple);
});

test("migração de sacola e limpeza após o envio", async () => {
  const bag = await import("../public/bag.js");
  storage.set(name, JSON.stringify(items));
  assert.deepEqual(await bag.loadBag(catalog), items);
  assert.equal(storage.get(name).includes(items[0].note), false);
  await Promise.all([bag.saveBag(items), bag.saveBag([])]);
  assert.equal(storage.has(name), false);
});

test("sem acesso ao IndexedDB, o texto fica somente na página", async () => {
  const bag = await import("../public/bag.js?bloqueado");
  globalThis.indexedDB = undefined;
  await bag.saveBag(items);
  assert.deepEqual(await bag.loadBag(catalog), simple);
  assert.equal(storage.get(name).includes(items[0].note), false);
});
