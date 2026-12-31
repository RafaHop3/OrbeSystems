import { NextResponse } from 'next/server';

export async function POST(request: Request) {
  try {
    const body = await request.json().catch(() => ({}));
    const {
      plan_tier = 'INHO_PRO_IA',
      billing_cycle = 'monthly',
      business_name = 'Minha Empresa',
      email = '',
      phone = '',
    } = body;

    const stripeSecretKey = process.env.STRIPE_SECRET_KEY;
    const isAnnual = String(billing_cycle).toLowerCase() === 'annual';

    // Normalização do Tier
    const normTier = String(plan_tier).toUpperCase().replace('-', '_');
    let planName = 'INHO Pro + OrBrick-IA';
    let unitAmount = isAnnual ? 590000 : 59000;
    let description = 'Licenciamento 100% SaaS: Até 8 ops (RBAC), OrBrick-IA, RAG (25 docs), CBM Preditivo e integração via software Stripe Terminal (hardware não incluso).';

    if (normTier.includes('ESSENCIAL')) {
      planName = 'INHO Essencial';
      unitAmount = isAnnual ? 290000 : 29000;
      description = 'Licenciamento 100% SaaS: Até 3 ops, Core ERP, PDV, Boletos/PIX, NFS-e (requer cert. digital/homologação municipal) e integração Stripe Terminal (hardware não incluso).';
    } else if (normTier.includes('ENTERPRISE') || normTier.includes('COOPERATIVA') || normTier.includes('OURO')) {
      planName = 'INHO Enterprise & Corporativo (Padrão Ouro)';
      unitAmount = isAnnual ? 990000 : 99000;
      description = 'Licenciamento 100% SaaS: 10 a 25 ops, Governança Multi-Empresas, Dual-Control, Hub Open Finance, RAG Corporativo e 5.000 inferências IA/mês (hardware não incluso).';
    }

    const successUrl = `https://inho.orbesystems.com.br/bem-vindo?session_id={CHECKOUT_SESSION_ID}`;
    const cancelUrl = `https://www.orbesystems.com.br/assinar`;

    // ── 1. If STRIPE_SECRET_KEY is configured, call Stripe API directly ──────
    if (stripeSecretKey) {
      const params = new URLSearchParams();
      params.append('mode', 'subscription');
      params.append('allow_promotion_codes', 'true');
      params.append('payment_method_types[0]', 'card');
      params.append('line_items[0][price_data][currency]', 'brl');
      params.append('line_items[0][price_data][unit_amount]', String(unitAmount));
      params.append('line_items[0][price_data][product_data][name]', `${planName} — ${isAnnual ? 'Anual (2 Meses Grátis)' : 'Mensal'}`);
      params.append('line_items[0][price_data][product_data][description]', description);
      params.append('line_items[0][price_data][recurring][interval]', isAnnual ? 'year' : 'month');
      params.append('line_items[0][quantity]', '1');
      params.append('success_url', successUrl);
      params.append('cancel_url', cancelUrl);
      params.append(
        'custom_text[submit][message]',
        'Todos os planos INHO ERP são 100% SaaS (licenciamento de software em nuvem). Equipamentos físicos (Smart POS, balanças, leitores e impressoras) não estão inclusos e devem ser adquiridos separadamente. Emissão de NFS-e requer certificado digital válido e compatibilidade municipal.'
      );

      if (email) {
        params.append('customer_email', email.trim().toLowerCase());
      }

      // Metadata para provisionamento
      params.append('metadata[business_name]', business_name.trim().slice(0, 100));
      params.append('metadata[phone]', phone.trim().slice(0, 30));
      params.append('metadata[email]', email.trim().toLowerCase());
      params.append('metadata[plan_tier]', normTier);
      params.append('metadata[billing_cycle]', isAnnual ? 'ANNUAL' : 'MONTHLY');

      const stripeRes = await fetch('https://api.stripe.com/v1/checkout/sessions', {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${stripeSecretKey}`,
          'Content-Type': 'application/x-www-form-urlencoded',
        },
        body: params.toString(),
      });

      const stripeData = await stripeRes.json();

      if (!stripeRes.ok) {
        return NextResponse.json(
          { error: stripeData.error?.message || 'Falha ao iniciar checkout Stripe.' },
          { status: stripeRes.status }
        );
      }

      return NextResponse.json({
        status: 'success',
        checkout_url: stripeData.url,
        session_id: stripeData.id,
      });
    }

    // ── 2. Fallback Sandbox / Dev (estritamente bloqueado em produção) ──────
    if (process.env.NODE_ENV === 'production') {
      return NextResponse.json(
        {
          error:
            'Gateway de pagamento indisponível: STRIPE_SECRET_KEY não configurada em produção (sessões simuladas cs_test_mock bloqueadas).',
        },
        { status: 503 }
      );
    }

    const mockSessionId = `cs_test_mock_${Date.now()}`;
    const fallbackUrl = `https://inho.orbesystems.com.br/bem-vindo?session_id=${mockSessionId}&email=${encodeURIComponent(email)}&business=${encodeURIComponent(business_name)}&plan=${encodeURIComponent(normTier)}`;

    return NextResponse.json({
      status: 'success',
      mode: 'sandbox_preview',
      checkout_url: fallbackUrl,
      session_id: mockSessionId,
    });
  } catch (error: any) {
    return NextResponse.json(
      { error: 'Erro no gateway de assinatura INHO.', details: error.message },
      { status: 500 }
    );
  }
}
