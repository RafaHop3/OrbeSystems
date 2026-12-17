/**
 * Glossário de Referência & Tradutor de Interface para Linguagem Clara (Plano UX Orbe INHO)
 * Substitui códigos crus de API (403, 422, enums técnicos) por mensagens humanas com ação corretiva.
 */

export const CONTACT_CATEGORY_LABELS: Record<string, string> = {
  CUSTOMER: 'Cliente',
  SUPPLIER: 'Fornecedor',
  EMPLOYEE: 'Funcionário',
  COOPERADO: 'Cooperado',
  PARTNER: 'Sócio',
};

export const STRUCTURED_PENDING_TAGS = [
  'Sem e-mail',
  'Falta documento',
  'Sem NIS',
  'Sem telefone',
  'Falta dados bancários',
  'Confirmar endereço',
] as const;

export function formatContactCategory(cat?: string | null): string {
  if (!cat) return 'Cliente';
  const key = cat.trim().toUpperCase();
  return CONTACT_CATEGORY_LABELS[key] || cat;
}

export function getFriendlyScreenName(pathname?: string | null): string {
  const p = (pathname || '/dashboard').toLowerCase();
  if (p === '/dashboard') return 'Tela Inicial (Painel)';
  if (p.startsWith('/dashboard/contacts')) return 'Cadastros de Clientes, Fornecedores e Equipe';
  if (p.startsWith('/dashboard/cooperativa')) return 'Quadro de Sócios e Cooperativa';
  if (p.startsWith('/dashboard/payable')) return 'Contas a Pagar';
  if (p.startsWith('/dashboard/billing')) return 'Contas a Receber, PIX e Boletos';
  if (p.startsWith('/dashboard/pdv')) return 'Frente de Caixa (PDV)';
  if (p.startsWith('/dashboard/whatsapp')) return 'Central WhatsApp e OrBrick IA';
  if (p.startsWith('/dashboard/crm')) return 'Regras da Empresa e Inteligência IA';
  if (p.startsWith('/dashboard/reports')) return 'Relatórios e Resultado (DRE)';
  if (p.startsWith('/dashboard/accounting')) return 'Fechamento Contábil';
  if (p.startsWith('/dashboard/users')) return 'Equipe e Acessos';
  if (p.startsWith('/dashboard/settings')) return 'Configurações da Empresa';
  if (p.startsWith('/dashboard/audit')) return 'Histórico de Auditoria';
  if (p.startsWith('/dashboard/turismo')) return 'INHO Turismo e Milhas';
  if (p.startsWith('/dashboard/tech-services')) return 'INHO Tech & Serviços B2B';
  if (p.startsWith('/dashboard/predict')) return 'OrBrick Predict (Retenção e Projeção de Caixa)';
  if (p.startsWith('/dashboard/configuracoes/fiscal-bancario')) return 'Fiscal, PIX, InfinitePay e Bancos';
  if (p.startsWith('/dashboard/orbejobs')) return 'OrbeJobs e Recrutamento';
  if (p.startsWith('/dashboard/contracts')) return 'Contratos e Mensalidades';
  return `Tela ${pathname || '/dashboard'}`;
}

export function extractPendingBadges(contact: {
  document?: string | null;
  email?: string | null;
  phone?: string | null;
  notes?: string | null;
  emails?: Array<{ email?: string }>;
  phones?: Array<{ number?: string }>;
}): string[] {
  const badges = new Set<string>();
  const hasEmail =
    Boolean((contact.email || '').trim()) ||
    Boolean((contact.emails || []).some((e) => (e.email || '').trim()));
  const hasPhone =
    Boolean((contact.phone || '').trim()) ||
    Boolean((contact.phones || []).some((p) => (p.number || '').trim()));
  const hasDoc = Boolean((contact.document || '').replace(/\D/g, '').trim());

  if (!hasDoc) badges.add('Falta documento');
  if (!hasEmail) badges.add('Sem e-mail');
  if (!hasPhone) badges.add('Sem telefone');

  const notes = contact.notes || '';
  for (const tag of STRUCTURED_PENDING_TAGS) {
    if (notes.toLowerCase().includes(`[${tag.toLowerCase()}]`) || notes.toLowerCase().includes(tag.toLowerCase())) {
      badges.add(tag);
    }
  }
  return Array.from(badges);
}

