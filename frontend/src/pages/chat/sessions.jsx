// src/pages/dashboard/sessions.jsx
import React, { useState, useEffect } from 'react';
import { useAuth } from '../../contexts/authContext';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../../components/ui/card';
import { Button } from '../../components/ui/button';
import { Alert, AlertDescription } from '../../components/ui/alert';
import { Badge } from '../../components/ui/badge';
import { Monitor, Smartphone, Tablet, LogOut, Loader2, RefreshCw } from 'lucide-react';
import { authService } from '../../services/authService';

const Sessions = () => {
  const { logoutAll } = useAuth();
  const [sessions, setSessions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [refreshing, setRefreshing] = useState(false);

  // Load sessions on component mount
  useEffect(() => {
    loadSessions();
  }, []);

  const loadSessions = async () => {
    try {
      setLoading(true);
      setError('');
      const sessionData = await authService.getSessions();
      setSessions(sessionData);
    } catch (err) {
      console.error('Failed to load sessions:', err);
      setError(err.response?.data?.detail || 'Failed to load sessions');
    } finally {
      setLoading(false);
    }
  };

  const handleRefreshSessions = async () => {
    try {
      setRefreshing(true);
      setError('');
      const sessionData = await authService.getSessions();
      setSessions(sessionData);
      setMessage('Sessions refreshed successfully');
      setTimeout(() => setMessage(''), 3000);
    } catch (err) {
      console.error('Failed to refresh sessions:', err);
      setError(err.response?.data?.detail || 'Failed to refresh sessions');
    } finally {
      setRefreshing(false);
    }
  };

  const handleLogoutAll = async () => {
    try {
      setError('');
      await logoutAll();
      setMessage('Successfully logged out from all devices');
      // Refresh sessions after logout all to show updated state
      setTimeout(() => {
        loadSessions();
      }, 1000);
    } catch (err) {
      console.error('Failed to logout from all devices:', err);
      setError(err.response?.data?.detail || 'Failed to logout from all devices');
    }
  };

  const getDeviceIcon = (deviceInfo) => {
    const userAgent = deviceInfo?.user_agent?.toLowerCase() || '';
    
    if (userAgent.includes('mobile') || userAgent.includes('android') || userAgent.includes('iphone')) {
      return <Smartphone className="h-4 w-4" />;
    } else if (userAgent.includes('tablet') || userAgent.includes('ipad')) {
      return <Tablet className="h-4 w-4" />;
    }
    return <Monitor className="h-4 w-4" />;
  };

  const formatDate = (dateString) => {
    return new Date(dateString).toLocaleString();
  };

  const getDeviceTypeFromUserAgent = (userAgent) => {
    if (!userAgent) return 'Unknown Device';
    
    const ua = userAgent.toLowerCase();
    
    // Mobile devices
    if (ua.includes('mobile') || ua.includes('android')) {
      if (ua.includes('chrome')) return 'Android Chrome';
      if (ua.includes('firefox')) return 'Android Firefox';
      return 'Android Device';
    }
    
    if (ua.includes('iphone')) {
      if (ua.includes('safari')) return 'iPhone Safari';
      if (ua.includes('chrome')) return 'iPhone Chrome';
      return 'iPhone';
    }
    
    // Tablets
    if (ua.includes('ipad')) {
      return 'iPad';
    }
    
    if (ua.includes('tablet')) {
      return 'Android Tablet';
    }
    
    // Desktop browsers
    if (ua.includes('windows')) {
      if (ua.includes('chrome')) return 'Windows Chrome';
      if (ua.includes('firefox')) return 'Windows Firefox';
      if (ua.includes('edge')) return 'Windows Edge';
      return 'Windows Device';
    }
    
    if (ua.includes('mac')) {
      if (ua.includes('chrome')) return 'Mac Chrome';
      if (ua.includes('safari')) return 'Mac Safari';
      if (ua.includes('firefox')) return 'Mac Firefox';
      return 'Mac Device';
    }
    
    if (ua.includes('linux')) {
      if (ua.includes('chrome')) return 'Linux Chrome';
      if (ua.includes('firefox')) return 'Linux Firefox';
      return 'Linux Device';
    }
    
    return 'Unknown Browser';
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-64">
        <div className="text-center space-y-3">
          <Loader2 className="h-8 w-8 animate-spin mx-auto" />
          <p className="text-sm text-muted-foreground">Loading your sessions...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {/* Action Buttons */}
      <div className="flex justify-between items-center">
        <Button 
          onClick={handleRefreshSessions} 
          variant="outline" 
          size="sm"
          disabled={refreshing}
        >
          <RefreshCw className={`h-4 w-4 mr-2 ${refreshing ? 'animate-spin' : ''}`} />
          {refreshing ? 'Refreshing...' : 'Refresh'}
        </Button>
        
        <Button 
          onClick={handleLogoutAll} 
          variant="destructive" 
          size="sm"
          disabled={sessions.length === 0}
        >
          <LogOut className="h-4 w-4 mr-2" />
          Logout All
        </Button>
      </div>

      {/* Alerts */}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {message && (
        <Alert>
          <AlertDescription>{message}</AlertDescription>
        </Alert>
      )}

      {/* Sessions List */}
      <div className="space-y-3">
        {sessions.length === 0 ? (
          <Card>
            <CardContent className="pt-6">
              <div className="text-center space-y-2">
                <Monitor className="h-8 w-8 mx-auto text-muted-foreground" />
                <p className="text-center text-muted-foreground">No active sessions found</p>
                <p className="text-xs text-muted-foreground">You may have been logged out from all devices</p>
              </div>
            </CardContent>
          </Card>
        ) : (
          sessions.map((session) => (
            <Card key={session.session_id} className="p-4">
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center space-x-2">
                  {getDeviceIcon(session.device_info)}
                  <div>
                    <span className="font-medium text-sm">
                      {getDeviceTypeFromUserAgent(session.device_info?.user_agent)}
                    </span>
                    <p className="text-xs text-muted-foreground">
                      Session {session.session_id.slice(0, 8)}...
                    </p>
                  </div>
                </div>
                <Badge variant={session.is_active ? "default" : "secondary"}>
                  {session.is_active ? "Active" : "Inactive"}
                </Badge>
              </div>
              
              <div className="grid grid-cols-2 gap-3 text-sm">
                <div>
                  <p className="font-medium text-muted-foreground">IP Address</p>
                  <p>{session.ip_address}</p>
                </div>
                <div>
                  <p className="font-medium text-muted-foreground">Created</p>
                  <p>{formatDate(session.created_at)}</p>
                </div>
                <div>
                  <p className="font-medium text-muted-foreground">Expires</p>
                  <p>{formatDate(session.expires_at)}</p>
                </div>
                <div>
                  <p className="font-medium text-muted-foreground">Last Activity</p>
                  <p>{formatDate(session.last_activity)}</p>
                </div>
              </div>
              
              {session.device_info?.user_agent && (
                <div className="mt-3">
                  <p className="font-medium text-muted-foreground text-sm">User Agent</p>
                  <p className="text-xs text-muted-foreground break-all">
                    {session.device_info.user_agent}
                  </p>
                </div>
              )}
            </Card>
          ))
        )}
      </div>

      {/* Session Summary */}
      {sessions.length > 0 && (
        <div className="text-center text-xs text-muted-foreground pt-4 border-t">
          <p>
            Showing {sessions.length} session{sessions.length !== 1 ? 's' : ''} • 
            {sessions.filter(s => s.is_active).length} active • 
            {sessions.filter(s => !s.is_active).length} inactive
          </p>
        </div>
      )}
    </div>
  );
};

export default Sessions;
