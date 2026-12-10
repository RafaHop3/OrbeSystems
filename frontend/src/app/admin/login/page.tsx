'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { Terminal, ShieldAlert, ShieldCheck } from 'lucide-react';
import QRCode from 'qrcode';
import { PROXY_BASE_URL } from '@/lib/api';

export default function AdminLogin() {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [mfaCode, setMfaCode] = useState('');
  const [showMfaInput, setShowMfaInput] = useState(false);
  const [mfaEnroll, setMfaEnroll] = useState<{
    secret: string;
    provisioning_uri: string;
    backup_codes: string[];
    qrDataUrl: string;
  } | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const router = useRouter();

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');

    if (loading) return; // Prevent double submission
    setLoading(true);

    const trimmedPassword = password.trim();
    const trimmedMfa = mfaCode.trim();

    let success = false;
    let attempts = 0;

    while (!success) {
      attempts++;
      try {
        const res = await fetch(`${PROXY_BASE_URL}/api/auth/login`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({
            email: username,
            password: trimmedPassword,
            ...(trimmedMfa ? { mfa_code: trimmedMfa } : {}),
          }),
        });

        if (!res.ok) {
          let payloadDetail: any = null;
          try {
            const errJson = await res.json();
            payloadDetail = errJson?.detail;
          } catch {
            payloadDetail = null;
          }

          if (res.status === 403 && payloadDetail === 'MFA_REQUIRED') {
            setShowMfaInput(true);
            setError('2FA TOTP REQUIRED: ENTER 6-DIGIT AUTHENTICATOR CODE.');
            setLoading(false);
            return;
          }

          if (res.status === 403 && payloadDetail && typeof payloadDetail === 'object' && payloadDetail.code === 'MFA_ENROLLMENT_REQUIRED') {
            const qrDataUrl = await QRCode.toDataURL(payloadDetail.provisioning_uri || '');
            setMfaEnroll({
              secret: payloadDetail.secret,
              provisioning_uri: payloadDetail.provisioning_uri,
              backup_codes: Array.isArray(payloadDetail.backup_codes) ? payloadDetail.backup_codes : [],
              qrDataUrl,
            });
            setShowMfaInput(true);
            setError('');
            setLoading(false);
            return;
          }

          if (res.status === 401) {
            if (payloadDetail === 'INVALID_MFA_CODE') {
              throw new Error('INVALID OR EXPIRED 2FA CODE.');
            }
            throw new Error('ACCESS DENIED. INVALID CREDENTIALS.');
          }
          if (res.status === 429) {
            throw new Error('TOO MANY ATTEMPTS. SYSTEM LOCKED TEMPORARILY.');
          }
          throw new Error(`SERVER ERROR [${res.status}]: Connection established but access rejected.`);
        }

        const data = await res.json();
        localStorage.setItem('orbe_admin_token', data.access_token);

        success = true;
        router.push('/admin');
      } catch (err: any) {
        console.error("[LOGIN DEBUG]", { PROXY_BASE_URL, origin: window.location.origin, err });

        // If it's a manual error we threw (like ACCESS DENIED), break the loop immediately.
        if (err.message && !err.message.includes('fetch')) {
          setError(err.message);
          setLoading(false);
          return; // Break out of the loop and end process
        } else {
          setError(`NETWORK/CORS ERROR: LATEST BUILD UNREACHABLE AT ${PROXY_BASE_URL}. RETRYING [ATTEMPT ${attempts}]...`);
          // Wait 3 seconds before next loop iteration
          await new Promise(resolve => setTimeout(resolve, 3000));
        }
      }
    }

    // Note: If success=true, router.push handles navigation; this will just reset loading state cleanly if needed.
    setLoading(false);
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-6 bg-black relative overflow-hidden">
      {/* Scanline effect */}
      <div className="absolute inset-0 pointer-events-none bg-[linear-gradient(transparent_50%,rgba(0,0,0,0.25)_50%)] bg-[length:100%_4px]" />

      <div className="w-full max-w-md border border-neon-green/30 bg-black p-8 relative z-10 shadow-[0_0_20px_rgba(57,255,20,0.1)]">
        <div className="flex flex-col items-center mb-8 gap-4">
          <Terminal className="text-neon-green w-12 h-12" />
          <div className="text-center">
            <h1 className="text-xl font-bold tracking-widest text-neon-green">
              ORBE SYSTEMS
            </h1>
            <p className="text-xs text-neon-green/60 mt-1 uppercase">
              Secure Gateway Prototype
            </p>
          </div>
        </div>

        {error && (
          <div className="mb-6 p-3 border border-red-500/50 bg-red-500/10 flex items-center gap-3 text-red-500 text-xs uppercase animate-pulse">
            <ShieldAlert size={16} />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleLogin} className="space-y-6">
          <div className="space-y-2">
            <label className="text-xs uppercase text-neon-green/80 flex justify-between">
              <span>Username / Email</span>
            </label>
            <input
              type="text"
              autoFocus
              className="w-full bg-transparent border-b border-neon-green/40 px-0 py-2 text-neon-green focus:outline-none focus:border-neon-green focus:shadow-[0_1px_10px_rgba(57,255,20,0.3)] transition-all placeholder:text-neon-green/20"
              placeholder="rafael_admin or admin@inho.io"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              disabled={loading}
              required
            />
          </div>

          <div className="space-y-2">
            <label className="text-xs uppercase text-neon-green/80">
              Passphrase
            </label>
            <input
              type="password"
              className="w-full bg-transparent border-b border-neon-green/40 px-0 py-2 text-neon-green focus:outline-none focus:border-neon-green focus:shadow-[0_1px_10px_rgba(57,255,20,0.3)] transition-all placeholder:text-neon-green/20"
              placeholder="***"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={loading}
              required
            />
          </div>

          {mfaEnroll && (
            <div className="border border-neon-green/40 bg-neon-green/5 p-4 space-y-3">
              <div className="flex items-center gap-2 text-neon-green text-xs font-bold uppercase">
                <ShieldCheck size={16} />
                <span>SuperAdmin 2FA Enrollment Required</span>
              </div>
              <div className="flex flex-col items-center bg-white p-2 w-40 h-40 mx-auto">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={mfaEnroll.qrDataUrl} alt="Authenticator QR Code" className="w-full h-full" />
              </div>
              <p className="text-[10px] text-neon-green/80 font-mono break-all text-center">
                KEY: {mfaEnroll.secret}
              </p>
              {mfaEnroll.backup_codes.length > 0 && (
                <div className="border-t border-neon-green/20 pt-2">
                  <p className="text-[10px] text-neon-green/60 uppercase mb-1">Emergency Backup Codes (Save Now):</p>
                  <div className="grid grid-cols-2 gap-1 text-[10px] font-mono text-neon-green">
                    {mfaEnroll.backup_codes.map((bc) => (
                      <span key={bc}>{bc}</span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {showMfaInput && (
            <div className="space-y-2">
              <label className="text-xs uppercase text-neon-green/80">
                Authenticator 2FA Code (6 Digits or Backup)
              </label>
              <input
                type="text"
                autoFocus
                className="w-full bg-transparent border-b border-neon-green px-0 py-2 text-neon-green font-mono tracking-widest focus:outline-none focus:shadow-[0_1px_10px_rgba(57,255,20,0.3)] transition-all placeholder:text-neon-green/20"
                placeholder="000000"
                value={mfaCode}
                onChange={(e) => setMfaCode(e.target.value)}
                disabled={loading}
                required
              />
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full mt-4 border border-neon-green text-neon-green py-3 text-sm uppercase tracking-widest hover:bg-neon-green hover:text-black transition-colors disabled:opacity-50 flex justify-center"
          >
            {loading ? 'Authenticating...' : showMfaInput ? 'Verify 2FA & Override' : 'Initialize Override'}
          </button>
        </form>

        <div className="mt-8 text-center text-[10px] text-neon-green/40 uppercase">
          Unauthorised access is strictly prohibited and will be logged.
        </div>
      </div>
    </div>
  );
}
