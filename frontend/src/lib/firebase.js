import { initializeApp, getApps } from 'firebase/app';
import { getMessaging, getToken, onMessage, isSupported } from 'firebase/messaging';
import { notificationApi } from '../api/notifications';

const firebaseConfig = {
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY,
  authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN,
  projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID,
  storageBucket: import.meta.env.VITE_FIREBASE_STORAGE_BUCKET,
  messagingSenderId: import.meta.env.VITE_FIREBASE_MESSAGING_SENDER_ID,
  appId: import.meta.env.VITE_FIREBASE_APP_ID,
  vapidKey: import.meta.env.VITE_FIREBASE_VAPID_KEY,
};

const isFirebaseConfigured = Boolean(
  firebaseConfig.apiKey &&
  firebaseConfig.authDomain &&
  firebaseConfig.projectId &&
  firebaseConfig.storageBucket &&
  firebaseConfig.messagingSenderId &&
  firebaseConfig.appId &&
  firebaseConfig.vapidKey
);

let firebaseApp = null;
let messagingInstance = null;

if (isFirebaseConfigured) {
  firebaseApp = getApps().length > 0 ? getApps()[0] : initializeApp(firebaseConfig);
}

export async function initializeFirebaseMessaging() {
  if (!isFirebaseConfigured || !firebaseApp) {
    return null;
  }

  if (messagingInstance) {
    return messagingInstance;
  }

  if (typeof window === 'undefined' || typeof navigator === 'undefined') {
    return null;
  }

  try {
    const messagingSupported = await isSupported();
    if (!messagingSupported) {
      return null;
    }

    messagingInstance = getMessaging(firebaseApp);
    return messagingInstance;
  } catch (error) {
    console.warn('Firebase messaging initialization failed:', error?.message || error);
    return null;
  }
}

export function subscribeToForegroundMessages(callback) {
  if (typeof callback !== 'function' || !isFirebaseConfigured || !firebaseApp) {
    return () => { };
  }

  if (messagingInstance) {
    return onMessage(messagingInstance, (payload) => {
      callback(payload);
    });
  }

  let cancelled = false;
  let unsubscribe = () => { };

  initializeFirebaseMessaging()
    .then((messaging) => {
      if (cancelled || !messaging) {
        return;
      }
      unsubscribe = onMessage(messaging, (payload) => {
        callback(payload);
      });
    })
    .catch((error) => {
      console.warn('Failed to subscribe to foreground messages:', error?.message || error);
    });

  return () => {
    cancelled = true;
    if (typeof unsubscribe === 'function') {
      unsubscribe();
    }
  };
}

const SERVICE_WORKER_ACTIVATION_TIMEOUT_MS = 15000;

export function waitForActiveServiceWorker(
  registration,
  timeoutMs = SERVICE_WORKER_ACTIVATION_TIMEOUT_MS
) {
  if (!registration) {
    return Promise.reject(new Error('Service worker registration is unavailable.'));
  }

  if (registration.active?.state === 'activated') {
    return Promise.resolve(registration);
  }

  const worker = registration.installing || registration.waiting || registration.active;
  if (!worker) {
    return Promise.reject(new Error('No Firebase service worker instance found to activate.'));
  }

  const boundedTimeout = Math.min(Math.max(Number(timeoutMs) || 0, 1), 15000);

  return new Promise((resolve, reject) => {
    let settled = false;
    let timeoutId = null;

    const cleanup = () => {
      worker.removeEventListener('statechange', handleStateChange);
      if (timeoutId !== null) {
        clearTimeout(timeoutId);
        timeoutId = null;
      }
    };

    const settleResolve = () => {
      if (settled) return;
      settled = true;
      cleanup();
      resolve(registration);
    };

    const settleReject = (err) => {
      if (settled) return;
      settled = true;
      cleanup();
      reject(err);
    };

    const handleStateChange = () => {
      if (registration.active?.state === 'activated') {
        settleResolve();
      } else if (worker.state === 'redundant') {
        settleReject(new Error('Firebase service worker became redundant before activation.'));
      }
    };

    timeoutId = setTimeout(() => {
      settleReject(new Error('Timed out waiting for Firebase service worker to activate.'));
    }, boundedTimeout);

    worker.addEventListener('statechange', handleStateChange);

    // Re-check immediately in case state transitioned before listener attachment
    handleStateChange();
  });
}

