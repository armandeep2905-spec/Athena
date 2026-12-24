/**
 * Auth API — real DRF endpoints backed by mandatory email OTP verification.
 */

import { fetchClient } from './client';

/**
 * Step 1 (Signup): Request a 6-digit OTP for an institutional email.
 * @param {string} email
 * @param {number} institutionId
 */
export async function sendRegisterOtp(email, institutionId) {
  return fetchClient('/api/auth/register/send-otp', {
    method: 'POST',
    body: JSON.stringify({
      email,
      institution_id: institutionId,
    }),
    skipAuth: true,
  });
}

/**
 * Step 2 (Signup): Verify the 6-digit OTP and receive a short-lived server-side signup_token.
 * @param {string} email
 * @param {number} institutionId
 * @param {string} otp
 */
export async function verifyRegisterOtp(email, institutionId, otp) {
  return fetchClient('/api/auth/register/verify-otp', {
    method: 'POST',
    body: JSON.stringify({
      email,
      institution_id: institutionId,
      otp,
    }),
    skipAuth: true,
  });
}

/**
 * Step 3 (Signup): Complete registration using the verified server-side signup_token.
 * @param {{ name: string, email: string, password: string, confirmPassword: string, institutionId: number, signupToken: string }} data
 */
export async function completeRegistration(data) {
  return fetchClient('/api/auth/register/complete', {
    method: 'POST',
    body: JSON.stringify({
      name: data.name,
      email: data.email,
      password: data.password,
      confirm_password: data.confirmPassword,
      institution_id: data.institutionId,
      signup_token: data.signupToken,
    }),
    skipAuth: true,
  });
}

/**
 * Login with institutional email and password.
 * @param {string} email
 * @param {string} password
 * @returns {Promise<{ data?: { token: string, user: object }, error?: object }>}
 */
export async function login(email, password) {
  return fetchClient('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
    skipAuth: true,
  });
}

/**
 * Request a 6-digit OTP to sign in to an existing verified account.
 * @param {string} email
 */
export async function sendLoginOtp(email) {
  return fetchClient('/api/auth/login/send-otp', {
    method: 'POST',
    body: JSON.stringify({ email }),
    skipAuth: true,
  });
}

/**
 * Verify a login OTP and receive the existing DRF auth token + user.
 * @param {string} email
 * @param {string} otp
 */
export async function verifyLoginOtp(email, otp) {
  return fetchClient('/api/auth/login/verify-otp', {
    method: 'POST',
    body: JSON.stringify({ email, otp }),
    skipAuth: true,
  });
}

/**
 * Request a re-verification OTP for an existing unverified student account.
 * @param {string} email
 */
export async function sendReverifyOtp(email) {
  return fetchClient('/api/auth/verify-email/send-otp', {
    method: 'POST',
    body: JSON.stringify({ email }),
    skipAuth: true,
  });
}

/**
 * Confirm email ownership for an existing unverified student account.
 * @param {string} email
 * @param {string} otp
 */
export async function confirmReverifyEmail(email, otp) {
  return fetchClient('/api/auth/verify-email/confirm', {
    method: 'POST',
    body: JSON.stringify({ email, otp }),
    skipAuth: true,
  });
}

/**
 * Send OTP for password reset (legacy-compatible endpoint).
 * @param {string} email
 * @param {'reset_password'} purpose
 */
export async function sendOtp(email, purpose = 'reset_password') {
  return fetchClient('/api/auth/send-otp/', {
    method: 'POST',
    body: JSON.stringify({ email, purpose }),
    skipAuth: true,
  });
}

/**
 * Reset user password with verified OTP.
 * @param {{ email: string, otp: string, newPassword: string }} data
 */
export async function resetPassword({ email, otp, newPassword }) {
  return fetchClient('/api/auth/reset-password/', {
    method: 'POST',
    body: JSON.stringify({
      email,
      otp,
      new_password: newPassword,
    }),
    skipAuth: true,
  });
}

/**
 * Legacy-compatible single-call register endpoint (still requires verified OTP or signup_token).
 */
export async function register(data) {
  return fetchClient('/api/auth/register', {
    method: 'POST',
    body: JSON.stringify({
      name: data.name,
      email: data.email,
      password: data.password,
      confirm_password: data.confirmPassword,
      otp: data.otp,
      signup_token: data.signupToken,
      institution_id: data.institutionId,
    }),
    skipAuth: true,
  });
}

/**
 * Get currently authenticated student profile.
 */
export async function getProfile() {
  return fetchClient('/api/auth/me/');
}

/**
 * Update authenticated student profile (name, rollNumber).
 * @param {{ name?: string, rollNumber?: string }} data
 */
export async function updateProfile(data) {
  return fetchClient('/api/auth/me/', {
    method: 'PATCH',
    body: JSON.stringify(data),
  });
}
