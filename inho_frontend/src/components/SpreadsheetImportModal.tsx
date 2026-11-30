'use client';

import React, { useState, useRef } from 'react';
import {
  FileSpreadsheet,
  Download,
  Upload,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  X,
  Loader2,
} from 'lucide-react';
import { crmApi, BulkContactImportRowInput, BulkContactValidatedRow } from '@/lib/api';

const MAX_BATCH_ROWS = 500;

interface SpreadsheetImportModalProps {
  isOpen: boolean;
  onClose: () => void;
  onImported: () => void;
  defaultCategory?: string;
}

function validateRowsLocally(rows: BulkContactImportRowInput[]): BulkContactValidatedRow[] {
  const seenDocs = new Map<string, number>();

  return rows.map((row, idx) => {
    const rowNumber = row.row_number || idx + 2;
    const errors: string[] = [];
    const warnings: string[] = [];
    const name = (row.name || '').trim();
    const docDigits = (row.document || '').replace(/\D/g, '');
    const phoneDigits = (row.phone || '').replace(/\D/g, '');
    const email = (row.email || '').trim().toLowerCase();

    if (name.length < 2) {
      errors.push('Falta o Nome Completo ou Razão Social (mínimo de 2 letras).');
    }

    if (docDigits) {
      if (docDigits.length !== 11 && docDigits.length !== 14) {
        errors.push(`CPF/CNPJ com tamanho incorreto (${docDigits.length} números; use 11 para CPF ou 14 para CNPJ).`);
      } else if (/^(\d)\1+$/.test(docDigits)) {
        errors.push('CPF/CNPJ inválido (números todos iguais).');
      } else if (seenDocs.has(docDigits)) {
        errors.push(`CPF/CNPJ repetido dentro desta planilha (já informado na linha #${seenDocs.get(docDigits)}).`);
      } else {
        seenDocs.set(docDigits, rowNumber);
      }
    } else {
      warnings.push('Falta documento');
    }

    if (email && (!email.includes('@') || !email.split('@').pop()?.includes('.'))) {
      errors.push(`E-mail inválido ("${email}"). Exemplo: contato@empresa.com.br.`);
    } else if (!email) {
      warnings.push('Sem e-mail');
    }

    if (phoneDigits && phoneDigits.length < 10) {
      errors.push('Telefone incompleto (informe DDD + número com 10 ou 11 dígitos).');
    } else if (!phoneDigits) {
      warnings.push('Sem telefone');
    }

    return {
      row_number: rowNumber,
      name,
      document: row.document || '',
      phone: row.phone || '',
      email,
      category: row.category || 'CUSTOMER',
      status: errors.length > 0 ? 'ERROR' : warnings.length > 0 ? 'WARNING' : 'OK',
      errors,
      warnings,
    };
  });
}

function detectDelimiter(headerLine: string): ';' | ',' {
  let semicolons = 0;
  let commas = 0;
  let inQuotes = false;
  for (let i = 0; i < headerLine.length; i++) {
    const ch = headerLine[i];
    if (ch === '"') inQuotes = !inQuotes;
    else if (!inQuotes && ch === ';') semicolons++;
    else if (!inQuotes && ch === ',') commas++;
  }
  return semicolons >= commas && semicolons > 0 ? ';' : ',';
}

