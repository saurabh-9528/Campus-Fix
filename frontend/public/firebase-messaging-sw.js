/* eslint-disable no-undef */
importScripts('https://www.gstatic.com/firebasejs/13.4.0/firebase-app-compat.js');
importScripts('https://www.gstatic.com/firebasejs/13.4.0/firebase-messaging-compat.js');

const ALLOWED_ROLES = new Set(['student', 'staff', 'admin']);
const SAFE_ID_PATTERN = /^[a-zA-Z0-9_-]+$/;

function getFirebaseConfigFromUrl() {
  try {
    const rawConfig = new URL(self.location.href).searchParams.get('config');
    if (!rawConfig) return null;

    const parsed = JSON.parse(rawConfig);
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      return null;
    }

    const requiredFields = ['apiKey', 'projectId', 'messagingSenderId', 'appId'];
    for (const field of requiredFields) {
      if (typeof parsed[field] !== 'string' || !parsed[field].trim()) {
        return null;
      }
    }

    return parsed;
  } catch {
    return null;
  }
}

function isSafeRelativePath(path) {
  if (typeof path !== 'string') return false;
  const trimmed = path.trim();
  if (!trimmed.startsWith('/') || trimmed.startsWith('//') || trimmed.includes('\\')) {
    return false;
  }
  try {
    const resolved = new URL(trimmed, self.location.origin);
    return resolved.origin === self.location.origin;
  } catch {
    return false;
  }
}

function resolveTargetPath(data) {
  if (!data || typeof data !== 'object') {
    return '/';
  }

  if (isSafeRelativePath(data.url)) {
    return data.url.trim();
  }

  const role = typeof data.role === 'string' ? data.role.trim() : '';
  const complaintId = data.complaint_id != null ? String(data.complaint_id).trim() : '';

  if (ALLOWED_ROLES.has(role) && SAFE_ID_PATTERN.test(complaintId)) {
    return `/${role}/complaints/${complaintId}`;
  }

  return '/';
}

const firebaseConfig = getFirebaseConfigFromUrl();

if (firebaseConfig) {
  if (!firebase.apps.length) {
    firebase.initializeApp(firebaseConfig);
  }

  const messaging = firebase.messaging();

  messaging.onBackgroundMessage((payload) => {
    // Prevent duplicate notifications when FCM already auto-displays a notification payload
    if (payload?.notification) {
      return;
    }

    const data = payload?.data && typeof payload.data === 'object' ? payload.data : {};
    const title =
      typeof data.title === 'string' && data.title.trim() ? data.title : 'CampusFix Update';
    const body = typeof data.body === 'string' ? data.body : '';

    return self.registration.showNotification(title, {
      body,
      icon: '/icons/icon-192.png',
      badge: '/icons/icon-192.png',
      data,
    });
  });
}

self.addEventListener('notificationclick', (event) => {
  event.notification.close();

  const rawData =
    event.notification?.data?.FCM_MSG?.data || event.notification?.data || {};
  const targetPath = resolveTargetPath(rawData);
  const targetUrl = new URL(targetPath, self.location.origin).href;

  event.waitUntil(
    (async () => {
      const windowClients = await self.clients.matchAll({
        type: 'window',
        includeUncontrolled: true,
      });

      const exactMatch = windowClients.find((client) => client.url === targetUrl);
      const sameOriginClient =
        exactMatch ||
        windowClients.find((client) => client.url.startsWith(self.location.origin));

      if (sameOriginClient) {
        if ('focus' in sameOriginClient) {
          await sameOriginClient.focus();
        }
        if (sameOriginClient.url !== targetUrl && 'navigate' in sameOriginClient) {
          await sameOriginClient.navigate(targetUrl);
        }
        return;
      }

      if (self.clients.openWindow) {
        await self.clients.openWindow(targetUrl);
      }
    })()
  );
});
