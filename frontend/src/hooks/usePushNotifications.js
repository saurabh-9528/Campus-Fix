import { useCallback, useEffect, useRef, useState } from 'react';
import { isSupported as isMessagingSupported } from 'firebase/messaging';
import { useAuth } from '../context/AuthContext';
import {
  enablePushNotifications,
  getPushSyncGeneration,
  isFirebaseConfigured,
  registerSyncedPushToken,
  subscribeToForegroundMessages,
} from '../lib/firebase';

function getInitialPermission() {
  if (typeof window === 'undefined' || !('Notification' in window)) {
    return 'unsupported';
  }
  return Notification.permission;
}

function hasRequiredBrowserApis() {
  return (
    typeof window !== 'undefined' &&
    typeof navigator !== 'undefined' &&
    'serviceWorker' in navigator &&
    'Notification' in window &&
    'PushManager' in window
  );
}

export function usePushNotifications({ onForegroundMessage, enabled = true } = {}) {
  const auth = useAuth();
  const userId = auth?.user?.id ?? null;

  const [supported, setSupported] = useState(false);
  const [checkingSupport, setCheckingSupport] = useState(true);
  const [permission, setPermission] = useState(getInitialPermission);
  const [enabling, setEnabling] = useState(false);
  const [error, setError] = useState(null);
  const [statusMessage, setStatusMessage] = useState(null);

  const foregroundHandlerRef = useRef(onForegroundMessage);
  useEffect(() => {
    foregroundHandlerRef.current = onForegroundMessage;
  }, [onForegroundMessage]);

  useEffect(() => {
    let active = true;

    const checkSupport = async () => {
      if (!isFirebaseConfigured || !hasRequiredBrowserApis()) {
        if (active) {
          setSupported(false);
          setCheckingSupport(false);
        }
        return;
      }

      try {
        const messagingSupported = await isMessagingSupported();
        if (active) {
          setSupported(Boolean(messagingSupported));
          setPermission(getInitialPermission());
        }
      } catch {
        if (active) {
          setSupported(false);
        }
      } finally {
        if (active) {
          setCheckingSupport(false);
        }
      }
    };

    checkSupport();

    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!enabled || !supported || typeof foregroundHandlerRef.current !== 'function') {
      return undefined;
    }

    const unsubscribe = subscribeToForegroundMessages((payload) => {
      if (typeof foregroundHandlerRef.current === 'function') {
        foregroundHandlerRef.current(payload);
      }
    });

    return () => {
      if (typeof unsubscribe === 'function') {
        unsubscribe();
      }
    };
  }, [enabled, supported]);

  const enable = useCallback(async () => {
    if (enabling) return null;

    setEnabling(true);
    setError(null);
    setStatusMessage(null);

    const startUserId = userId;
    const startGeneration = getPushSyncGeneration();

    try {
      const result = await enablePushNotifications();
      if (result?.permission) {
        setPermission(result.permission);
      }

      if (result?.success && result?.token) {
        if (startUserId) {
          try {
            const synced = await registerSyncedPushToken({
              userId: startUserId,
              token: result.token,
              expectedGeneration: startGeneration,
            });
            if (synced) {
              setStatusMessage('Push notifications are enabled and synced for this device.');
            } else {
              setStatusMessage('Browser notification permission granted on this device.');
            }
          } catch {
            setError(
              'Browser notification permission was granted, but syncing this device with the server failed. Try refreshing the page.'
            );
          }
        } else {
          setStatusMessage('Browser notification permission granted on this device.');
        }
      } else if (result?.permission === 'denied') {
        setError(
          result.message ||
            'Notification permission was blocked. Enable it in your browser site settings.'
        );
      } else {
        setError(result?.message || 'Unable to enable push notifications.');
      }

      return result;
    } catch (err) {
      setError(err?.message || 'Failed to enable push notifications.');
      return null;
    } finally {
      setEnabling(false);
    }
  }, [enabling, userId]);

  let status = 'unavailable';
  if (!checkingSupport && supported) {
    if (permission === 'granted') {
      status = 'enabled';
    } else if (permission === 'denied') {
      status = 'blocked';
    } else if (permission === 'default') {
      status = 'off';
    }
  }

  return {
    supported,
    checkingSupport,
    permission,
    status,
    enabling,
    error,
    statusMessage,
    enable,
  };
}
