// src/pages/auth/resetPassword.jsx
import React, { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { Button } from '../../components/ui/button';
import { Input } from '../../components/ui/input';
import { Label } from '../../components/ui/label';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../../components/ui/card';
import { Alert, AlertDescription } from '../../components/ui/alert';
import { Loader2, CheckCircle, AlertCircle, Eye, EyeOff } from 'lucide-react';
import { resetPasswordSchema } from '../../utils/validator'; 
import { authService } from '../../services/authService';

const ResetPassword = () => {
  const [error, setError] = useState('');
  const [success, setSuccess] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [showNewPassword, setShowNewPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  
  const token = searchParams.get('token');

  const {
    register,
    handleSubmit,
    formState: { errors },
    watch,
  } = useForm({
    resolver: zodResolver(resetPasswordSchema),
    defaultValues: {
      token: token || '',
    },
  });

  const onSubmit = async (data) => {
    setIsLoading(true);
    setError('');
    setSuccess(false);

    console.log('Sending data to API:', {
      token: data.token,
      new_password: data.new_password ? '[HIDDEN]' : undefined,
      confirm_password: data.confirm_password ? '[HIDDEN]' : undefined
    });

    try {
      await authService.resetPassword(data.token, data.new_password);
      setSuccess(true);
      
      setTimeout(() => {
        navigate('/auth/login');
      }, 5000);
    } catch (err) {
      console.error('Reset password error:', err);
      
      let errorMessage = 'Failed to reset password. Please try again.';
      
      if (err.response?.data) {
        const { detail } = err.response.data;
        
        if (Array.isArray(detail)) {
          errorMessage = detail
            .map(error => {
              if (typeof error === 'string') return error;
              if (error.msg) return error.msg;
              if (error.message) return error.message;
              return 'Validation error';
            })
            .join(', ');
        } else if (typeof detail === 'string') {
          errorMessage = detail;
        } else if (detail && typeof detail === 'object') {
          errorMessage = JSON.stringify(detail).replace(/[{}]/g, '').replace(/"/g, '');
        }
      } else if (err.message) {
        errorMessage = err.message;
      }
      
      if (errorMessage.includes('token')) {
        errorMessage = 'Invalid or expired reset token. Please request a new password reset.';
      } else if (errorMessage.includes('password')) {
        errorMessage = 'Password does not meet requirements. Please ensure it has at least 6 characters.';
      }
      
      setError(errorMessage);
    } finally {
      setIsLoading(false);
    }
  };

  const toggleNewPasswordVisibility = () => {
    setShowNewPassword(!showNewPassword);
  };

  const toggleConfirmPasswordVisibility = () => {
    setShowConfirmPassword(!showConfirmPassword);
  };

  const showTokenField = !token;

  if (success) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background">
        <Card className="w-full max-w-md">
          <CardHeader className="text-center">
            <div className="mx-auto mb-4 flex h-16 w-16 items-center justify-center rounded-full bg-green-100 dark:bg-green-900/20">
              <CheckCircle className="h-8 w-8 text-green-600 dark:text-green-400" />
            </div>
            <CardTitle className="text-2xl text-green-600 dark:text-green-400">
              Password Changed Successfully!
            </CardTitle>
            <CardDescription className="text-base">
              Your password has been reset successfully.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-6">
            <Alert className="border-green-200 bg-green-50 dark:border-green-800 dark:bg-green-900/20">
              <CheckCircle className="h-4 w-4 text-green-600 dark:text-green-400" />
              <AlertDescription className="text-green-800 dark:text-green-200">
                Your password has been updated successfully. You can now sign in with your new password.
              </AlertDescription>
            </Alert>
            
            <div className="space-y-3">
              <Button asChild className="w-full" size="lg">
                <Link to="/auth/login">
                  <CheckCircle className="mr-2 h-4 w-4" />
                  Sign In Now
                </Link>
              </Button>
              
              <div className="text-center">
                <p className="text-sm text-muted-foreground">
                  You will be redirected automatically in 5 seconds...
                </p>
                {/* <Link 
                  to="/" 
                  className="text-sm text-primary hover:underline"
                >
                  Go to Home
                </Link> */}
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    );
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-background p-4">
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle>Reset Password</CardTitle>
          <CardDescription>
            {token 
              ? "Enter your new password below"
              : "Enter your reset token and new password"
            }
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
            {error && (
              <Alert variant="destructive">
                <AlertCircle className="h-4 w-4" />
                <AlertDescription>{error}</AlertDescription>
              </Alert>
            )}

            {showTokenField && (
              <div className="space-y-2">
                <Label htmlFor="token">Reset Token</Label>
                <Input
                  id="token"
                  type="text"
                  placeholder="Enter reset token from email"
                  {...register('token')}
                />
                {errors.token && (
                  <p className="text-sm text-destructive">
                    {errors.token.message || 'Reset token is required'}
                  </p>
                )}
              </div>
            )}

            <div className="space-y-2">
              <Label htmlFor="new_password">New Password</Label>
              <div className="relative">
                <Input
                  id="new_password"
                  type={showNewPassword ? "text" : "password"}
                  placeholder="Enter new password (min. 6 characters)"
                  {...register('new_password')}
                  className="pr-10" // Add padding for the icon
                />
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="absolute right-0 top-0 h-full px-3 py-2 hover:bg-transparent"
                  onClick={toggleNewPasswordVisibility}
                  aria-label={showNewPassword ? "Hide new password" : "Show new password"}
                >
                  {showNewPassword ? (
                    <EyeOff className="h-4 w-4 text-muted-foreground" />
                  ) : (
                    <Eye className="h-4 w-4 text-muted-foreground" />
                  )}
                </Button>
              </div>
              {errors.new_password && (
                <p className="text-sm text-destructive">
                  {errors.new_password.message || 'New password is required'}
                </p>
              )}
            </div>

            <div className="space-y-2">
              <Label htmlFor="confirm_password">Confirm New Password</Label>
              <div className="relative">
                <Input
                  id="confirm_password"
                  type={showConfirmPassword ? "text" : "password"}
                  placeholder="Confirm your new password"
                  {...register('confirm_password')}
                  className="pr-10" // Add padding for the icon
                />
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="absolute right-0 top-0 h-full px-3 py-2 hover:bg-transparent"
                  onClick={toggleConfirmPasswordVisibility}
                  aria-label={showConfirmPassword ? "Hide confirm password" : "Show confirm password"}
                >
                  {showConfirmPassword ? (
                    <EyeOff className="h-4 w-4 text-muted-foreground" />
                  ) : (
                    <Eye className="h-4 w-4 text-muted-foreground" />
                  )}
                </Button>
              </div>
              {errors.confirm_password && (
                <p className="text-sm text-destructive">
                  {errors.confirm_password.message || 'Password confirmation is required'}
                </p>
              )}
            </div>

            <div className="space-y-3">
              <Button type="submit" className="w-full" disabled={isLoading} size="lg">
                {isLoading && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                {isLoading ? 'Resetting Password...' : 'Reset Password'}
              </Button>

              <div className="text-center space-y-2">
                <p className="text-sm text-muted-foreground">
                  Remember your password?{' '}
                  <Link to="/auth/login" className="text-primary hover:underline">
                    Sign in
                  </Link>
                </p>
                <Link 
                  to="/auth/forgotPassword" 
                  className="text-sm text-muted-foreground hover:underline"
                >
                  Need a new reset link?
                </Link>
              </div>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  );
};

export default ResetPassword;
