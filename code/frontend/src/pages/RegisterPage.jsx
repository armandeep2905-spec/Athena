import { useState, useEffect } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import PageShell from '../components/layout/PageShell';
import Card from '../components/ui/Card';
import Input from '../components/ui/Input';
import Button from '../components/ui/Button';
import { useAuth } from '../context/AuthContext';
import { useInstitution } from '../context/InstitutionContext';
import { flattenErrors } from '../api/client';
import { sendRegisterOtp, verifyRegisterOtp } from '../api/auth';

export default function RegisterPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { completeRegistration } = useAuth();
  const { selectedInstitution, selectInstitution } = useInstitution();

  const institution = location.state?.institution || selectedInstitution;

  // Stages: 'email' -> 'otp' -> 'details'
  // The 'details' stage is strictly gated by an in-memory server-issued signupToken.
  const [step, setStep] = useState('email');
  const [email, setEmail] = useState('');
  const [otp, setOtp] = useState('');
  const [signupToken, setSignupToken] = useState('');
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');

  const [error, setError] = useState('');
  const [infoMessage, setInfoMessage] = useState('');
  const [loading, setLoading] = useState(false);
  const [resendCooldown, setResendCooldown] = useState(0);

  useEffect(() => {
    if (location.state?.institution && location.state.institution.id !== selectedInstitution?.id) {
      selectInstitution(location.state.institution);
    }
  }, [location.state?.institution, selectedInstitution?.id, selectInstitution]);

  useEffect(() => {
    if (!institution) {
      navigate('/select-institution', { replace: true });
    }
  }, [institution, navigate]);

  // Never allow entering registration details form without an in-memory backend signupToken
  useEffect(() => {
    if (step === 'details' && !signupToken) {
      setStep('email');
    }
  }, [step, signupToken]);

  useEffect(() => {
    if (resendCooldown <= 0) return;
    const timer = setInterval(() => {
      setResendCooldown((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => clearInterval(timer);
  }, [resendCooldown]);

  if (!institution) return null;

  const targetDomain = (institution.domain || institution.email_domain || '').toLowerCase().replace(/^@/, '');

  const resetVerificationState = () => {
    setOtp('');
    setSignupToken('');
    setError('');
    setInfoMessage('');
  };

  const handleEmailChange = (value) => {
    setEmail(value);
    if (signupToken || otp) {
      setSignupToken('');
      setOtp('');
    }
    setError('');
  };

  const handleSendOtp = async (e) => {
    e.preventDefault();
    if (loading) return;
    setError('');
    setInfoMessage('');

    const cleanEmail = email.trim().toLowerCase();
    if (!cleanEmail || !cleanEmail.includes('@')) {
      setError('Please enter a valid institutional email address.');
      return;
    }

    if (targetDomain) {
      const parts = cleanEmail.split('@');
      if (parts.length !== 2 || parts[1] !== targetDomain) {
        setError(`Only institutional emails ending with @${targetDomain} are allowed for ${institution.name}.`);
        return;
      }
    }

    setLoading(true);
    const res = await sendRegisterOtp(cleanEmail, institution.id);
    setLoading(false);

    if (res.error) {
      setError(flattenErrors(res.error));
      if (res.error.retry_after) {
        setResendCooldown(Math.max(1, Number(res.error.retry_after)));
      }
      return;
    }

    setEmail(cleanEmail);
    setOtp('');
    setSignupToken('');
    setStep('otp');
    setResendCooldown(res.data?.resend_cooldown || 60);
    setInfoMessage(`A 6-digit verification code has been sent to ${cleanEmail}. It expires in 5 minutes.`);
  };

  const handleResendOtp = async () => {
    if (resendCooldown > 0 || loading) return;
    setError('');
    setInfoMessage('');
    setLoading(true);

    const res = await sendRegisterOtp(email.trim().toLowerCase(), institution.id);
    setLoading(false);

    if (res.error) {
      setError(flattenErrors(res.error));
      if (res.error.retry_after) {
        setResendCooldown(Math.max(1, Number(res.error.retry_after)));
      }
      return;
    }

    setOtp('');
    setResendCooldown(res.data?.resend_cooldown || 60);
    setInfoMessage(`A new verification code has been sent to ${email}.`);
  };

  const handleVerifyOtp = async (e) => {
    e.preventDefault();
    if (loading) return;
    setError('');

    const cleanOtp = otp.trim();
    if (cleanOtp.length !== 6 || !/^\d{6}$/.test(cleanOtp)) {
      setError('Please enter the complete 6-digit verification code.');
      return;
    }

    setLoading(true);
    const res = await verifyRegisterOtp(email.trim().toLowerCase(), institution.id, cleanOtp);
    setLoading(false);

    if (res.error) {
      setError(flattenErrors(res.error));
      return;
    }

    if (!res.data?.signup_token) {
      setError('Verification could not be completed. Please try again.');
      return;
    }

    setSignupToken(res.data.signup_token);
    setInfoMessage('Email verified! Complete your profile below to create your account.');
    setStep('details');
  };

  const handleCompleteSignup = async (e) => {
    e.preventDefault();
    if (loading) return;
    setError('');

    if (!signupToken) {
      setStep('email');
      setError('Please verify your institutional email first.');
      return;
    }

    if (!name.trim()) {
      setError('Please enter your full name.');
      return;
    }

    if (password.length < 8) {
      setError('Password must be at least 8 characters long.');
      return;
    }

    if (password !== confirmPassword) {
      setError('Passwords do not match.');
      return;
    }

    setLoading(true);
    const res = await completeRegistration({
      name: name.trim(),
      email: email.trim().toLowerCase(),
      password,
      confirmPassword,
      institutionId: institution.id,
      signupToken,
    });
    setLoading(false);

    if (res.error) {
      setError(flattenErrors(res.error));
      if (res.error.detail && res.error.detail.toLowerCase().includes('verification session')) {
        resetVerificationState();
        setStep('email');
      }
      return;
    }

    setSignupToken('');
    navigate('/dashboard', { replace: true });
  };

  const steps = [
    { id: 'email', label: '1. Email' },
    { id: 'otp', label: '2. Verify OTP' },
    { id: 'details', label: '3. Account' },
  ];
  const currentIdx = steps.findIndex((s) => s.id === step);

  return (
    <PageShell showBack={true} title="Student Sign Up">
      <div className="flex justify-center py-8">
        <Card className="w-full max-w-sm p-6 sm:p-7 animate-fade-in border border-border bg-surface-raised shadow-theme-md">
          <div className="mb-5 pb-4 border-b border-border text-left">
            <div className="flex items-center justify-between gap-2 mb-2">
              <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-theme-sm text-[11px] font-mono bg-surface-alt text-secondary border border-border truncate">
                {institution.name}
              </span>
              <Link
                to="/select-institution"
                className="text-[11px] text-primary hover:underline font-mono shrink-0"
              >
                Change
              </Link>
            </div>

            <div className="flex items-center gap-1.5 mt-3 mb-3">
              {steps.map((s, idx) => (
                <div key={s.id} className="flex-1">
                  <div
                    className={`h-1 rounded-full transition-colors ${
                      idx <= currentIdx ? 'bg-primary' : 'bg-border'
                    }`}
                  />
                  <span
                    className={`block mt-1 text-[10px] font-mono ${
                      idx === currentIdx ? 'text-primary font-semibold' : 'text-muted'
                    }`}
                  >
                    {s.label}
                  </span>
                </div>
              ))}
            </div>

            <h1 className="text-base font-semibold text-on-surface">
              {step === 'email' && 'Verify Institutional Email'}
              {step === 'otp' && 'Enter Verification Code'}
              {step === 'details' && 'Create Your Account'}
            </h1>
            <p className="text-xs text-secondary mt-0.5">
              {step === 'email' &&
                (targetDomain
                  ? `Enter your @${targetDomain} email to receive a one-time code`
                  : 'Enter your institutional email to receive a one-time code')}
              {step === 'otp' && `Enter the 6-digit code sent to ${email}`}
              {step === 'details' && 'Set your full name and password to finish signing up'}
            </p>
          </div>

          {error && (
            <div className="mb-4 p-3 bg-danger-light text-danger text-xs rounded-theme-md border border-danger/30 font-mono">
              {error}
            </div>
          )}

          {infoMessage && (
            <div className="mb-4 p-3 bg-primary-light text-primary text-xs rounded-theme-md border border-primary/30 font-mono">
              {infoMessage}
            </div>
          )}

          {step === 'email' && (
            <form onSubmit={handleSendOtp} className="space-y-4">
              <Input
                label={targetDomain ? `Institutional Email (@${targetDomain})` : 'Institutional Email'}
                type="email"
                required
                autoFocus
                value={email}
                onChange={(e) => handleEmailChange(e.target.value)}
                placeholder={targetDomain ? `student@${targetDomain}` : 'student@institution.edu'}
                className="font-mono text-xs"
              />
              <Button type="submit" className="w-full h-9" loading={loading}>
                Send OTP
              </Button>
            </form>
          )}

          {step === 'otp' && (
            <form onSubmit={handleVerifyOtp} className="space-y-4">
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
                  value={otp}
                  onChange={(e) => setOtp(e.target.value.replace(/\D/g, ''))}
                  placeholder="000000"
                  className="w-full h-11 text-center font-mono text-xl tracking-[0.4em] bg-surface-alt border border-border rounded-theme-md focus:outline-none focus:ring-1 focus:ring-primary focus:border-primary text-on-surface"
                />
              </div>

              <Button type="submit" className="w-full h-9" loading={loading}>
                Verify OTP
              </Button>

              <div className="flex items-center justify-between text-xs pt-1">
                <button
                  type="button"
                  onClick={handleResendOtp}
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
                    resetVerificationState();
                    setStep('email');
                  }}
                  className="text-secondary hover:text-on-surface text-xs"
                >
                  ← Change Email
                </button>
              </div>
            </form>
          )}

          {step === 'details' && signupToken && (
            <form onSubmit={handleCompleteSignup} className="space-y-4">
              <div>
                <span className="inline-flex items-center gap-1.5 px-2 py-1 rounded-theme-sm text-[11px] font-mono bg-success-light text-success border border-success/30 w-full">
                  <span className="w-1.5 h-1.5 rounded-full bg-success shrink-0" />
                  <span className="truncate">Verified: {email}</span>
                </span>
              </div>

              <Input
                label="Full Name"
                type="text"
                required
                autoFocus
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Arman Sharma"
              />
              <Input
                label="Password"
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Minimum 8 characters"
                minLength={8}
              />
              <Input
                label="Confirm Password"
                type="password"
                required
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Re-enter your password"
                minLength={8}
              />
              <Button type="submit" className="w-full h-9 mt-1" loading={loading}>
                Create Account
              </Button>
            </form>
          )}

          <p className="mt-5 pt-4 border-t border-border text-center text-xs text-secondary">
            Already registered?{' '}
            <Link to="/login" className="text-primary hover:underline font-medium">
              Sign In →
            </Link>
          </p>
        </Card>
      </div>
    </PageShell>
  );
}
