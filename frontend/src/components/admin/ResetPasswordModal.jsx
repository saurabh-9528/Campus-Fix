import React, { useCallback, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import {
  AlertTriangle,
  Check,
  Copy,
  Eye,
  EyeOff,
  History,
  KeyRound,
  ShieldCheck,
  X,
} from 'lucide-react';
import { adminApi } from '../../api/admin';
import { Alert } from '../ui/Alert';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { Spinner } from '../ui/Spinner';

export const ResetPasswordModal = ({ user, initialTab = 'reset', onClose, onSuccess }) => {
  const [activeTab, setActiveTab] = useState(initialTab);
  const [mode, setMode] = useState('generate');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showNewPassword, setShowNewPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [mustChangePassword, setMustChangePassword] = useState(true);
  const [reason, setReason] = useState('');

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);
  const [successMessage, setSuccessMessage] = useState(null);
  const [generatedPassword, setGeneratedPassword] = useState(null);
  const [showGeneratedPassword, setShowGeneratedPassword] = useState(false);
  const [copiedField, setCopiedField] = useState(null);

  const [history, setHistory] = useState([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState(null);

  const handleClose = useCallback(() => {
    setNewPassword('');
    setConfirmPassword('');
    setShowNewPassword(false);
    setShowConfirmPassword(false);
    setGeneratedPassword(null);
    setShowGeneratedPassword(false);
    setCopiedField(null);
    onClose();
  }, [onClose]);

  useEffect(() => {
    return () => {
      setNewPassword('');
      setConfirmPassword('');
      setShowNewPassword(false);
      setShowConfirmPassword(false);
      setGeneratedPassword(null);
      setShowGeneratedPassword(false);
      setCopiedField(null);
    };
  }, []);

  useEffect(() => {
    const onKeyDown = (event) => {
      if (event.key === 'Escape' && !submitting) {
        handleClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [handleClose, submitting]);

  const loadHistory = useCallback(async () => {
    if (!user?.id) return;
    setHistoryLoading(true);
    setHistoryError(null);
    try {
      const data = await adminApi.getPasswordResetHistory(user.id);
      setHistory(Array.isArray(data) ? data : []);
    } catch (err) {
      setHistoryError(err.message || 'Failed to load password reset history.');
    } finally {
      setHistoryLoading(false);
    }
  }, [user?.id]);

  useEffect(() => {
    if (activeTab === 'history') {
      loadHistory();
    }
  }, [activeTab, loadHistory]);

  if (!user) return null;

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submitting) return;

    setError(null);
    setSuccessMessage(null);
    setGeneratedPassword(null);
    setShowGeneratedPassword(false);
    setCopiedField(null);

    if (mode === 'manual') {
      if (!newPassword || !newPassword.trim()) {
        setError('Password must not be empty or whitespace only.');
        return;
      }
      if (newPassword.length < 8) {
        setError('Password must be at least 8 characters.');
        return;
      }
      if (newPassword.length > 100) {
        setError('Password must be at most 100 characters.');
        return;
      }
      if (newPassword !== confirmPassword) {
        setError('Passwords do not match.');
        return;
      }
    }

    const trimmedReason = reason.trim();
    if (trimmedReason.length > 255) {
      setError('Reason must be at most 255 characters.');
      return;
    }

    setSubmitting(true);
    try {
      const payload = {
        mode,
        must_change_password: mustChangePassword,
        ...(mode === 'manual' ? { new_password: newPassword } : {}),
        ...(trimmedReason ? { reason: trimmedReason } : {}),
      };

      const result = await adminApi.resetUserPassword(user.id, payload);
      setNewPassword('');
      setConfirmPassword('');
      setShowNewPassword(false);
      setShowConfirmPassword(false);

      if (result?.temporary_password) {
        setGeneratedPassword(result.temporary_password);
        setShowGeneratedPassword(false);
        setSuccessMessage('Temporary password generated. Copy and share it securely.');
      } else {
        setSuccessMessage(`Password updated for ${user.full_name}.`);
      }

      onSuccess?.({
        user_id: result?.user_id ?? user.id,
        mode: result?.mode ?? mode,
        must_change_password: result?.must_change_password ?? mustChangePassword,
      });
    } catch (err) {
      setError(err.message || 'Failed to reset password.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleCopy = async (value, field) => {
    if (!value || !navigator.clipboard) return;
    try {
      await navigator.clipboard.writeText(value);
      setCopiedField(field);
      setTimeout(() => setCopiedField((prev) => (prev === field ? null : prev)), 2000);
    } catch {
      setError('Unable to copy to clipboard. Please copy manually.');
    }
  };

  const roleLabel = user.role === 'staff' ? 'Staff' : 'Student';

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="reset-password-modal-title"
    >
      <div className="w-full max-w-lg overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-slate-200 px-6 py-4">
          <div className="flex items-center gap-3 min-w-0">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200">
              <KeyRound className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <h2
                id="reset-password-modal-title"
                className="truncate text-base font-bold text-slate-900"
              >
                Password Management
              </h2>
              <p className="truncate text-xs text-slate-500">
                {user.full_name} · {user.email} ({roleLabel})
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleClose}
            disabled={submitting}
            className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700 disabled:opacity-50"
            aria-label="Close modal"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Tabs */}
        <div className="flex border-b border-slate-200 bg-slate-50/70 px-6">
          <button
            type="button"
            onClick={() => setActiveTab('reset')}
            className={`inline-flex items-center gap-2 border-b-2 px-1 py-3 mr-6 text-xs font-semibold transition-colors ${
              activeTab === 'reset'
                ? 'border-emerald-600 text-emerald-700'
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            <KeyRound className="h-3.5 w-3.5" />
            Reset Password
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('history')}
            className={`inline-flex items-center gap-2 border-b-2 px-1 py-3 text-xs font-semibold transition-colors ${
              activeTab === 'history'
                ? 'border-emerald-600 text-emerald-700'
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            <History className="h-3.5 w-3.5" />
            Reset History
          </button>
        </div>

        {/* Body */}
        <div className="max-h-[75vh] overflow-y-auto p-6">
          {activeTab === 'reset' ? (
            <form onSubmit={handleSubmit} className="space-y-4">
              {error && <Alert type="error" message={error} />}
              {successMessage && <Alert type="success" message={successMessage} />}

              {generatedPassword && (
                <div className="rounded-xl border border-amber-200 bg-amber-50/80 p-4 space-y-3">
                  <div className="flex items-start gap-2.5">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
                    <p className="text-xs font-medium text-amber-900 leading-relaxed">
                      Share this temporary password securely with the user. It is shown only once
                      and will be cleared when you close this dialog.
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-200 bg-white px-3 py-2">
                    <code className="text-sm font-bold tracking-wide text-slate-900 select-all break-all min-w-0 flex-1">
                      {showGeneratedPassword
                        ? generatedPassword
                        : '•'.repeat(Math.min(generatedPassword.length, 16))}
                    </code>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        onClick={() => setShowGeneratedPassword((prev) => !prev)}
                        className="h-8 px-2.5 text-xs"
                        aria-label={
                          showGeneratedPassword
                            ? 'Hide temporary password'
                            : 'Show temporary password'
                        }
                        aria-pressed={showGeneratedPassword}
                        title={showGeneratedPassword ? 'Hide password' : 'Show password'}
                      >
                        {showGeneratedPassword ? (
                          <EyeOff className="h-3.5 w-3.5" />
                        ) : (
                          <Eye className="h-3.5 w-3.5" />
                        )}
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        onClick={() => handleCopy(generatedPassword, 'generated')}
                        className="h-8 px-2.5 text-xs"
                        aria-label="Copy generated temporary password"
                      >
                        {copiedField === 'generated' ? (
                          <>
                            <Check className="mr-1 h-3.5 w-3.5 text-emerald-600" />
                            Copied
                          </>
                        ) : (
                          <>
                            <Copy className="mr-1 h-3.5 w-3.5" />
                            Copy
                          </>
                        )}
                      </Button>
                    </div>
                  </div>
                </div>
              )}

              {/* Mode Selector */}
              <div>
                <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Reset Mode
                </label>
                <div className="grid grid-cols-2 gap-2 rounded-xl bg-slate-100 p-1">
                  <button
                    type="button"
                    onClick={() => {
                      setMode('generate');
                      setNewPassword('');
                      setConfirmPassword('');
                      setShowNewPassword(false);
                      setShowConfirmPassword(false);
                      setCopiedField(null);
                      setError(null);
                    }}
                    className={`rounded-lg px-3 py-2 text-xs font-semibold transition-all ${
                      mode === 'generate'
                        ? 'bg-white text-emerald-700 shadow-xs ring-1 ring-slate-200'
                        : 'text-slate-600 hover:text-slate-900'
                    }`}
                  >
                    Generate Temporary
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setMode('manual');
                      setShowNewPassword(false);
                      setShowConfirmPassword(false);
                      setCopiedField(null);
                      setError(null);
                    }}
                    className={`rounded-lg px-3 py-2 text-xs font-semibold transition-all ${
                      mode === 'manual'
                        ? 'bg-white text-emerald-700 shadow-xs ring-1 ring-slate-200'
                        : 'text-slate-600 hover:text-slate-900'
                    }`}
                  >
                    Manual Password
                  </button>
                </div>
              </div>

              {mode === 'generate' ? (
                <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 text-xs leading-relaxed text-slate-600">
                  A cryptographically secure temporary password will be generated on the server
                  and hashed immediately. You will see it once to share with {user.full_name}.
                </div>
              ) : (
                <div className="space-y-3">
                  <div>
                    <label
                      htmlFor="admin_reset_new_password"
                      className="block text-sm font-medium text-gray-700 mb-1"
                    >
                      New Password
                    </label>
                    <div className="flex items-center gap-2">
                      <div className="relative flex-1 min-w-0">
                        <Input
                          id="admin_reset_new_password"
                          type={showNewPassword ? 'text' : 'password'}
                          autoComplete="new-password"
                          required
                          value={newPassword}
                          onChange={(e) => setNewPassword(e.target.value)}
                          placeholder="Minimum 8 characters"
                          className="pr-10"
                        />
                        <button
                          type="button"
                          onClick={() => setShowNewPassword((prev) => !prev)}
                          className="absolute inset-y-0 right-0 flex items-center px-3 text-slate-400 hover:text-slate-700 focus-visible:outline-none focus-visible:text-emerald-700"
                          aria-label={showNewPassword ? 'Hide password' : 'Show password'}
                          aria-pressed={showNewPassword}
                          title={showNewPassword ? 'Hide password' : 'Show password'}
                        >
                          {showNewPassword ? (
                            <EyeOff className="h-4 w-4" />
                          ) : (
                            <Eye className="h-4 w-4" />
                          )}
                        </button>
                      </div>
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        disabled={!newPassword}
                        onClick={() => handleCopy(newPassword, 'manual')}
                        className="h-10 shrink-0 px-3 text-xs"
                        aria-label="Copy password"
                        title="Copy password"
                      >
                        {copiedField === 'manual' ? (
                          <>
                            <Check className="mr-1 h-3.5 w-3.5 text-emerald-600" />
                            Copied
                          </>
                        ) : (
                          <>
                            <Copy className="mr-1 h-3.5 w-3.5" />
                            Copy
                          </>
                        )}
                      </Button>
                    </div>
                  </div>

                  <div>
                    <label
                      htmlFor="admin_reset_confirm_password"
                      className="block text-sm font-medium text-gray-700 mb-1"
                    >
                      Confirm New Password
                    </label>
                    <div className="relative">
                      <Input
                        id="admin_reset_confirm_password"
                        type={showConfirmPassword ? 'text' : 'password'}
                        autoComplete="new-password"
                        required
                        value={confirmPassword}
                        onChange={(e) => setConfirmPassword(e.target.value)}
                        placeholder="Re-enter new password"
                        className="pr-10"
                      />
                      <button
                        type="button"
                        onClick={() => setShowConfirmPassword((prev) => !prev)}
                        className="absolute inset-y-0 right-0 flex items-center px-3 text-slate-400 hover:text-slate-700 focus-visible:outline-none focus-visible:text-emerald-700"
                        aria-label={
                          showConfirmPassword
                            ? 'Hide confirm password'
                            : 'Show confirm password'
                        }
                        aria-pressed={showConfirmPassword}
                        title={
                          showConfirmPassword
                            ? 'Hide confirm password'
                            : 'Show confirm password'
                        }
                      >
                        {showConfirmPassword ? (
                          <EyeOff className="h-4 w-4" />
                        ) : (
                          <Eye className="h-4 w-4" />
                        )}
                      </button>
                    </div>
                  </div>
                </div>
              )}

              {/* Require change on next login */}
              <label className="flex cursor-pointer items-start gap-2.5 rounded-xl border border-slate-200 bg-slate-50/50 p-3">
                <input
                  type="checkbox"
                  checked={mustChangePassword}
                  onChange={(e) => setMustChangePassword(e.target.checked)}
                  className="mt-0.5 h-4 w-4 rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
                />
                <span className="text-xs leading-relaxed text-slate-700">
                  <span className="font-semibold text-slate-900 block">
                    Require password change on next login
                  </span>
                  User will be redirected to set a personal password before accessing their
                  portal.
                </span>
              </label>

              {/* Optional Reason */}
              <div>
                <label
                  htmlFor="admin_reset_reason"
                  className="mb-1.5 block text-xs font-semibold text-slate-700"
                >
                  Reason (Optional)
                </label>
                <input
                  id="admin_reset_reason"
                  type="text"
                  maxLength={255}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="e.g., Helpdesk verification, forgot password"
                  className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm text-slate-800 placeholder:text-slate-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500"
                />
              </div>

              <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={handleClose}
                  disabled={submitting}
                >
                  {generatedPassword ? 'Done' : 'Cancel'}
                </Button>
                <Button type="submit" variant="primary" size="sm" disabled={submitting}>
                  {submitting
                    ? 'Resetting...'
                    : mode === 'generate'
                      ? 'Generate & Reset'
                      : 'Set Password'}
                </Button>
              </div>
            </form>
          ) : (
            <div className="space-y-3">
              {historyLoading ? (
                <div className="flex justify-center py-8">
                  <Spinner size={24} />
                </div>
              ) : historyError ? (
                <Alert type="error" message={historyError} />
              ) : history.length === 0 ? (
                <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-6 text-center text-sm text-slate-500">
                  No password reset events recorded for this account.
                </div>
              ) : (
                <div className="space-y-3">
                  {history.map((entry) => (
                    <div
                      key={entry.id}
                      className="rounded-xl border border-slate-200 bg-slate-50/60 p-3.5 text-xs space-y-1.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="inline-flex items-center rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 font-semibold text-emerald-700 capitalize">
                            {entry.mode === 'generate' ? 'Generated' : 'Manual'}
                          </span>
                          <span
                            className={`inline-flex items-center rounded-full border px-2 py-0.5 font-medium ${
                              entry.must_change_password
                                ? 'border-amber-200 bg-amber-50 text-amber-800'
                                : 'border-slate-200 bg-white text-slate-600'
                            }`}
                          >
                            {entry.must_change_password
                              ? 'Change required on login'
                              : 'No forced change'}
                          </span>
                        </div>
                        <span className="font-medium text-slate-500 tabular-nums">
                          {new Date(entry.created_at).toLocaleString()}
                        </span>
                      </div>

                      <div className="flex items-center gap-1.5 text-slate-700">
                        <ShieldCheck className="h-3.5 w-3.5 text-emerald-600 shrink-0" />
                        <span>
                          By <span className="font-semibold">{entry.admin_name || 'Deleted Admin'}</span>
                          {entry.admin_email ? (
                            <span className="text-slate-500"> ({entry.admin_email})</span>
                          ) : null}
                        </span>
                      </div>

                      {entry.reason && (
                        <p className="rounded-lg border border-slate-200/80 bg-white px-2.5 py-1.5 text-slate-600 break-words">
                          Reason: {entry.reason}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              )}

              <div className="flex justify-end border-t border-slate-100 pt-4">
                <Button type="button" variant="secondary" size="sm" onClick={handleClose}>
                  Close
                </Button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>,
    document.body
  );
};
