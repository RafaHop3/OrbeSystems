import test from "node:test";
import assert from "node:assert/strict";

import worker, {
  KV_KEYS,
  isDryRunEnabled,
  runHealthFailoverCheck,
} from "./cloudflare_failover_worker.js";

function createMockKV(initial = {}) {
  const store = new Map(Object.entries(initial));
  return {
    async get(key) {
      return store.has(key) ? store.get(key) : null;
    },
    async put(key, value) {
      store.set(key, String(value));
    },
    snapshot() {
      return Object.fromEntries(store.entries());
    },
  };
}

function makeEnv(overrides = {}) {
  return {
    FAILOVER_KV: createMockKV(),
    PRIMARY_HEALTH_URL: "https://inho-api.orbesystems.com.br/health",
    DNS_RECORD_NAME: "inho-api.orbesystems.com.br",
    FAILOVER_THRESHOLD: "3",
    HEALTH_TIMEOUT_MS: "1500",
    DNS_TTL: "60",
    DNS_PROXIED: "true",
    DRY_RUN: "false",
    CF_API_TOKEN: "cf_token_synthetic_test",
    CF_ZONE_ID: "zone_123",
    CF_RECORD_ID: "rec_456",
    CLOUDRUN_CNAME: "inho-backend-standby-xyz.a.run.app",
    TELEGRAM_BOT_TOKEN: "123456:tg_synthetic_test",
    TELEGRAM_ADMIN_CHAT_ID: "-100999999",
    ...overrides,
  };
}

test("1st and 2nd consecutive failures do NOT switch DNS or trigger Telegram alert", async () => {
  const env = makeEnv({ DRY_RUN: "false" });
  const calls = [];
  const fakeFetch = async (url, init = {}) => {
    calls.push({ url, method: init.method || "GET", body: init.body || null });
    return new Response("Service Unavailable", { status: 503 });
  };

  const r1 = await runHealthFailoverCheck(env, { fetchImpl: fakeFetch });
  assert.equal(r1.action, "FAILURE_RECORDED");
  assert.equal(r1.consecutiveFails, 1);
  assert.equal(r1.dnsSwitched, false);
  assert.equal(r1.alertSent, false);
  assert.equal(await env.FAILOVER_KV.get(KV_KEYS.CONSECUTIVE_FAILS), "1");

  const r2 = await runHealthFailoverCheck(env, { fetchImpl: fakeFetch });
  assert.equal(r2.action, "FAILURE_RECORDED");
  assert.equal(r2.consecutiveFails, 2);
  assert.equal(r2.dnsSwitched, false);
  assert.equal(r2.alertSent, false);
  assert.equal(await env.FAILOVER_KV.get(KV_KEYS.CONSECUTIVE_FAILS), "2");

  // Only the two health probes ran — zero Cloudflare DNS or Telegram calls
  assert.equal(calls.length, 2);
  assert.ok(calls.every((c) => c.url === env.PRIMARY_HEALTH_URL));
});

