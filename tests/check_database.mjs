// Teste opcional em memória, sem endereço de servidor nem arquivos de ambiente.
import { PGlite } from "@electric-sql/pglite";
import { randomBytes, randomUUID } from "node:crypto";
import { readdir, readFile } from "node:fs/promises";
import assert from "node:assert/strict";
import { join } from "node:path";

const pg = new PGlite();
const dir = join(process.argv[2] || ".", "supabase", "migrations");
const migrations = (await readdir(dir)).filter((f) => f.endsWith(".sql")).sort();
const fresh = () => randomBytes(32).toString("hex");
const testKey = fresh(), liveKey = fresh(), oldKey = fresh();
let checks = 0;
async function run(sql, args = []) {
  return (await pg.query(sql, args)).rows;
}
async function count(table, expected) {
  assert.equal((await run("select count(*) n from public." + table))[0].n, expected);
  checks++;
}
async function denied(sql, code = "42501") {
  await assert.rejects(pg.query(sql), (error) => error.code === code);
  checks++;
}
async function headers(secret, mode) {
  await run("select set_config('request.headers',$1,false)", [
    JSON.stringify({ "x-emilio-secret": secret, "x-emilio-mode": mode }),
  ]);
}
const order = (sandbox = true) => "insert into public.orders " +
  "(id,request_id,fingerprint,sandbox,name,method,channel,provider,items,total,phone,fulfillment,delivery_fee) " +
  "values ('" + randomUUID() + "','" + randomUUID() + "','teste'," + sandbox + ",'Teste','pix'," +
  "'counter',null,'[{}]',3000,'11999999999','delivery',null) on conflict (request_id) do nothing returning *";
try {
  await pg.exec("create role anon; create role authenticated;");
  for (const file of migrations) {
    if (file.includes("restringir_credenciais")) {
      await run("insert into emilio_private.server_keys values (sha256(convert_to($1,'UTF8')))", [oldKey]);
      await run(order(false));
    }
    await pg.exec(await readFile(join(dir, file), "utf8"));
  }
  for (const [key, sandbox] of [[testKey, true], [liveKey, false]]) {
    await run("insert into emilio_private.server_keys values (sha256(convert_to($1,'UTF8')), $2)", [key, sandbox]);
  }
  const tables = ["orders", "customers", "delivery_settings", "privacy_choices"];
  await pg.exec("set role authenticated");
  for (const table of tables) await denied("select * from public." + table);
  await denied("select emilio_private.api_mode()");
  await pg.exec("set role anon");
  await denied("select digest from emilio_private.server_keys");
  await count("orders", 0);
  await denied(order());
  await headers(oldKey, "live");
  await count("orders", 0);
  await headers(testKey, "live");
  await count("orders", 0);
  await denied(order(false));
  await headers(testKey, "sandbox");
  await count("orders", 0);
  await denied(order(false));
  await denied(order().replace("phone,", "paid_at,phone,").replace("3000,", "3000,now(),"));
  const inserted = await run(order());
  assert.equal(inserted[0].paid_at, null);
  checks++;
  await denied("delete from public.orders");
  await denied("update public.orders set total=1", "P0001");
  await denied("update public.orders set paid_at=now()", "P0001");
  await run("update public.orders set total=3500, delivery_fee=500");
  await denied("update public.orders set total=3501,delivery_fee=501", "P0001");
  await run("update public.orders set paid_at=now()");
  await denied("update public.orders set paid_at=null", "P0001");
  await denied("update public.orders set collected_at=now()", "P0001");
  await run("update public.orders set collected_at=now(), phone='',delivery_address='',latitude=null,longitude=null");
  await denied("update public.orders set phone='11999999999'", "P0001");
  await run("insert into public.customers (token_hash,sandbox,name,expires_at) values ($1,true,'Teste',now()+interval '1 hour')", [fresh()]);
  await run("insert into public.delivery_settings values(true,500) on conflict(sandbox) do update set fee=excluded.fee");
  await run("insert into public.privacy_choices (sandbox,browser_hash,version,source,profile,history) values(true,$1,'1','notice',false,false)", [fresh()]);
  await run("delete from public.privacy_choices");
  for (const table of tables) await count(table, 1);
  const online = order().replace("'counter',null", "'online','PagBank'").replace("'delivery',null", "'delivery',0");
  await run(online);
  const pending = " where channel='online' and paid_at is null returning *";
  const pay = "update public.orders set payment_id='teste', paid_at=now()" + pending;
  await denied(pay, "P0001");
  await run("update public.orders set checkout_url='https://pagamento.example', checkout_id='teste'" + pending);
  await denied("update public.orders set checkout_id='outro'" + pending, "P0001");
  assert.equal((await run(pay)).length, 1);
  assert.equal((await run(pay)).length, 0);
  checks += 2;
  for (const [secret, mode] of [[undefined, undefined], [fresh(), "sandbox"], [liveKey, "sandbox"], [testKey, "live"]]) {
    await headers(secret, mode);
    for (const table of tables) await count(table, 0);
  }
  await headers(liveKey, "live");
  await count("orders", 1);
  for (const table of tables.slice(1)) await count(table, 0);
  console.log(migrations.length + " migrações e " + checks + " verificações passaram em banco descartável.");
} catch (error) {
  console.error("Teste de banco falhou após " + checks + " verificações. Código " + (error.code || "interno"));
  process.exitCode = 1;
} finally {
  await pg.close();
}