export function parseCsvText(
  rawText: string,
  fallbackCategory: string
): { rows: BulkContactImportRowInput[]; truncatedFrom?: number } {
  // Remove UTF-8 BOM (\uFEFF) se presente
  const clean = rawText.replace(/^\uFEFF/, '').trim();
  if (!clean) return { rows: [] };

  const lines = clean.split(/\r?\n/).filter((l) => l.trim().length > 0);
  if (lines.length <= 1) return { rows: [] };

  const headerLine = lines[0];
  const sep = detectDelimiter(headerLine);

  const splitLine = (line: string): string[] => {
    const cols: string[] = [];
    let curr = '';
    let inQuotes = false;
    for (let i = 0; i < line.length; i++) {
      const ch = line[i];
      if (ch === '"') {
        if (inQuotes && line[i + 1] === '"') {
          curr += '"';
          i++;
        } else {
          inQuotes = !inQuotes;
        }
      } else if (ch === sep && !inQuotes) {
        cols.push(curr.trim());
        curr = '';
      } else {
        curr += ch;
      }
    }
    cols.push(curr.trim());
    return cols;
  };

  const headers = splitLine(headerLine).map((h) =>
    h
      .toLowerCase()
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
  );

  const findCol = (keywords: string[], fallbackIdx: number) => {
    const idx = headers.findIndex((h) => keywords.some((k) => h.includes(k)));
    return idx >= 0 ? idx : fallbackIdx;
  };

  const idxName = findCol(['nome', 'razao', 'name'], 0);
  const idxDoc = findCol(['cpf', 'cnpj', 'documento', 'doc'], 1);
  const idxPhone = findCol(['telefone', 'celular', 'whatsapp', 'phone', 'fone'], 2);
  const idxEmail = findCol(['email', 'e-mail'], 3);
  const idxCat = findCol(['categoria', 'tipo', 'category'], 4);
  const idxCep = findCol(['cep', 'zip'], 5);
  const idxCity = findCol(['cidade', 'municipio', 'city'], 6);
  const idxUf = findCol(['uf', 'estado', 'state'], 7);
  const idxNotes = findCol(['obs', 'anota', 'nota', 'pendencia'], 8);
  const idxNis = headers.findIndex((h) => ['nis', 'pis'].some((k) => h.includes(k)));
  const idxMatricula = headers.findIndex((h) => ['matricula'].some((k) => h.includes(k)));

  const allDataLines = lines.slice(1);
  const truncatedFrom = allDataLines.length > MAX_BATCH_ROWS ? allDataLines.length : undefined;
  const dataLines = allDataLines.slice(0, MAX_BATCH_ROWS);

  const rows = dataLines.map((line, i) => {
    const cols = splitLine(line);
    return {
      row_number: i + 2,
      name: cols[idxName] || '',
      document: cols[idxDoc] || '',
      phone: cols[idxPhone] || '',
      email: cols[idxEmail] || '',
      category: cols[idxCat] || fallbackCategory,
      zip_code: cols[idxCep] || '',
      city: cols[idxCity] || '',
      state: cols[idxUf] || '',
      notes: cols[idxNotes] || '',
      nis: idxNis >= 0 ? cols[idxNis] || '' : '',
      correios_matricula: idxMatricula >= 0 ? cols[idxMatricula] || '' : '',
    };
  });

  return { rows, truncatedFrom };
}

