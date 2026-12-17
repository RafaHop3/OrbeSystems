/**
 * Bloco 5.2 — Cloudflare Worker Cron Trigger: monitora /health/deep na EC2 e chaveia DNS (TTL 60s)
 * para o Cloud Run (us-east1, min-instances=0) após 3 falhas consecutivas.
 * Requer KV binding FAILOVER_KV e secrets CF_API_TOKEN, CF_ZONE_ID, CF_RECORD_ID, EC2_IP, CLOUDRUN_CNAME.
 */
export default {
  async scheduled(_event, env, _ctx) {
    const probeUrl = env.PRIMARY_HEALTH_URL || 'https://inho-api.orbesystems.com.br/health/deep';
    let healthy = false;
    try {
      const res = await fetch(probeUrl, { cf: { cacheTtl: 0 }, headers: { 'User-Agent': 'Orbe-Failover-Probe/1.0' } });
      if (res.ok) {
        const body = await res.json();
        healthy = body?.cloudflare_probe === 'PASS';
      }
    } catch {
      healthy = false;
    }

    const prevFails = parseInt((await env.FAILOVER_KV.get('ec2_consecutive_fails')) || '0', 10);
    if (healthy) {
      if (prevFails > 0) await env.FAILOVER_KV.put('ec2_consecutive_fails', '0');
      return;
    }

    const nextFails = prevFails + 1;
    await env.FAILOVER_KV.put('ec2_consecutive_fails', String(nextFails));
    if (nextFails === 3 && env.CF_API_TOKEN && env.CF_ZONE_ID && env.CF_RECORD_ID && env.CLOUDRUN_CNAME) {
      await fetch(`https://api.cloudflare.com/client/v4/zones/${env.CF_ZONE_ID}/dns_records/${env.CF_RECORD_ID}`, {
        method: 'PATCH',
        headers: { Authorization: `Bearer ${env.CF_API_TOKEN}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ type: 'CNAME', name: 'inho-api.orbesystems.com.br', content: env.CLOUDRUN_CNAME, ttl: 60, proxied: true }),
      });
      await env.FAILOVER_KV.put('active_target', 'CLOUD_RUN');
    }
  },
};