export async function registerFirebaseServiceWorker() {
  if (!isFirebaseConfigured || !firebaseApp) {
    return null;
  }

  if (
    typeof window === 'undefined' ||
    typeof navigator === 'undefined' ||
    !('serviceWorker' in navigator) ||
    !('Notification' in window) ||
    !('PushManager' in window)
  ) {
    return null;
  }

  try {
    const messagingSupported = await isSupported();
    if (!messagingSupported) {
      return null;
    }

    const swUrl = new URL('/firebase-messaging-sw.js', window.location.origin);
    swUrl.searchParams.set('config', JSON.stringify(firebaseConfig));
    const expectedScriptUrl = swUrl.href;
    const expectedScope = `${window.location.origin}/`;

    const existing = await navigator.serviceWorker.getRegistration('/');
    const existingScriptUrl =
      existing?.active?.scriptURL ||
      existing?.waiting?.scriptURL ||
      existing?.installing?.scriptURL;

    const registration =
      existing &&
      existing.scope === expectedScope &&
      existingScriptUrl === expectedScriptUrl
        ? existing
        : await navigator.serviceWorker.register(expectedScriptUrl, { scope: '/' });

    return await waitForActiveServiceWorker(registration);
  } catch (error) {
    const safeMessage =
      error instanceof Error && error.message
        ? error.message
        : 'Failed to register Firebase service worker.';
    console.warn('Firebase service worker registration failed:', safeMessage);
    throw new Error(safeMessage);
  }
}

export async function enablePushNotifications() {
  const currentPermission =
    typeof window !== 'undefined' && 'Notification' in window
      ? Notification.permission
      : 'unsupported';

  if (!isFirebaseConfigured || !firebaseApp) {
    return {
      success: false,
      permission: currentPermission,
      message: 'Firebase push notifications are not configured.',
    };
  }

  if (
    typeof window === 'undefined' ||
    typeof navigator === 'undefined' ||
    !('serviceWorker' in navigator) ||
    !('Notification' in window) ||
    !('PushManager' in window)
  ) {
    return {
      success: false,
      permission: 'unsupported',
      message: 'Push notifications are not supported in this browser.',
    };
  }

  try {
    const messagingSupported = await isSupported();
    if (!messagingSupported) {
      return {
        success: false,
        permission: 'unsupported',
        message: 'Push notifications are not supported in this browser.',
      };
    }

    if (!firebaseConfig.vapidKey) {
      return {
        success: false,
        permission: Notification.permission,
        message: 'VAPID key is not configured.',
      };
    }

    let permission = Notification.permission;

    if (permission === 'default') {
      permission = await Notification.requestPermission();
    }

    if (permission === 'denied') {
      return {
        success: false,
        permission: 'denied',
        message: 'Notification permission was denied. Enable it in your browser settings.',
      };
    }

    if (permission !== 'granted') {
      return {
        success: false,
        permission,
        message: 'Notification permission was not granted.',
      };
    }

    const serviceWorkerRegistration = await registerFirebaseServiceWorker();
    if (!serviceWorkerRegistration) {
      return {
        success: false,
        permission,
        message: 'Failed to register Firebase service worker.',
      };
    }

    const messaging = await initializeFirebaseMessaging();
    if (!messaging) {
      return {
        success: false,
        permission,
        message: 'Failed to initialize Firebase Messaging.',
      };
    }

    const token = await getToken(messaging, {
      vapidKey: firebaseConfig.vapidKey,
      serviceWorkerRegistration,
    });

    if (!token) {
      return {
        success: false,
        permission,
        message: 'Unable to generate push notification token.',
      };
    }

    return {
      success: true,
      token,
      permission,
      message: 'Push notifications enabled.',
    };
  } catch (error) {
    return {
      success: false,
      permission:
        typeof window !== 'undefined' && 'Notification' in window
          ? Notification.permission
          : 'unsupported',
      message: error?.message || 'Failed to enable push notifications.',
    };
  }
}

export function getDeviceInfoLabel() {
  if (typeof navigator === 'undefined') {
    return null;
  }
  try {
    const platform = navigator.userAgentData?.platform || navigator.platform || '';
    const ua = navigator.userAgent || '';
    const raw = platform && ua ? `${platform} - ${ua}` : ua || platform;
    const cleaned = Array.from(raw, (ch) => {
      const code = ch.charCodeAt(0);
      return code < 32 || code === 127 ? ' ' : ch;
    })
      .join('')
      .trim();
    if (!cleaned) {
      return null;
    }
    return cleaned.slice(0, 255);
  } catch {
    return null;
  }
}

