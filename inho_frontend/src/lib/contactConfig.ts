/**
 * Canal comercial / suporte centralizado via variável de ambiente NEXT_PUBLIC_WHATSAPP_NUMBER.
 * Evita telefones pessoais hardcoded no código-fonte.
 */
export function buildWhatsAppSupportUrl(message: string): string {
  const num = (process.env.NEXT_PUBLIC_WHATSAPP_NUMBER || '').replace(/\D/g, '');
  const encoded = encodeURIComponent(message);
  if (!num) {
    return `mailto:contato@orbesystems.com.br?subject=${encodeURIComponent('Atendimento INHO / Orbe Systems')}&body=${encoded}`;
  }
  return `https://wa.me/${num}?text=${encoded}`;
}
