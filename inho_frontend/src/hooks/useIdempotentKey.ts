'use client';

import { useCallback, useRef, useState } from 'react';

function generateUuidV4(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    const v = c === 'x' ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}

/**
 * Hook de Idempotência Financeira (Onda 2 — Zero-Break):
 * Mantém a mesma `Idempotency-Key` durante cliques duplos ou retentativas de rede
 * para a mesma intenção financeira, rotacionando a chave apenas após conclusão
 * bem-sucedida ou reset explícito do formulário.
 */
export function useIdempotentKey(prefix = 'inho-fin') {
  const keyRef = useRef<string>(`${prefix}-${generateUuidV4()}`);
  const inFlightRef = useRef<boolean>(false);
  const [currentKey, setCurrentKey] = useState<string>(keyRef.current);

  const getKey = useCallback((): string => {
    if (!keyRef.current) {
      keyRef.current = `${prefix}-${generateUuidV4()}`;
      setCurrentKey(keyRef.current);
    }
    return keyRef.current;
  }, [prefix]);

  const rotateKey = useCallback((): string => {
    const next = `${prefix}-${generateUuidV4()}`;
    keyRef.current = next;
    setCurrentKey(next);
    return next;
  }, [prefix]);

  const executeIdempotent = useCallback(
    async <T>(action: (idempotencyKey: string) => Promise<T>): Promise<T> => {
      const activeKey = getKey();
      inFlightRef.current = true;
      try {
        const result = await action(activeKey);
        // Sucesso confirmado: prepara nova chave limpa para a próxima operação distinta
        rotateKey();
        return result;
      } finally {
        inFlightRef.current = false;
      }
    },
    [getKey, rotateKey]
  );

  return {
    idempotencyKey: currentKey,
    getKey,
    rotateKey,
    executeIdempotent,
  };
}