export async function getExistingPushToken() {
  if (!isFirebaseConfigured || !firebaseApp) {
    return null;
  }

  if (
    typeof window === 'undefined' ||
    typeof navigator === 'undefined' ||
    !('serviceWorker' in navigator) ||
    !('Notification' in window) ||
    !('PushManager' in window)
  ) {
    return null;
  }

  // Never trigger a permission prompt here; only retrieve when already granted
  if (Notification.permission !== 'granted') {
    return null;
  }

  try {
    const messagingSupported = await isSupported();
    if (!messagingSupported) {
      return null;
    }

    const serviceWorkerRegistration = await registerFirebaseServiceWorker();
    if (!serviceWorkerRegistration) {
      return null;
    }

    const messaging = await initializeFirebaseMessaging();
    if (!messaging || !firebaseConfig.vapidKey) {
      return null;
    }

    const token = await getToken(messaging, {
      vapidKey: firebaseConfig.vapidKey,
      serviceWorkerRegistration,
    });

    return token || null;
  } catch {
    return null;
  }
}

const LOGOUT_UNREGISTER_TIMEOUT_MS = 2500;

// Module-level in-memory sync state (never stored in localStorage/sessionStorage)
let authGeneration = 0;
let activeUserId = null;
let lastSynced = null; // { userId, token }
const inFlightByUser = new Map();

export function getPushSyncGeneration() {
  return authGeneration;
}

export function invalidatePushTokenSync() {
  authGeneration += 1;
  activeUserId = null;
  lastSynced = null;
  inFlightByUser.clear();
}

function hasAuthToken() {
  return typeof window !== 'undefined' && Boolean(localStorage.getItem('token'));
}

export async function registerSyncedPushToken({ userId, token, expectedGeneration }) {
  if (!userId || !token || !hasAuthToken()) {
    return false;
  }

  if (expectedGeneration !== undefined && expectedGeneration !== authGeneration) {
    return false;
  }

  if (activeUserId !== userId) {
    authGeneration += 1;
    activeUserId = userId;
  }

  const myGeneration = authGeneration;
  await notificationApi.registerFcmToken({
    token,
    device_info: getDeviceInfoLabel(),
  });

  if (myGeneration === authGeneration && activeUserId === userId && hasAuthToken()) {
    lastSynced = { userId, token };
  }

  return true;
}

export async function syncPushTokenForUser(user) {
  const userId = user?.id;
  if (!userId || !isFirebaseConfigured || !hasAuthToken()) {
    return false;
  }

  if (typeof window === 'undefined' || !('Notification' in window)) {
    return false;
  }

  if (Notification.permission !== 'granted') {
    return false;
  }

  if (activeUserId !== userId) {
    authGeneration += 1;
    activeUserId = userId;
  }

  const existingPromise = inFlightByUser.get(userId);
  if (existingPromise) {
    return existingPromise;
  }

  const myGeneration = authGeneration;

  const task = (async () => {
    try {
      const token = await getExistingPushToken();
      if (!token) {
        return false;
      }

      if (myGeneration !== authGeneration || activeUserId !== userId || !hasAuthToken()) {
        return false;
      }

      if (lastSynced && lastSynced.userId === userId && lastSynced.token === token) {
        return true;
      }

      await notificationApi.registerFcmToken({
        token,
        device_info: getDeviceInfoLabel(),
      });

      if (myGeneration === authGeneration && activeUserId === userId && hasAuthToken()) {
        lastSynced = { userId, token };
      }

      return true;
    } catch {
      return false;
    } finally {
      if (inFlightByUser.get(userId) === task) {
        inFlightByUser.delete(userId);
      }
    }
  })();

  inFlightByUser.set(userId, task);
  return task;
}

export async function unregisterPushTokenOnLogout() {
  const previousToken = lastSynced?.token || null;
  invalidatePushTokenSync();

  const cleanup = async () => {
    try {
      const token = previousToken || (await getExistingPushToken());
      if (token && hasAuthToken()) {
        const signal =
          typeof AbortSignal !== 'undefined' && typeof AbortSignal.timeout === 'function'
            ? AbortSignal.timeout(LOGOUT_UNREGISTER_TIMEOUT_MS)
            : undefined;
        await notificationApi.unregisterFcmToken({ token }, signal ? { signal } : {});
      }
    } catch {
      // Never block logout if backend unregister fails
    }
  };

  let timerId;
  try {
    await Promise.race([
      cleanup(),
      new Promise((resolve) => {
        timerId = setTimeout(resolve, LOGOUT_UNREGISTER_TIMEOUT_MS);
      }),
    ]);
  } finally {
    if (timerId !== undefined) {
      clearTimeout(timerId);
    }
  }
}

export { firebaseApp, firebaseConfig, isFirebaseConfigured };