test("3rd consecutive failure switches Cloudflare DNS (TTL 60s Proxied) and sends Telegram alert; 4th is idempotent", async () => {
  const env = makeEnv({ DRY_RUN: "false" });
  const calls = [];
  const fakeFetch = async (url, init = {}) => {
    calls.push({ url, method: init.method || "GET", headers: init.headers || {}, body: init.body || null });
    if (url === env.PRIMARY_HEALTH_URL) {
      return new Response("Bad Gateway", { status: 502 });
    }
    if (url.includes("api.cloudflare.com/client/v4/zones/zone_123/dns_records/rec_456")) {
      return new Response(JSON.stringify({ success: true, result: { id: "rec_456" } }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (url.includes("api.telegram.org/bot")) {
      return new Response(JSON.stringify({ ok: true }), { status: 200 });
    }
    throw new Error(`Unexpected URL: ${url}`);
  };

  await runHealthFailoverCheck(env, { fetchImpl: fakeFetch });
  await runHealthFailoverCheck(env, { fetchImpl: fakeFetch });
  const r3 = await runHealthFailoverCheck(env, { fetchImpl: fakeFetch });

  assert.equal(r3.action, "FAILOVER_DNS_SWITCHED");
  assert.equal(r3.consecutiveFails, 3);
  assert.equal(r3.dnsSwitched, true);
  assert.equal(r3.alertSent, true);
  assert.equal(r3.activeTarget, "CLOUD_RUN");
  assert.equal(await env.FAILOVER_KV.get(KV_KEYS.ACTIVE_TARGET), "CLOUD_RUN");

  const dnsCall = calls.find((c) => c.url.includes("api.cloudflare.com"));
  assert.ok(dnsCall, "Expected Cloudflare DNS PATCH call");
  assert.equal(dnsCall.method, "PATCH");
  assert.deepEqual(JSON.parse(dnsCall.body), {
    type: "CNAME",
    name: "inho-api.orbesystems.com.br",
    content: "inho-backend-standby-xyz.a.run.app",
    ttl: 60,
    proxied: true,
  });

  const tgCall = calls.find((c) => c.url.includes("api.telegram.org"));
  assert.ok(tgCall, "Expected Telegram alert call");
  assert.equal(tgCall.method, "POST");
  assert.equal(JSON.parse(tgCall.body).chat_id, "-100999999");

  // 4th consecutive failure does NOT repeat DNS PATCH or spam Telegram
  const callCountBefore4 = calls.length;
  const r4 = await runHealthFailoverCheck(env, { fetchImpl: fakeFetch });
  assert.equal(r4.action, "ALREADY_FAILED_OVER");
  assert.equal(r4.dnsSwitched, false);
  assert.equal(r4.alertSent, false);
  assert.equal(calls.length, callCountBefore4 + 1);
});

test("Returning HTTP 200 resets consecutive failure counter to 0", async () => {
  const env = makeEnv({ DRY_RUN: "false" });
  let healthStatus = 503;
  const fakeFetch = async (url) => {
    assert.equal(url, env.PRIMARY_HEALTH_URL);
    return new Response(healthStatus === 200 ? '{"status":"ok"}' : "down", { status: healthStatus });
  };

  await runHealthFailoverCheck(env, { fetchImpl: fakeFetch });
  await runHealthFailoverCheck(env, { fetchImpl: fakeFetch });
  assert.equal(await env.FAILOVER_KV.get(KV_KEYS.CONSECUTIVE_FAILS), "2");

  healthStatus = 200;
  const recovery = await runHealthFailoverCheck(env, { fetchImpl: fakeFetch });
  assert.equal(recovery.action, "RECOVERED_RESET_COUNTER");
  assert.equal(recovery.healthy, true);
  assert.equal(recovery.consecutiveFails, 0);
  assert.equal(recovery.previousFails, 2);
  assert.equal(recovery.dnsSwitched, false);
  assert.equal(await env.FAILOVER_KV.get(KV_KEYS.CONSECUTIVE_FAILS), "0");
});

test("DRY_RUN defaults to true and simulates failover without touching Cloudflare DNS API", async () => {
  assert.equal(isDryRunEnabled({}), true);
  assert.equal(isDryRunEnabled({ DRY_RUN: "true" }), true);
  assert.equal(isDryRunEnabled({ DRY_RUN: "false" }), false);

  const env = makeEnv({ DRY_RUN: "true" });
  const calls = [];
  const fakeFetch = async (url, init = {}) => {
    calls.push({ url, method: init.method || "GET", body: init.body || null });
    if (url === env.PRIMARY_HEALTH_URL) {
      throw new Error("ECONNREFUSED");
    }
    if (url.includes("api.telegram.org/bot")) {
      return new Response(JSON.stringify({ ok: true }), { status: 200 });
    }
    throw new Error(`Cloudflare DNS API should NEVER be called in DRY_RUN mode: ${url}`);
  };

  await runHealthFailoverCheck(env, { fetchImpl: fakeFetch });
  await runHealthFailoverCheck(env, { fetchImpl: fakeFetch });
  const r3 = await runHealthFailoverCheck(env, { fetchImpl: fakeFetch });

  assert.equal(r3.action, "DRY_RUN_FAILOVER_SIMULATED");
  assert.equal(r3.dryRun, true);
  assert.equal(r3.dnsSwitched, false);
  assert.equal(r3.alertSent, true);
  assert.equal(await env.FAILOVER_KV.get(KV_KEYS.ACTIVE_TARGET), "CLOUD_RUN_DRY_RUN");
  assert.equal(calls.some((c) => c.url.includes("api.cloudflare.com")), false);

  const tgBody = JSON.parse(calls.find((c) => c.url.includes("api.telegram.org")).body);
  assert.match(tgBody.text, /\[DRY-RUN\]/);
});

test("GET /status returns sanitized KV state without leaking secrets", async () => {
  const env = makeEnv({
    DRY_RUN: "true",
    FAILOVER_KV: createMockKV({
      [KV_KEYS.CONSECUTIVE_FAILS]: "2",
      [KV_KEYS.ACTIVE_TARGET]: "EC2",
      [KV_KEYS.LAST_STATUS]: "UNHEALTHY:HTTP_503",
    }),
  });

  const res = await worker.fetch(new Request("https://worker.internal/status"), env);
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.equal(body.dry_run, true);
  assert.equal(body.consecutive_fails, 2);
  assert.equal(body.active_target, "EC2");
  assert.equal(JSON.stringify(body).includes("cf_token_synthetic_test"), false);
  assert.equal(JSON.stringify(body).includes("tg_synthetic_test"), false);

  const notFound = await worker.fetch(new Request("https://worker.internal/other"), env);
  assert.equal(notFound.status, 404);
});
