import React from 'react';
import { Bell, BellOff, BellRing, CheckCircle2, ShieldAlert } from 'lucide-react';
import { Card, CardContent } from './Card';
import { Badge } from './Badge';
import { Button } from './Button';
import { Alert } from './Alert';
import { usePushNotifications } from '../../hooks/usePushNotifications';

const STATUS_META = {
  enabled: {
    label: 'Enabled',
    variant: 'success',
    icon: BellRing,
    iconWrap: 'bg-emerald-50 text-emerald-600 ring-1 ring-emerald-200',
  },
  off: {
    label: 'Off',
    variant: 'neutral',
    icon: Bell,
    iconWrap: 'bg-slate-100 text-slate-600 ring-1 ring-slate-200',
  },
  blocked: {
    label: 'Blocked',
    variant: 'danger',
    icon: ShieldAlert,
    iconWrap: 'bg-red-50 text-red-600 ring-1 ring-red-200',
  },
  unavailable: {
    label: 'Unavailable',
    variant: 'neutral',
    icon: BellOff,
    iconWrap: 'bg-slate-100 text-slate-500 ring-1 ring-slate-200',
  },
};

export const PushNotificationCard = () => {
  const {
    checkingSupport,
    status,
    enabling,
    error,
    statusMessage,
    enable,
  } = usePushNotifications();

  const meta = STATUS_META[status] || STATUS_META.unavailable;
  const StatusIcon = meta.icon;

  return (
    <Card className="rounded-xl border border-slate-200 bg-white shadow-sm">
      <CardContent className="p-6 pt-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-4">
          <div className="flex items-center gap-3">
            <div
              className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${meta.iconWrap}`}
            >
              <StatusIcon className="h-5 w-5" />
            </div>
            <div>
              <h3 className="text-base font-semibold text-slate-900">Push Notifications</h3>
              <p className="mt-0.5 text-xs text-slate-500">
                Receive browser alerts for complaint updates on this device.
              </p>
            </div>
          </div>

          <Badge variant={meta.variant}>
            {checkingSupport ? 'Checking...' : meta.label}
          </Badge>
        </div>

        {error && <Alert type="error" message={error} />}
        {statusMessage && (
          <div className="flex items-center gap-3 rounded-xl border border-emerald-200/80 border-l-4 border-l-emerald-600 bg-emerald-50/70 px-4 py-3.5 text-sm font-medium text-emerald-900">
            <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
            <span>{statusMessage}</span>
          </div>
        )}

        {checkingSupport ? (
          <p className="text-sm text-slate-500">Checking browser notification support...</p>
        ) : status === 'enabled' ? (
          <p className="text-xs leading-relaxed text-slate-600">
            Browser push notifications are permitted on this device. You can manage this
            permission at any time in your browser&apos;s site settings.
          </p>
        ) : status === 'off' ? (
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-sm text-slate-600">
              Push alerts are currently off for this browser. Enable them to stay notified
              when complaints are assigned or updated.
            </p>
            <Button
              type="button"
              variant="primary"
              size="sm"
              className="shrink-0"
              disabled={enabling}
              onClick={enable}
            >
              <Bell className="mr-1.5 h-3.5 w-3.5" />
              {enabling ? 'Enabling...' : 'Enable Push Notifications'}
            </Button>
          </div>
        ) : status === 'blocked' ? (
          <p className="text-sm text-slate-600">
            Notifications are blocked for this site. To turn them on, open your
            browser&apos;s site settings (lock or tune icon in the address bar), set
            Notifications to <strong>Allow</strong>, and reload the page.
          </p>
        ) : (
          <p className="text-sm text-slate-600">
            Push notifications are unavailable in this browser or context. On iOS/iPadOS,
            install CampusFix to your Home Screen first; otherwise use a modern desktop or
            Android browser over HTTPS.
          </p>
        )}
      </CardContent>
    </Card>
  );
};
