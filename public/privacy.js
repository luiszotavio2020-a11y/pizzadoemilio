export const version = "2026-12-15.2";
const defaults = { decided: false, profile: false, history: false };
const notice = document.getElementById("cookie-notice");
const settings = document.createElement("dialog");
settings.id = "cookie-settings";
settings.setAttribute("aria-labelledby", "settings-title");
settings.innerHTML = `
  <div class="cookie-heading">
    <h2 id="settings-title">Preferências de cookies</h2>
    <button type="button" class="cookie-close" aria-label="Fechar preferências">×</button>
  </div>
  <p>Escolha o que lembrar neste navegador. Você pode mudar de ideia pelo rodapé a qualquer momento.</p>
  <div class="cookie-row">
    <div><strong>Essenciais</strong>
      <p>Mantêm a sacola, o recibo atual, a segurança e a sua escolha.</p></div>
    <small>Sempre ativos</small>
  </div>
  <label class="cookie-row">
    <span><strong>Preenchimento automático</strong>
      <span>Permite salvar nome, telefone e endereço por até 180 dias. A localização exige autorização separada a cada pedido.</span></span>
    <input type="checkbox" role="switch" id="allow-profile" aria-label="Preenchimento automático">
  </label>
  <label class="cookie-row">
    <span><strong>Histórico de pedidos</strong>
      <span>Permite rever até 50 pedidos por até 180 dias neste navegador.</span></span>
    <input type="checkbox" role="switch" id="allow-history" aria-label="Histórico de pedidos">
  </label>
  <p class="cookie-warning" hidden></p>
  <p class="cookie-date"></p>
  <div class="cookie-links">
    <a href="/privacidade.html" target="_blank" rel="noopener">Política de privacidade</a>
    <a href="/cookies.html" target="_blank" rel="noopener">Termos de cookies</a>
  </div>
  <p class="cookie-error" role="alert" hidden></p>
  <div class="cookie-actions">
    <button type="button" data-choice="none">Recusar opcionais</button>
    <button type="button" data-choice="custom">Salvar escolhas</button>
  </div>`;
const status = document.createElement("div");
status.className = "cookie-status";
status.setAttribute("role", "status");
document.body.append(settings, status);

const profile = settings.querySelector("#allow-profile");
const history = settings.querySelector("#allow-history");
const warning = settings.querySelector(".cookie-warning");
let channel;
try {
  channel = new BroadcastChannel("emilio.privacy");
} catch {
  // Sem comunicação entre abas, o servidor ainda confere cada autorização.
}
let choices = defaults;
let busy = false;
let revision = 0;
let timer;

export function preferences() {
  return choices;
}

async function request(payload) {
  const response = await fetch("/api/profile/privacy", {
    method: payload ? "POST" : "GET",
    mode: "same-origin", redirect: "error", cache: "no-store",
    headers: payload ? { "Content-Type": "application/json" } : {},
    body: payload ? JSON.stringify(payload) : undefined,
    signal: AbortSignal.timeout?.(12000),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error);
  return data;
}

function apply(data, source) {
  choices = data.version === version ? data : defaults;
  if (notice) notice.hidden = choices.decided;
  if (!choices.history && choices.decided) {
    try {
      localStorage.removeItem("emilio.orders.v1");
    } catch {
      // Navegadores com armazenamento bloqueado continuam aceitando pedidos.
    }
  }
  if (settings.open) populate();
  window.dispatchEvent(new CustomEvent("privacychange", { detail: source }));
}

async function sync() {
  if (busy) return;
  const current = ++revision;
  const data = await request().catch(() => defaults);
  if (current === revision) apply(data, "sync");
}

export const privacyReady = sync();
channel?.addEventListener("message", sync);
window.addEventListener("pageshow", (event) => {
  if (event.persisted) sync();
});

function showWarning() {
  const text = [];
  if (choices.profile && !profile.checked) text.push("O cadastro salvo será excluído.");
  if (choices.history && !history.checked) text.push("O histórico será removido deste navegador.");
  warning.textContent = text.join(" ");
  warning.hidden = !text.length;
}

function populate() {
  profile.checked = choices.profile;
  history.checked = choices.history;
  settings.querySelector(".cookie-date").textContent = choices.savedAt
    ? "Última escolha em " + new Date(choices.savedAt).toLocaleDateString("pt-BR") + "."
    : "Você pode fazer o pedido usando apenas os essenciais.";
  settings.querySelector(".cookie-error").hidden = true;
  showWarning();
}

function openSettings() {
  populate();
  settings.showModal();
}

async function record(allowProfile, allowHistory, source) {
  if (busy) throw new Error("Aguarde a gravação das preferências.");
  busy = true;
  revision++;
  const controls = document.querySelectorAll("[data-choice], [data-preferences], #cookie-settings input");
  controls.forEach((node) => { node.disabled = true; });
  try {
    const result = await request({ version, source, profile: allowProfile, history: allowHistory });
    apply(result, source);
    channel?.postMessage("change");
    if (settings.open) settings.close();
    clearTimeout(timer);
    if (source === "notice" || source === "settings") {
      status.textContent = "Preferências de cookies salvas.";
      timer = setTimeout(() => { status.textContent = ""; }, 2500);
    }
  } catch (error) {
    if (error instanceof TypeError || error instanceof DOMException || error instanceof SyntaxError) {
      throw new Error("Não foi possível salvar as preferências. Verifique sua conexão e tente de novo.");
    }
    throw error;
  } finally {
    busy = false;
    controls.forEach((node) => { node.disabled = false; });
  }
}

// Consentimento específico e explícito no cadastro ou na finalização da compra.
export async function enableProfile(source) {
  await privacyReady;
  if (!choices.profile) await record(true, choices.history, source);
}

async function choose(button) {
  const inside = settings.contains(button);
  const container = inside ? settings : notice;
  const error = container.querySelector(".cookie-error");
  const action = button.dataset.choice;
  error.hidden = true;
  if (inside && action === "none" && choices.profile) {
    if (!window.confirm("Recusar os opcionais também exclui o cadastro salvo. Continuar?")) return;
  }
  try {
    await record(
      action === "custom" ? profile.checked : action === "all",
      action === "custom" ? history.checked : action === "all",
      inside ? "settings" : "notice",
    );
  } catch (reason) {
    error.textContent = reason.message;
    error.hidden = false;
  }
}

settings.querySelector(".cookie-close").addEventListener("click", () => settings.close());
settings.addEventListener("change", showWarning);
document.querySelectorAll("[data-preferences]").forEach((button) => {
  button.addEventListener("click", async () => {
    await privacyReady;
    if (!busy && !settings.open) openSettings();
  });
});
document.querySelectorAll("[data-choice]").forEach((button) => {
  button.addEventListener("click", () => choose(button));
});
