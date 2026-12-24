import { useState, useEffect } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import PageShell from '../components/layout/PageShell';
import Card from '../components/ui/Card';
import Input from '../components/ui/Input';
import Button from '../components/ui/Button';
import { useAuth } from '../context/AuthContext';
import { flattenErrors } from '../api/client';
import {
  sendLoginOtp,
  sendOtp,
  resetPassword,
  sendReverifyOtp,
  confirmReverifyEmail,
} from '../api/auth';

export default function LoginPage() {
  // Primary login mode: 'password' | 'otp'
  const [loginMethod, setLoginMethod] = useState('password');
  // Sub-views: 'login' | 'forgot_email' | 'forgot_reset' | 'reverify_email' | 'reverify_confirm'
  const [view, setView] = useState('login');

  // Shared login state
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loginOtp, setLoginOtp] = useState('');
  const [loginOtpSent, setLoginOtpSent] = useState(false);

  // Feedback state
  const [error, setError] = useState('');
  const [errorCode, setErrorCode] = useState('');
  const [infoMessage, setInfoMessage] = useState('');
  const [successMessage, setSuccessMessage] = useState('');
  const [loading, setLoading] = useState(false);

  // Forgot password state
  const [forgotEmail, setForgotEmail] = useState('');
  const [forgotOtp, setForgotOtp] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');

  // Re-verify legacy unverified account state
  const [reverifyEmail, setReverifyEmail] = useState('');
  const [reverifyOtp, setReverifyOtp] = useState('');

  // Shared resend cooldown
  const [resendCooldown, setResendCooldown] = useState(0);

  const navigate = useNavigate();
  const location = useLocation();
  const { login, loginWithOtp } = useAuth();

  const from = location.state?.from?.pathname || '/dashboard';

  useEffect(() => {
    if (resendCooldown <= 0) return;
    const timer = setInterval(() => {
      setResendCooldown((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => clearInterval(timer);
  }, [resendCooldown]);

  const clearMessages = () => {
    setError('');
    setErrorCode('');
    setInfoMessage('');
    setSuccessMessage('');
  };

  const handleMethodChange = (method) => {
    setLoginMethod(method);
    setLoginOtp('');
    setLoginOtpSent(false);
    clearMessages();
  };

  // --- Password Login ---
  const handlePasswordLoginSubmit = async (e) => {
    e.preventDefault();
    if (loading) return;
    clearMessages();
    setLoading(true);

    const res = await login(email.trim().toLowerCase(), password);
    setLoading(false);

    if (res.error) {
      setError(flattenErrors(res.error));
      setErrorCode(res.error.code || '');
      return;
    }

    navigate(from, { replace: true });
  };

  // --- OTP Login ---
  const handleSendLoginOtp = async (e) => {
    if (e) e.preventDefault();
    if (loading) return;
    const cleanEmail = email.trim().toLowerCase();
    if (!cleanEmail || !cleanEmail.includes('@')) {
      setError('Please enter your registered institutional email.');
      return;
    }

    clearMessages();
    setLoading(true);
    const res = await sendLoginOtp(cleanEmail);
    setLoading(false);

    if (res.error) {
      setError(flattenErrors(res.error));
      if (res.error.retry_after) {
        setResendCooldown(Math.max(1, Number(res.error.retry_after)));
      }
      return;
    }

    setEmail(cleanEmail);
    setLoginOtp('');
    setLoginOtpSent(true);
    setResendCooldown(res.data?.resend_cooldown || 60);
    setInfoMessage(
      res.data?.message || 'If an eligible account exists for this email, a verification code has been sent.'
    );
  };

  const handleVerifyLoginOtp = async (e) => {
    e.preventDefault();
    if (loading) return;
    clearMessages();

    const cleanOtp = loginOtp.trim();
    if (cleanOtp.length !== 6 || !/^\d{6}$/.test(cleanOtp)) {
      setError('Please enter the complete 6-digit verification code.');
      return;
    }

    setLoading(true);
    const res = await loginWithOtp(email.trim().toLowerCase(), cleanOtp);
    setLoading(false);

    if (res.error) {
      setError(flattenErrors(res.error));
      setErrorCode(res.error.code || '');
      return;
    }

    navigate(from, { replace: true });
  };

  // --- Forgot Password ---
  const handleSendResetOtp = async (e) => {
    if (e) e.preventDefault();
    if (loading) return;
    clearMessages();
    setLoading(true);

    const cleanEmail = forgotEmail.trim().toLowerCase();
    const res = await sendOtp(cleanEmail, 'reset_password');
    setLoading(false);

    if (res.error) {
      setError(flattenErrors(res.error));
      if (res.error.retry_after) {
        setResendCooldown(Math.max(1, Number(res.error.retry_after)));
      }
      return;
    }

    setForgotEmail(cleanEmail);
    setView('forgot_reset');
    setResendCooldown(res.data?.resend_cooldown || 60);
    setInfoMessage(
      res.data?.message || 'If an account exists for this email, a password reset code has been sent.'
    );
  };

  const handleResetPasswordSubmit = async (e) => {
    e.preventDefault();
    if (loading) return;
    clearMessages();

    const cleanOtp = forgotOtp.trim();
    if (cleanOtp.length !== 6 || !/^\d{6}$/.test(cleanOtp)) {
      setError('Please enter the complete 6-digit recovery code.');
      return;
    }

    if (newPassword.length < 8) {
      setError('New password must be at least 8 characters long.');
      return;
    }

    if (newPassword !== confirmPassword) {
      setError('Passwords do not match. Please verify your new password.');
      return;
    }

    setLoading(true);
    const res = await resetPassword({
      email: forgotEmail.trim().toLowerCase(),
      otp: cleanOtp,
      newPassword,
    });
    setLoading(false);

    if (res.error) {
      setError(flattenErrors(res.error));
      return;
    }

    setEmail(forgotEmail.trim().toLowerCase());
    setPassword('');
    setForgotOtp('');
    setNewPassword('');
    setConfirmPassword('');
    setLoginMethod('password');
    setView('login');
    setSuccessMessage('Password reset successfully! Please sign in with your new credentials.');
  };

  // --- Safe Re-Verification for existing unverified accounts ---
  const handleSendReverifyOtp = async (e) => {
    if (e) e.preventDefault();
    if (loading) return;
    clearMessages();
    setLoading(true);

    const cleanEmail = reverifyEmail.trim().toLowerCase();
    const res = await sendReverifyOtp(cleanEmail);
    setLoading(false);

    if (res.error) {
      setError(flattenErrors(res.error));
      if (res.error.retry_after) {
        setResendCooldown(Math.max(1, Number(res.error.retry_after)));
      }
      return;
    }

    setReverifyEmail(cleanEmail);
    setReverifyOtp('');
    setView('reverify_confirm');
    setResendCooldown(res.data?.resend_cooldown || 60);
    setInfoMessage(
      res.data?.message || 'If an unverified student account exists for this email, a verification code has been sent.'
    );
  };

  const handleConfirmReverify = async (e) => {
    e.preventDefault();
    if (loading) return;
    clearMessages();

    const cleanOtp = reverifyOtp.trim();
    if (cleanOtp.length !== 6 || !/^\d{6}$/.test(cleanOtp)) {
      setError('Please enter the complete 6-digit verification code.');
      return;
    }

    setLoading(true);
    const res = await confirmReverifyEmail(reverifyEmail.trim().toLowerCase(), cleanOtp);
    setLoading(false);

    if (res.error) {
      setError(flattenErrors(res.error));
      return;
    }

    setEmail(reverifyEmail.trim().toLowerCase());
    setReverifyOtp('');
    setView('login');
    setSuccessMessage('Your email has been verified! You can now sign in.');
  };

  return (
    <PageShell>
      <div className="flex justify-center items-center min-h-[68vh] py-8">
        <Card className="w-full max-w-sm p-6 sm:p-7 animate-fade-in border border-border bg-surface-raised shadow-theme-md">
          <div className="text-left mb-5 pb-4 border-b border-border">
            <div className="inline-block px-2 py-0.5 rounded-theme-sm bg-surface-alt text-muted text-[11px] font-mono mb-2">
              Athena Authentication
            </div>
            <h1 className="text-lg font-semibold text-on-surface">
              {view === 'login' && 'Campus Sign In'}
              {view === 'forgot_email' && 'Reset Password'}
              {view === 'forgot_reset' && 'Create New Password'}
              {view === 'reverify_email' && 'Verify Your Email'}
              {view === 'reverify_confirm' && 'Enter Verification Code'}
            </h1>
            <p className="text-xs text-secondary mt-1">
              {view === 'login' && 'Sign in with your password or a one-time email code'}
              {view === 'forgot_email' && 'Enter your registered email to receive a recovery code'}
              {view === 'forgot_reset' && `Enter the recovery code sent to ${forgotEmail}`}
              {view === 'reverify_email' && 'Confirm ownership of your institutional email to activate sign-in'}
              {view === 'reverify_confirm' && `Enter the verification code sent to ${reverifyEmail}`}
            </p>
          </div>

          {view === 'login' && (
            <div
              role="tablist"
              aria-label="Login method"
              className="grid grid-cols-2 p-1 rounded-theme-md bg-surface-alt border border-border mb-5"
            >
              <button
                type="button"
                role="tab"
                aria-selected={loginMethod === 'password'}
                onClick={() => handleMethodChange('password')}
                className={`py-1.5 text-xs font-medium rounded-theme-sm transition-colors ${
                  loginMethod === 'password'
                    ? 'bg-surface-raised text-on-surface shadow-theme-sm border border-border'
                    : 'text-secondary hover:text-on-surface border border-transparent'
                }`}
              >
                Password
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={loginMethod === 'otp'}
                onClick={() => handleMethodChange('otp')}
                className={`py-1.5 text-xs font-medium rounded-theme-sm transition-colors ${
                  loginMethod === 'otp'
                    ? 'bg-surface-raised text-on-surface shadow-theme-sm border border-border'
                    : 'text-secondary hover:text-on-surface border border-transparent'
                }`}
              >
                Email OTP
              </button>
            </div>
          )}

          {error && (
            <div className="mb-4 p-3 bg-danger-light text-danger text-xs rounded-theme-md border border-danger/30 font-mono space-y-2">
              <p>{error}</p>
              {errorCode === 'email_not_verified' && (
                <button
                  type="button"
                  onClick={() => {
                    setReverifyEmail(email.trim().toLowerCase());
                    clearMessages();
                    setView('reverify_email');
                  }}
                  className="text-primary underline font-semibold block"
                >
                  Verify your email now →
                </button>
              )}
            </div>
          )}

          {infoMessage && (
            <div className="mb-4 p-3 bg-primary-light text-primary text-xs rounded-theme-md border border-primary/30 font-mono">
              {infoMessage}
            </div>
          )}

          {successMessage && (
            <div className="mb-4 p-3 bg-success-light text-success text-xs rounded-theme-md border border-success/30 font-mono">
              {successMessage}
            </div>
          )}

          {/* OPTION A: PASSWORD LOGIN */}
          {view === 'login' && loginMethod === 'password' && (
            <form onSubmit={handlePasswordLoginSubmit} className="space-y-4">
              <Input
                label="Institutional Email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="student@institution.edu"
                className="font-mono text-xs"
              />

              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <label htmlFor="login-password" className="text-xs font-medium text-secondary">
                    Password
                  </label>
                  <button
                    type="button"
                    onClick={() => {
                      setForgotEmail(email.trim().toLowerCase());
                      clearMessages();
                      setView('forgot_email');
                    }}
                    className="text-[11px] text-primary hover:underline"
                  >
                    Forgot password?
                  </button>
                </div>
                <Input
                  id="login-password"
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••••••"
                />
              </div>

              <Button type="submit" loading={loading} className="w-full h-9 mt-1">
                Sign In to Athena
              </Button>
            </form>
          )}

          {/* OPTION B: OTP LOGIN */}
          {view === 'login' && loginMethod === 'otp' && !loginOtpSent && (
            <form onSubmit={handleSendLoginOtp} className="space-y-4">
              <Input
                label="Registered Institutional Email"
                type="email"
                required
                autoFocus
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="student@institution.edu"
                className="font-mono text-xs"
              />

              <p className="text-[11px] text-secondary">
                We will send a 6-digit one-time code to your registered email. New accounts must sign up first.
              </p>

              <Button type="submit" loading={loading} className="w-full h-9">
                Send OTP
              </Button>
            </form>
          )}

          {view === 'login' && loginMethod === 'otp' && loginOtpSent && (
            <form onSubmit={handleVerifyLoginOtp} className="space-y-4">
              <div>
                <label className="block text-xs font-medium text-secondary mb-1.5">
                  6-Digit Login Code
                </label>
                <input
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  required
                  autoFocus
                  value={loginOtp}
                  onChange={(e) => setLoginOtp(e.target.value.replace(/\D/g, ''))}
                  placeholder="000000"
                  className="w-full h-11 text-center font-mono text-xl tracking-[0.4em] bg-surface-alt border border-border rounded-theme-md focus:outline-none focus:ring-1 focus:ring-primary focus:border-primary text-on-surface"
                />
              </div>

              <Button type="submit" loading={loading} className="w-full h-9">
                Verify &amp; Login
              </Button>

              <div className="flex items-center justify-between text-xs pt-1">
                <button
                  type="button"
                  onClick={handleSendLoginOtp}
                  disabled={resendCooldown > 0 || loading}
                  className={`text-primary hover:underline font-mono ${
                    resendCooldown > 0 ? 'opacity-50 cursor-not-allowed' : ''
                  }`}
                >
                  {resendCooldown > 0 ? `Resend in ${resendCooldown}s` : 'Resend OTP'}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setLoginOtp('');
                    setLoginOtpSent(false);
                    clearMessages();
                  }}
                  className="text-secondary hover:text-on-surface text-xs"
                >
                  ← Change Email
                </button>
              </div>
            </form>
          )}

          {/* FORGOT PASSWORD: EMAIL */}
          {view === 'forgot_email' && (
            <form onSubmit={handleSendResetOtp} className="space-y-4">
              <Input
                label="Registered Institutional Email"
                type="email"
                required
                value={forgotEmail}
                onChange={(e) => setForgotEmail(e.target.value)}
                placeholder="student@institution.edu"
                className="font-mono text-xs"
              />

              <Button type="submit" loading={loading} className="w-full h-9 mt-1">
                Send Recovery Code
              </Button>

              <div className="text-center pt-2">
                <button
                  type="button"
                  onClick={() => {
                    clearMessages();
                    setView('login');
                  }}
                  className="text-xs text-secondary hover:text-on-surface"
                >
                  ← Back to Sign In
                </button>
              </div>
            </form>
          )}

          {/* FORGOT PASSWORD: RESET */}
          {view === 'forgot_reset' && (
            <form onSubmit={handleResetPasswordSubmit} className="space-y-4">
              <div>
                <label className="block text-xs font-medium text-secondary mb-1.5">
                  6-Digit Recovery Code
                </label>
                <input
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  required
                  autoFocus
                  value={forgotOtp}
                  onChange={(e) => setForgotOtp(e.target.value.replace(/\D/g, ''))}
                  placeholder="000000"
                  className="w-full h-11 text-center font-mono text-xl tracking-[0.4em] bg-surface-alt border border-border rounded-theme-md focus:outline-none focus:ring-1 focus:ring-primary focus:border-primary text-on-surface"
                />
              </div>

              <Input
                label="New Password"
                type="password"
                required
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="Minimum 8 characters"
                minLength={8}
              />

              <Input
                label="Confirm New Password"
                type="password"
                required
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Re-enter your new password"
                minLength={8}
              />

              <Button type="submit" loading={loading} className="w-full h-9 mt-1">
                Reset Password
              </Button>

              <div className="flex items-center justify-between text-xs pt-1">
                <button
                  type="button"
                  onClick={handleSendResetOtp}
                  disabled={resendCooldown > 0 || loading}
                  className={`text-primary hover:underline font-mono ${
                    resendCooldown > 0 ? 'opacity-50 cursor-not-allowed' : ''
                  }`}
                >
                  {resendCooldown > 0 ? `Resend in ${resendCooldown}s` : 'Resend OTP'}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    clearMessages();
                    setView('forgot_email');
                  }}
                  className="text-secondary hover:text-on-surface text-xs"
                >
                  ← Change Email
                </button>
              </div>
            </form>
          )}

          {/* RE-VERIFY LEGACY UNVERIFIED ACCOUNT: EMAIL */}
          {view === 'reverify_email' && (
            <form onSubmit={handleSendReverifyOtp} className="space-y-4">
              <Input
                label="Institutional Email"
                type="email"
                required
                value={reverifyEmail}
                onChange={(e) => setReverifyEmail(e.target.value)}
                placeholder="student@institution.edu"
                className="font-mono text-xs"
              />
              <Button type="submit" loading={loading} className="w-full h-9">
                Send Verification Code
              </Button>
              <div className="text-center pt-1">
                <button
                  type="button"
                  onClick={() => {
                    clearMessages();
                    setView('login');
                  }}
                  className="text-xs text-secondary hover:text-on-surface"
                >
                  ← Back to Sign In
                </button>
              </div>
            </form>
          )}

          {/* RE-VERIFY LEGACY UNVERIFIED ACCOUNT: CONFIRM */}
          {view === 'reverify_confirm' && (
            <form onSubmit={handleConfirmReverify} className="space-y-4">
              <div>
                <label className="block text-xs font-medium text-secondary mb-1.5">
                  6-Digit Verification Code
                </label>
                <input
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  required
                  autoFocus
                  value={reverifyOtp}
                  onChange={(e) => setReverifyOtp(e.target.value.replace(/\D/g, ''))}
                  placeholder="000000"
                  className="w-full h-11 text-center font-mono text-xl tracking-[0.4em] bg-surface-alt border border-border rounded-theme-md focus:outline-none focus:ring-1 focus:ring-primary focus:border-primary text-on-surface"
                />
              </div>
              <Button type="submit" loading={loading} className="w-full h-9">
                Verify Email
              </Button>
              <div className="flex items-center justify-between text-xs pt-1">
                <button
                  type="button"
                  onClick={handleSendReverifyOtp}
                  disabled={resendCooldown > 0 || loading}
                  className={`text-primary hover:underline font-mono ${
                    resendCooldown > 0 ? 'opacity-50 cursor-not-allowed' : ''
                  }`}
                >
                  {resendCooldown > 0 ? `Resend in ${resendCooldown}s` : 'Resend OTP'}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    clearMessages();
                    setView('login');
                  }}
                  className="text-secondary hover:text-on-surface text-xs"
                >
                  ← Back to Sign In
                </button>
              </div>
            </form>
          )}

          <div className="mt-5 pt-4 border-t border-border text-center text-xs text-secondary">
            <span>New to Athena? </span>
            <Link to="/select-institution" className="text-primary hover:underline font-medium">
              Create Account →
            </Link>
          </div>
        </Card>
      </div>
    </PageShell>
  );
}
