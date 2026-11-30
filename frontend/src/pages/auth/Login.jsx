import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { Card, CardHeader, CardTitle, CardContent } from '../../components/ui/Card';
import { Input } from '../../components/ui/Input';
import { Button } from '../../components/ui/Button';
import { Alert } from '../../components/ui/Alert';

export const Login = () => {
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  
  const { login } = useAuth();
  const navigate = useNavigate();

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    setIsSubmitting(true);

    try {
      const user = await login(identifier, password);
      if ((user?.role === 'staff' || user?.role === 'student') && user?.must_change_password) {
        navigate(
          user.role === 'staff' ? '/staff/change-password' : '/student/change-password',
          { replace: true }
        );
      } else if (user?.role) {
        navigate(`/${user.role}/dashboard`);
      } else {
        setError('Unable to determine user role. Please try again.');
      }
    } catch (err) {
      setError(err?.message || 'Failed to login. Please check your credentials.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-50 py-12 px-4 sm:px-6 lg:px-8">
      <div className="max-w-md w-full space-y-8">
        <div className="text-center">
          <h2 className="mt-6 text-3xl font-extrabold text-gray-900 text-center">
            CampusFix
          </h2>
          <p className="mt-2 text-sm text-gray-600">
            Login to access your dashboard
          </p>
        </div>

        <Card>
          <CardContent className="pt-6">
            <form className="space-y-6" onSubmit={handleSubmit}>
              {error && <Alert type="error" message={error} />}
              
              <Input
                label="Email, Student/Staff ID, or Mobile Number"
                id="identifier"
                name="identifier"
                type="text"
                autoComplete="username"
                required
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                placeholder="Email, Student ID, Staff ID, or Mobile"
              />

              <Input
                label="Password"
                id="password"
                name="password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />

              <Button 
                type="submit" 
                className="w-full"
                disabled={isSubmitting}
              >
                {isSubmitting ? 'Signing in...' : 'Sign in'}
              </Button>
              
              <div className="text-xs text-center text-gray-500 mt-4">
                Accounts are managed by your campus administrator.
              </div>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  );
};