/**
 * Converte erros técnicos de API (403, 422, DUAL_CONTROL_REQUIRED, Pydantic, etc.)
 * em mensagens claras em português cotidiano com orientação prática de como resolver.
 */
export function humanizeApiError(status: number, rawMessage: string): string {
  const msg = (rawMessage || '').trim();
  const upper = msg.toUpperCase();

  if (upper.includes('DUAL_CONTROL_REQUIRED')) {
    return 'Esta conta passa de R$ 5.000,00 e está aguardando aprovação do gestor. Peça ao administrador para clicar em "Aprovar" antes de registrar o pagamento.';
  }

  if (status === 402 || upper.includes('PLAN_UPGRADE_REQUIRED') || upper.includes('QUOTA_EXCEEDED')) {
    if (msg && !upper.startsWith('PLAN_UPGRADE_REQUIRED:') && /[à-ú]/i.test(msg)) {
      return msg;
    }
    const cleanReason = msg.replace(/^PLAN_UPGRADE_REQUIRED\s*:\s*/i, '').trim();
    return cleanReason || 'Este módulo ou limite não está habilitado no plano atual da sua empresa. Solicite ao administrador a ampliação do pacote em Planos.';
  }

  if (upper.includes('PAYMENT_REQUIRED')) {
    return 'Assinatura pendente de regularização ou conta temporariamente pausada. Fale com o administrador da empresa ou suporte Orbe Systems.';
  }

  if (upper.includes('MFA_REQUIRED') || upper.includes('2FA')) {
    return 'Informe o código de segurança de 6 dígitos gerado no aplicativo do seu celular para continuar.';
  }

  if (status === 403 || upper === 'FORBIDDEN' || upper.includes('SEM PERMISS') || upper.includes('ADMIN REQUIRED') || upper.includes('NOT ENOUGH PERMISSIONS')) {
    if (msg && !upper.includes('403') && !upper.includes('FORBIDDEN') && /[à-ú]/i.test(msg)) {
      return `${msg} (Caso precise liberar este recurso, solicite ao gestor da empresa).`;
    }
    return 'Seu perfil não tem permissão para realizar esta ação. Solicite apoio ou liberação ao gestor da empresa.';
  }

  if (status === 422 || upper.includes('UNPROCESSABLE') || upper.includes('FIELD REQUIRED') || upper.includes('VALUE IS NOT A VALID')) {
    if (upper.includes('EMAIL')) {
      return 'O e-mail informado parece incompleto. Confira se ele contém "@" e o domínio (exemplo: nome@empresa.com.br) ou deixe em branco se for opcional.';
    }
    if (upper.includes('FIELD REQUIRED') || upper.includes('MISSING')) {
      return 'Faltou preencher um campo obrigatório no formulário. Revise os campos marcados com asterisco (*) e tente novamente.';
    }
    if (upper.includes('AMOUNT') || upper.includes('FLOAT') || upper.includes('DECIMAL') || upper.includes('NUMBER')) {
      return 'Confira o valor numérico digitado (use apenas números válidos maiores que zero).';
    }
    if (msg && !upper.includes('VALUE ERROR') && !upper.includes('UNPROCESSABLE') && !upper.includes('[OBJECT')) {
      return `Confira os dados preenchidos: ${msg}`;
    }
    return 'Algum campo foi preenchido em formato inválido. Revise os dados destacados no formulário e tente salvar novamente.';
  }

  if (status === 409) {
    return msg.replace(/^(HTTP\s*)?409\s*[:\-–]\s*/i, '') || 'Este registro (CPF/CNPJ) já existe no cadastro da empresa.';
  }

  if (status === 429) {
    return 'Muitas tentativas seguidas em poucos segundos. Aguarde um instante e tente novamente.';
  }

  if (status >= 500) {
    return 'O sistema encontrou uma instabilidade momentânea ao processar este pedido. Aguarde alguns segundos e tente novamente (ou registre no botão "Anotar / Reportar problema").';
  }

  // Remove prefixos técnicos crus como "403: " ou "HTTP 422 - " se existirem
  return msg.replace(/^(HTTP\s*)?(400|401|403|404|422|500)\s*[:\-–]\s*/i, '') || 'Não foi possível concluir a operação. Confira os dados e tente novamente.';
}
