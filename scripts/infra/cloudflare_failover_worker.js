/**
 * Orbe Systems / INHO — Cloudflare Worker de Health Check & Failover DNS (Always Free)
 *
 * - Cron Trigger a cada 2 minutos (`wrangler.toml`).
 * - Consulta `PRIMARY_HEALTH_URL` (padrão: https://inho-api.orbesystems.com.br/health) com timeout curto,
 *   esperando HTTP 200.
 * - Mantém contagem de falhas consecutivas no KV `FAILOVER_KV` (sem estado mutável em módulo).
 * - Só aciona failover DNS (TTL 60s / Proxied -> `CLOUDRUN_CNAME`) ao atingir 3 falhas consecutivas.
 * - Suporta `DRY_RUN=true` por padrão para testes seguros antes de apontar DNS real.
 * - Envia alerta opcional via Telegram (`TELEGRAM_BOT_TOKEN` + `TELEGRAM_ADMIN_CHAT_ID` por Worker Secrets).
 */

const DEFAULT_HEALTH_URL = "https://inho-api.orbesystems.com.br/health";
const DEFAULT_DNS_NAME = "inho-api.orbesystems.com.br";
const DEFAULT_THRESHOLD = 3;
const DEFAULT_TIMEOUT_MS = 5000;
const DEFAULT_DNS_TTL = 60;

export const KV_KEYS = Object.freeze({
  CONSECUTIVE_FAILS: "ec2_consecutive_fails",
  ACTIVE_TARGET: "active_target",
  LAST_CHECK_AT: "last_check_at",
  LAST_STATUS: "last_status",
  LAST_FAILOVER_AT: "last_failover_at",
});

/**
 * DRY_RUN permanece `true` por padrão para impedir troca acidental de DNS.
 * Só desativa quando explicitamente definido como "false" ou boolean false.
 */
export function isDryRunEnabled(env) {
  if (env?.DRY_RUN === false) return false;
  if (typeof env?.DRY_RUN === "string" && env.DRY_RUN.trim().toLowerCase() === "false") {
    return false;
  }
  return true;
}