export default function SpreadsheetImportModal({
  isOpen,
  onClose,
  onImported,
  defaultCategory = 'Cliente',
}: SpreadsheetImportModalProps) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [rawRows, setRawRows] = useState<BulkContactImportRowInput[]>([]);
  const [previewRows, setPreviewRows] = useState<BulkContactValidatedRow[]>([]);
  const [validating, setValidating] = useState(false);
  const [saving, setSaving] = useState(false);
  const [fileName, setFileName] = useState('');
  const [banner, setBanner] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  if (!isOpen) return null;

  const handleDownloadTemplate = () => {
    const csvContent =
      '\uFEFFNome Completo;CPF ou CNPJ;Telefone WhatsApp;E-mail;Categoria;CEP;Cidade;UF;Observacao;PIS_NIS;Matricula\r\n' +
      'Maria Aparecida Silva;123.456.789-01;(51) 99988-7766;maria@exemplo.com.br;Cooperado;90010-150;Porto Alegre;RS;Cooperada ativa;120.3344.556-7;MAT-001\r\n' +
      'Agropecuaria Sul LTDA;12.345.678/0001-90;(51) 3344-5566;;Fornecedor;95010-000;Caxias do Sul;RS;Sem e-mail no momento;;\r\n';
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'modelo_cadastros_orbe_inho.csv';
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  const runValidation = async (rowsToValidate: BulkContactImportRowInput[], extraNotice?: string) => {
    setValidating(true);
    if (!extraNotice) setBanner(null);
    try {
      const res = await crmApi.bulkImportContacts(rowsToValidate, true);
      setPreviewRows(res.rows || []);
    } catch {
      setPreviewRows(validateRowsLocally(rowsToValidate));
    } finally {
      setValidating(false);
    }
  };

  const handleFileSelected = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setFileName(file.name);
    const text = await file.text();
    const { rows: parsed, truncatedFrom } = parseCsvText(text, defaultCategory);
    if (parsed.length === 0) {
      setBanner({
        type: 'err',
        text: 'Não encontramos linhas preenchidas nesta planilha. Baixe o Modelo Padrão no Passo 1 e preencha a partir da linha 2.',
      });
      setRawRows([]);
      setPreviewRows([]);
      return;
    }

    let notice: string | undefined;
    if (truncatedFrom) {
      notice = `Sua planilha possui ${truncatedFrom} linhas. Carregamos as primeiras ${MAX_BATCH_ROWS} linhas (limite por lote) para conferência segura.`;
      setBanner({ type: 'err', text: notice });
    }

    setRawRows(parsed);
    await runValidation(parsed, notice);
  };

  const handleInlineChange = (idx: number, field: keyof BulkContactImportRowInput, value: string) => {
    const updated = [...rawRows];
    updated[idx] = { ...updated[idx], [field]: value };
    setRawRows(updated);
    setPreviewRows(validateRowsLocally(updated));
  };

  const validRowsForSave = rawRows.filter((_, idx) => previewRows[idx]?.status !== 'ERROR');
  const errorCount = previewRows.filter((r) => r.status === 'ERROR').length;

  const handleConfirmImport = async () => {
    if (validRowsForSave.length === 0) {
      setBanner({ type: 'err', text: 'Corrija ao menos uma linha antes de gravar os cadastros.' });
      return;
    }
    setSaving(true);
    setBanner(null);
    try {
      const res = await crmApi.bulkImportContacts(validRowsForSave, false);
      setPreviewRows(res.rows || []);
      const skipped = res.error_rows || 0;
      setBanner({
        type: 'ok',
        text:
          skipped > 0
            ? `${res.created_count} cadastro(s) gravados com sucesso! (${skipped} linha(s) com CPF/CNPJ duplicado ou inválido foram ignoradas sem travar o lote).`
            : `Pronto! ${res.created_count} cadastro(s) foram gravados com sucesso no sistema.`,
      });
      if (res.created_count > 0) {
        setTimeout(() => {
          onImported();
          if (skipped === 0) onClose();
        }, 1300);
      }
    } catch (err: any) {
      setBanner({
        type: 'err',
        text: err?.message || 'Não foi possível gravar a planilha. Confira os dados e tente novamente.',
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 backdrop-blur-sm p-4 overflow-y-auto">
      <div className="bg-white border border-[#E2E8F0] rounded-3xl w-full max-w-5xl shadow-2xl overflow-hidden max-h-[92vh] flex flex-col">
        {/* Cabeçalho */}
        <div className="px-6 py-4 bg-[#F8FAFC] border-b border-[#E2E8F0] flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-2xl bg-emerald-50 border border-emerald-200 flex items-center justify-center text-emerald-700">
              <FileSpreadsheet size={20} />
            </div>
            <div>
              <h2 className="text-base font-extrabold text-[#0F172A]">
                Importador Guiado de Planilhas (Conferência Passo a Passo)
              </h2>
              <p className="text-xs text-[#64748B]">
                Aceita CSV separado por ponto e vírgula (;) ou vírgula (,), até {MAX_BATCH_ROWS} linhas por lote, com conferência linha por linha.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-xl text-[#64748B] hover:text-[#0F172A] hover:bg-slate-100"
          >
            <X size={20} />
          </button>
        </div>

        {/* Corpo */}
        <div className="p-6 overflow-y-auto flex-1 space-y-5">
          {banner && (
            <div
              className={`p-3.5 rounded-2xl text-xs font-bold border ${
                banner.type === 'ok'
                  ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                  : 'bg-red-50 text-red-700 border-red-200'
              }`}
            >
              {banner.text}
            </div>
          )}

          {/* Passos 1 e 2 */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="p-4 rounded-2xl bg-[#F8FAFC] border border-[#E2E8F0] flex flex-col justify-between gap-3">
              <div>
                <span className="inline-block px-2.5 py-0.5 rounded-full bg-amber-100 text-[#8B6508] text-[10px] font-extrabold uppercase mb-1.5">
                  Passo 1 • Modelo Padrão
                </span>
                <h3 className="text-sm font-extrabold text-[#0F172A]">Baixe a planilha modelo pronta</h3>
                <p className="text-xs text-[#64748B] mt-0.5">
                  Abre direto no Excel ou Google Planilhas com colunas claras (inclui PIS/NIS e Matrícula opcionais).
                </p>
              </div>
              <button
                type="button"
                onClick={handleDownloadTemplate}
                className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-white hover:bg-amber-50 border border-[#CBD5E1] hover:border-[#B8860B] text-xs font-extrabold text-[#0F172A] transition-all"
              >
                <Download size={15} className="text-[#B8860B]" />
                Baixar Modelo Padrão (.CSV)
              </button>
            </div>

            <div className="p-4 rounded-2xl bg-[#F8FAFC] border border-[#E2E8F0] flex flex-col justify-between gap-3">
              <div>
                <span className="inline-block px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-800 text-[10px] font-extrabold uppercase mb-1.5">
                  Passo 2 • Enviar e Conferir
                </span>
                <h3 className="text-sm font-extrabold text-[#0F172A]">Selecione sua planilha preenchida</h3>
                <p className="text-xs text-[#64748B] mt-0.5">
                  {fileName
                    ? `Arquivo carregado: ${fileName}`
                    : 'Nada é gravado ainda: primeiro mostramos a conferência linha por linha.'}
                </p>
              </div>
              <input
                ref={fileRef}
                type="file"
                accept=".csv,.txt"
                onChange={handleFileSelected}
                className="hidden"
              />
              <button
                type="button"
                onClick={() => fileRef.current?.click()}
                className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-extrabold transition-all shadow-sm"
              >
                <Upload size={15} />
                Escolher Arquivo CSV no Computador
              </button>
            </div>
          </div>

          {/* Passo 3: Conferência Linha por Linha */}
          {validating ? (
            <div className="py-10 text-center text-xs font-bold text-[#64748B] flex items-center justify-center gap-2">
              <Loader2 size={18} className="animate-spin text-[#B8860B]" />
              Conferindo linha por linha da sua planilha...
            </div>
          ) : (
            previewRows.length > 0 && (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-sm font-extrabold text-[#0F172A]">
                    Passo 3 • Conferência antes de gravar ({previewRows.length} linha(s) lidas)
                  </h3>
                  <div className="flex items-center gap-2 text-xs font-bold">
                    <span className="px-2.5 py-1 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200">
                      {validRowsForSave.length} pronta(s) para gravar
                    </span>
                    {errorCount > 0 && (
                      <span className="px-2.5 py-1 rounded-full bg-red-50 text-red-700 border border-red-200">
                        {errorCount} linha(s) com erro ou duplicidade (não travam as demais)
                      </span>
                    )}
                  </div>
                </div>

                <div className="border border-[#E2E8F0] rounded-2xl overflow-hidden">
                  <div className="overflow-x-auto max-h-72">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-[#F8FAFC] border-b border-[#E2E8F0] text-[#475569] font-extrabold uppercase text-[10px]">
                        <tr>
                          <th className="px-3 py-2.5">Linha</th>
                          <th className="px-3 py-2.5">Nome Completo *</th>
                          <th className="px-3 py-2.5">CPF / CNPJ</th>
                          <th className="px-3 py-2.5">Telefone</th>
                          <th className="px-3 py-2.5">E-mail</th>
                          <th className="px-3 py-2.5">Diagnóstico da Linha</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#E2E8F0]">
                        {previewRows.map((r, idx) => (
                          <tr
                            key={idx}
                            className={
                              r.status === 'ERROR'
                                ? 'bg-red-50/50'
                                : r.status === 'WARNING'
                                ? 'bg-amber-50/30'
                                : 'bg-white'
                            }
                          >
                            <td className="px-3 py-2 font-mono font-bold text-[#64748B]">#{r.row_number}</td>
                            <td className="px-3 py-2">
                              <input
                                type="text"
                                value={rawRows[idx]?.name || ''}
                                onChange={(e) => handleInlineChange(idx, 'name', e.target.value)}
                                placeholder="Digite o nome..."
                                className="w-full bg-white border border-[#CBD5E1] rounded-lg px-2 py-1 text-xs text-[#0F172A]"
                              />
                            </td>
                            <td className="px-3 py-2">
                              <input
                                type="text"
                                value={rawRows[idx]?.document || ''}
                                onChange={(e) => handleInlineChange(idx, 'document', e.target.value)}
                                placeholder="CPF ou CNPJ"
                                className="w-32 bg-white border border-[#CBD5E1] rounded-lg px-2 py-1 text-xs text-[#0F172A]"
                              />
                            </td>
                            <td className="px-3 py-2">
                              <input
                                type="text"
                                value={rawRows[idx]?.phone || ''}
                                onChange={(e) => handleInlineChange(idx, 'phone', e.target.value)}
                                placeholder="(DDD) Número"
                                className="w-32 bg-white border border-[#CBD5E1] rounded-lg px-2 py-1 text-xs text-[#0F172A]"
                              />
                            </td>
                            <td className="px-3 py-2">
                              <input
                                type="text"
                                value={rawRows[idx]?.email || ''}
                                onChange={(e) => handleInlineChange(idx, 'email', e.target.value)}
                                placeholder="email@exemplo.com"
                                className="w-40 bg-white border border-[#CBD5E1] rounded-lg px-2 py-1 text-xs text-[#0F172A]"
                              />
                            </td>
                            <td className="px-3 py-2">
                              {r.status === 'ERROR' ? (
                                <div className="text-red-700 font-semibold space-y-0.5">
                                  {r.errors.map((er, k) => (
                                    <div key={k} className="flex items-start gap-1">
                                      <XCircle size={13} className="shrink-0 mt-0.5" />
                                      <span>{er}</span>
                                    </div>
                                  ))}
                                </div>
                              ) : r.status === 'WARNING' ? (
                                <div className="text-amber-800 font-semibold flex flex-wrap items-center gap-1">
                                  <AlertTriangle size={13} className="shrink-0" />
                                  <span>Pronto com pendência: {r.warnings.join(', ')}</span>
                                </div>
                              ) : (
                                <span className="inline-flex items-center gap-1 text-emerald-700 font-bold">
                                  <CheckCircle2 size={13} /> Tudo certo
                                </span>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            )
          )}
        </div>

        {/* Rodapé */}
        <div className="px-6 py-4 bg-[#F8FAFC] border-t border-[#E2E8F0] flex items-center justify-between gap-3">
          <p className="text-[11px] text-[#64748B]">
            Linhas com CPF/CNPJ duplicado ou inválido são isoladas individualmente sem travar os cadastros válidos.
          </p>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2.5 rounded-xl border border-slate-200 text-xs font-bold text-slate-600 hover:bg-slate-100"
            >
              Cancelar
            </button>
            <button
              type="button"
              disabled={saving || validRowsForSave.length === 0}
              onClick={handleConfirmImport}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-gradient-to-r from-[#9A6F0B] via-[#C59B27] to-[#9A6F0B] text-white text-xs font-extrabold uppercase tracking-wider shadow-sm hover:brightness-105 disabled:opacity-50"
            >
              {saving ? <Loader2 size={14} className="animate-spin" /> : <CheckCircle2 size={14} />}
              {saving ? 'Gravando...' : `Confirmar e Gravar (${validRowsForSave.length})`}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
