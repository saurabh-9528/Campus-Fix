import React from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { FullPageSpinner } from '../ui/Spinner';

const CHANGE_PASSWORD_PATHS = new Set([
  '/change-password',
  '/staff/change-password',
  '/student/change-password',
]);

const getChangePasswordPath = (role) =>
  role === 'student' ? '/student/change-password' : '/staff/change-password';

export const ProtectedRoute = ({ allowedRoles = [] }) => {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return <FullPageSpinner />;
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  const roles = Array.isArray(allowedRoles) ? allowedRoles : [];
  if (roles.length > 0 && !roles.includes(user.role)) {
    // Redirect user to their respective dashboard if they try to access unauthorized route
    return <Navigate to={`/${user.role}/dashboard`} replace />;
  }

  const requiresForcedChange = user.role === 'staff' || user.role === 'student';
  const isOnChangePasswordPage = CHANGE_PASSWORD_PATHS.has(location.pathname);

  if (requiresForcedChange && user.must_change_password && !isOnChangePasswordPage) {
    return <Navigate to={getChangePasswordPath(user.role)} replace />;
  }

  if (requiresForcedChange && !user.must_change_password && isOnChangePasswordPage) {
    return <Navigate to={`/${user.role}/dashboard`} replace />;
  }

  return <Outlet />;
};