function parsePositiveInt(raw, fallback) {
  const parsed = Number.parseInt(String(raw ?? ""), 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
}

function parseBool(raw, fallback) {
  if (typeof raw === "boolean") return raw;
  if (typeof raw === "string") {
    const low = raw.trim().toLowerCase();
    if (low === "true") return true;
    if (low === "false") return false;
  }
  return fallback;
}

/**
 * Executa probe HTTP com timeout curto e cancela o body stream para não acumular memória.
 */
export async function probePrimaryHealth(env, fetchImpl = fetch) {
  const probeUrl = (env?.PRIMARY_HEALTH_URL || DEFAULT_HEALTH_URL).trim();
  const timeoutMs = parsePositiveInt(env?.HEALTH_TIMEOUT_MS, DEFAULT_TIMEOUT_MS);

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const startedAt = Date.now();

  try {
    const res = await fetchImpl(probeUrl, {
      method: "GET",
      signal: controller.signal,
      cf: { cacheTtl: 0 },
      headers: {
        "User-Agent": "Orbe-Failover-Probe/2.0",
        "Cache-Control": "no-cache",
      },
    });
    const latencyMs = Date.now() - startedAt;
    const healthy = res.status === 200;

    if (res.body && typeof res.body.cancel === "function") {
      try {
        await res.body.cancel();
      } catch {
        // Ignore stream cancellation error
      }
    }

    return {
      healthy,
      statusCode: res.status,
      latencyMs,
      probeUrl,
      error: healthy ? null : `HTTP_${res.status}`,
    };
  } catch (err) {
    const latencyMs = Date.now() - startedAt;
    const errName = err instanceof Error ? err.name : "Error";
    const errMsg = err instanceof Error ? err.message : String(err);
    return {
      healthy: false,
      statusCode: 0,
      latencyMs,
      probeUrl,
      error: errName === "AbortError" ? `TIMEOUT_${timeoutMs}ms` : errMsg,
    };
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Atualiza o registro DNS na API da Cloudflare (CNAME, TTL 60s, Proxied).
 */
export async function switchDnsToStandby(env, fetchImpl = fetch) {
  const zoneId = (env?.CF_ZONE_ID || "").trim();
  const recordId = (env?.CF_RECORD_ID || "").trim();
  const apiToken = (env?.CF_API_TOKEN || "").trim();
  const standbyCname = (env?.CLOUDRUN_CNAME || "").trim();
  const recordName = (env?.DNS_RECORD_NAME || DEFAULT_DNS_NAME).trim();
  const ttl = parsePositiveInt(env?.DNS_TTL, DEFAULT_DNS_TTL);
  const proxied = parseBool(env?.DNS_PROXIED, true);

  if (!zoneId || !recordId || !apiToken || !standbyCname) {
    return {
      switched: false,
      reason: "MISSING_CLOUDFLARE_SECRETS",
    };
  }

  const endpoint = `https://api.cloudflare.com/client/v4/zones/${encodeURIComponent(zoneId)}/dns_records/${encodeURIComponent(recordId)}`;
  const payload = {
    type: "CNAME",
    name: recordName,
    content: standbyCname,
    ttl,
    proxied,
  };

  const res = await fetchImpl(endpoint, {
    method: "PATCH",
    headers: {
      Authorization: `Bearer ${apiToken}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  let apiBody = null;
  try {
    apiBody = await res.json();
  } catch {
    apiBody = null;
  }

  const ok = res.ok && apiBody?.success !== false;
  return {
    switched: ok,
    statusCode: res.status,
    recordName,
    target: standbyCname,
    ttl,
    proxied,
    reason: ok ? "DNS_UPDATED" : `CLOUDFLARE_API_HTTP_${res.status}`,
  };
}

/**
 * Envia alerta opcional via Bot API do Telegram (somente se secrets estiverem configurados).
 */
export async function sendTelegramAlert(env, text, fetchImpl = fetch) {
  const botToken = (env?.TELEGRAM_BOT_TOKEN || "").trim();
  const chatId = (env?.TELEGRAM_ADMIN_CHAT_ID || "").trim();
  if (!botToken || !chatId) {
    return { sent: false, reason: "TELEGRAM_UNCONFIGURED" };
  }

  try {
    const res = await fetchImpl(`https://api.telegram.org/bot${botToken}/sendMessage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        chat_id: chatId,
        text,
        disable_web_page_preview: true,
      }),
    });
    if (res.body && typeof res.body.cancel === "function") {
      try {
        await res.body.cancel();
      } catch {
        // Ignore stream cancellation error
      }
    }
    return { sent: res.ok, statusCode: res.status, reason: res.ok ? "SENT" : `TELEGRAM_HTTP_${res.status}` };
  } catch (err) {
    return {
      sent: false,
      reason: err instanceof Error ? err.message : String(err),
    };
  }
}

/**
 * Fluxo principal executado pelo Cron Trigger (e pelos testes automatizados).
 */
export async function runHealthFailoverCheck(env, deps = {}) {
  const fetchImpl = deps.fetchImpl || fetch;
  const nowIso = (deps.now || (() => new Date()))().toISOString();
  const kv = env?.FAILOVER_KV;
  if (!kv) {
    throw new Error("Missing required KV binding: FAILOVER_KV");
  }

  const threshold = parsePositiveInt(env?.FAILOVER_THRESHOLD, DEFAULT_THRESHOLD);
  const dryRun = isDryRunEnabled(env);
  const probe = await probePrimaryHealth(env, fetchImpl);

  const prevFailsRaw = await kv.get(KV_KEYS.CONSECUTIVE_FAILS);
  const prevFails = Number.parseInt(prevFailsRaw || "0", 10) || 0;
  const activeTarget = (await kv.get(KV_KEYS.ACTIVE_TARGET)) || "EC2";

  await kv.put(KV_KEYS.LAST_CHECK_AT, nowIso);

  if (probe.healthy) {
    if (prevFails > 0) {
      await kv.put(KV_KEYS.CONSECUTIVE_FAILS, "0");
    }
    await kv.put(KV_KEYS.LAST_STATUS, "HEALTHY");

    const result = {
      action: prevFails > 0 ? "RECOVERED_RESET_COUNTER" : "HEALTHY",
      healthy: true,
      statusCode: probe.statusCode,
      latencyMs: probe.latencyMs,
      consecutiveFails: 0,
      previousFails: prevFails,
      activeTarget,
      dryRun,
      dnsSwitched: false,
      alertSent: false,
      checkedAt: nowIso,
    };
    console.log(JSON.stringify({ event: "orbe_failover_check", ...result }));
    return result;
  }

  const nextFails = prevFails + 1;
  await kv.put(KV_KEYS.CONSECUTIVE_FAILS, String(nextFails));
  await kv.put(KV_KEYS.LAST_STATUS, `UNHEALTHY:${probe.error}`);

  if (nextFails < threshold) {
    const result = {
      action: "FAILURE_RECORDED",
      healthy: false,
      statusCode: probe.statusCode,
      error: probe.error,
      latencyMs: probe.latencyMs,
      consecutiveFails: nextFails,
      threshold,
      activeTarget,
      dryRun,
      dnsSwitched: false,
      alertSent: false,
      checkedAt: nowIso,
    };
    console.warn(JSON.stringify({ event: "orbe_failover_check", ...result }));
    return result;
  }

  const alreadyFailedOver = activeTarget === "CLOUD_RUN" || activeTarget === "CLOUD_RUN_DRY_RUN";
  if (alreadyFailedOver) {
    const result = {
      action: "ALREADY_FAILED_OVER",
      healthy: false,
      statusCode: probe.statusCode,
      error: probe.error,
      consecutiveFails: nextFails,
      threshold,
      activeTarget,
      dryRun,
      dnsSwitched: false,
      alertSent: false,
      checkedAt: nowIso,
    };
    console.warn(JSON.stringify({ event: "orbe_failover_check", ...result }));
    return result;
  }

  const standbyTarget = (env?.CLOUDRUN_CNAME || "<CLOUDRUN_CNAME_UNSET>").trim();
  const recordName = (env?.DNS_RECORD_NAME || DEFAULT_DNS_NAME).trim();

  if (dryRun) {
    await kv.put(KV_KEYS.ACTIVE_TARGET, "CLOUD_RUN_DRY_RUN");
    await kv.put(KV_KEYS.LAST_FAILOVER_AT, nowIso);

    const alertMsg =
      `[DRY-RUN] Orbe Failover DNS: ${nextFails}/${threshold} falhas consecutivas em ${probe.probeUrl} ` +
      `(${probe.error}). Em modo produção, ${recordName} seria apontado (CNAME TTL 60s Proxied) para ${standbyTarget}.`;
    const alertRes = await sendTelegramAlert(env, alertMsg, fetchImpl);

    const result = {
      action: "DRY_RUN_FAILOVER_SIMULATED",
      healthy: false,
      statusCode: probe.statusCode,
      error: probe.error,
      consecutiveFails: nextFails,
      threshold,
      activeTarget: "CLOUD_RUN_DRY_RUN",
      dryRun: true,
      dnsSwitched: false,
      alertSent: alertRes.sent,
      alertReason: alertRes.reason,
      checkedAt: nowIso,
    };
    console.warn(JSON.stringify({ event: "orbe_failover_triggered", ...result }));
    return result;
  }

  const dnsRes = await switchDnsToStandby(env, fetchImpl);
  let newTarget = activeTarget;
  if (dnsRes.switched) {
    newTarget = "CLOUD_RUN";
    await kv.put(KV_KEYS.ACTIVE_TARGET, newTarget);
    await kv.put(KV_KEYS.LAST_FAILOVER_AT, nowIso);
  }

  const alertMsg = dnsRes.switched
    ? `🚨 Orbe Failover DNS ATIVADO: ${nextFails}/${threshold} falhas consecutivas em ${probe.probeUrl} (${probe.error}). ` +
      `${recordName} atualizado para ${standbyTarget} (CNAME TTL ${dnsRes.ttl}s, Proxied=${dnsRes.proxied}).`
    : `⚠️ Orbe Failover DNS FALHOU ao atualizar Cloudflare (${dnsRes.reason}) após ${nextFails}/${threshold} falhas em ${probe.probeUrl} (${probe.error}).`;
  const alertRes = await sendTelegramAlert(env, alertMsg, fetchImpl);

  const result = {
    action: dnsRes.switched ? "FAILOVER_DNS_SWITCHED" : "FAILOVER_DNS_ERROR",
    healthy: false,
    statusCode: probe.statusCode,
    error: probe.error,
    consecutiveFails: nextFails,
    threshold,
    activeTarget: newTarget,
    dryRun: false,
    dnsSwitched: dnsRes.switched,
    dnsReason: dnsRes.reason,
    alertSent: alertRes.sent,
    alertReason: alertRes.reason,
    checkedAt: nowIso,
  };
  if (dnsRes.switched) {
    console.warn(JSON.stringify({ event: "orbe_failover_triggered", ...result }));
  } else {
    console.error(JSON.stringify({ event: "orbe_failover_error", ...result }));
  }
  return result;
}

export default {
  async scheduled(_event, env, ctx) {
    ctx.waitUntil(runHealthFailoverCheck(env));
  },

  async fetch(request, env) {
    try {
      const url = new URL(request.url);
      if (request.method === "GET" && url.pathname === "/status") {
        const [failsRaw, activeTarget, lastCheckAt, lastStatus, lastFailoverAt] = await Promise.all([
          env.FAILOVER_KV.get(KV_KEYS.CONSECUTIVE_FAILS),
          env.FAILOVER_KV.get(KV_KEYS.ACTIVE_TARGET),
          env.FAILOVER_KV.get(KV_KEYS.LAST_CHECK_AT),
          env.FAILOVER_KV.get(KV_KEYS.LAST_STATUS),
          env.FAILOVER_KV.get(KV_KEYS.LAST_FAILOVER_AT),
        ]);
        return Response.json({
          service: "orbe-inho-dns-failover",
          dry_run: isDryRunEnabled(env),
          primary_health_url: env.PRIMARY_HEALTH_URL || DEFAULT_HEALTH_URL,
          consecutive_fails: Number.parseInt(failsRaw || "0", 10) || 0,
          failover_threshold: parsePositiveInt(env.FAILOVER_THRESHOLD, DEFAULT_THRESHOLD),
          active_target: activeTarget || "EC2",
          last_status: lastStatus || "UNKNOWN",
          last_check_at: lastCheckAt,
          last_failover_at: lastFailoverAt,
        });
      }
      return Response.json({ error: "Not found" }, { status: 404 });
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      console.error(JSON.stringify({ event: "orbe_failover_fetch_error", error: message }));
      return Response.json({ error: "Internal server error" }, { status: 500 });
    }
  },
};
