// src/components/chat/chatSettings.jsx
import React, { useState } from 'react';
import { Button } from '../ui/button';
import { Input } from '../ui/input';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../ui/card';
import { ScrollArea } from '../ui/scroll-area';
import { Alert, AlertDescription } from '../ui/alert';
import { 
  ArrowLeft, 
  Key, 
  User, 
  Monitor,
  Eye,
  EyeOff,
  Check,
  AlertTriangle
} from 'lucide-react';
import Profile from '../../pages/dashboard/profile';
import Sessions from '../../pages/dashboard/sessions';

const ChatSettings = ({ onBack }) => {
  const [apiKeys, setApiKeys] = useState({
    openai: '',
    google: '',
    anthropic: ''
  });
  const [showApiKeys, setShowApiKeys] = useState({
    openai: false,
    google: false,
    anthropic: false
  });
  const [savedKeys, setSavedKeys] = useState({
    openai: false,
    google: false,
    anthropic: false
  });

  const handleApiKeyChange = (provider, value) => {
    setApiKeys(prev => ({
      ...prev,
      [provider]: value
    }));
    setSavedKeys(prev => ({
      ...prev,
      [provider]: false
    }));
  };

  const handleSaveApiKey = (provider) => {
    if (apiKeys[provider].trim()) {
      localStorage.setItem(`apiKey_${provider}`, apiKeys[provider]);
      setSavedKeys(prev => ({
        ...prev,
        [provider]: true
      }));
      setTimeout(() => {
        setSavedKeys(prev => ({
          ...prev,
          [provider]: false
        }));
      }, 2000);
    }
  };

  const toggleShowApiKey = (provider) => {
    setShowApiKeys(prev => ({
      ...prev,
      [provider]: !prev[provider]
    }));
  };

  const apiProviders = [
    {
      id: 'openai',
      name: 'OpenAI',
      description: 'For GPT-4, GPT-3.5, and other OpenAI models',
      placeholder: 'sk-...',
      website: 'https://platform.openai.com/api-keys'
    },
    {
      id: 'google',
      name: 'Google AI',
      description: 'For Gemini Pro and other Google AI models',
      placeholder: 'AIza...',
      website: 'https://makersuite.google.com/app/apikey'
    },
    {
      id: 'anthropic',
      name: 'Anthropic',
      description: 'For Claude 3 and other Anthropic models',
      placeholder: 'sk-ant-...',
      website: 'https://console.anthropic.com/account/keys'
    }
  ];

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="border-b p-4">
        <div className="flex items-center space-x-4">
          <Button variant="ghost" size="sm" onClick={onBack}>
            <ArrowLeft className="h-4 w-4 mr-2" />
           
          </Button>
          <div>
            <h1 className="text-xl font-semibold">Settings</h1>
            <p className="text-sm text-muted-foreground">
              Manage your account, sessions, and API configuration
            </p>
          </div>
        </div>
      </div>

      {/* Content - Two Row Layout */}
      <div className="flex-1 p-6 space-y-6 overflow-auto">
        
        {/* First Row - Account and Sessions */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          
          {/* Account Section */}
          <Card className="flex flex-col h-[400px]">
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center text-lg">
                <User className="h-5 w-5 mr-2" />
                Account Details
              </CardTitle>
              <CardDescription>
                Your profile and account information
              </CardDescription>
            </CardHeader>
            <CardContent className="flex-1 overflow-hidden">
              <ScrollArea className="h-full pr-4">
                <Profile />
              </ScrollArea>
            </CardContent>
          </Card>

          {/* Sessions Section */}
          <Card className="flex flex-col h-[400px]">
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center text-lg">
                <Monitor className="h-5 w-5 mr-2" />
                Active Sessions
              </CardTitle>
              <CardDescription>
                Manage your login sessions and devices
              </CardDescription>
            </CardHeader>
            <CardContent className="flex-1 overflow-hidden">
              <ScrollArea className="h-full pr-4">
                <Sessions />
              </ScrollArea>
            </CardContent>
          </Card>
        </div>

        {/* Second Row - API Keys */}
        <Card>
          <CardHeader className="pb-4">
            <div className="flex items-center space-x-2 mb-2">
              <Key className="h-5 w-5" />
              <CardTitle className="text-lg">API Configuration</CardTitle>
            </div>
            <CardDescription>
              Configure your API keys to use different AI models. Keys are stored securely and only used for your requests.
            </CardDescription>
            
            <Alert>
              <AlertTriangle className="h-4 w-4" />
              <AlertDescription>
                Your API keys are stored locally and never shared. You'll be charged directly by the provider based on usage.
              </AlertDescription>
            </Alert>
          </CardHeader>
          
          <CardContent>
            <div className="space-y-6">
              {apiProviders.map((provider) => (
                <div key={provider.id} className="space-y-3">
                  {/* Provider Header */}
                  <div className="flex items-center justify-between">
                    <div>
                      <h3 className="font-semibold">{provider.name}</h3>
                      <p className="text-sm text-muted-foreground">{provider.description}</p>
                    </div>
                    {savedKeys[provider.id] && (
                      <div className="flex items-center space-x-1 text-green-600">
                        <Check className="h-4 w-4" />
                        <span className="text-sm font-medium">Saved</span>
                      </div>
                    )}
                  </div>
                  
                  {/* API Key Input Row */}
                  <div className="flex items-center space-x-3">
                    <div className="flex-1 relative">
                      <Input
                        type={showApiKeys[provider.id] ? "text" : "password"}
                        placeholder={provider.placeholder}
                        value={apiKeys[provider.id]}
                        onChange={(e) => handleApiKeyChange(provider.id, e.target.value)}
                        className="pr-10"
                      />
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        className="absolute right-0 top-0 h-full px-3 hover:bg-transparent"
                        onClick={() => toggleShowApiKey(provider.id)}
                      >
                        {showApiKeys[provider.id] ? (
                          <EyeOff className="h-4 w-4" />
                        ) : (
                          <Eye className="h-4 w-4" />
                        )}
                      </Button>
                    </div>
                    
                    <Button 
                      onClick={() => handleSaveApiKey(provider.id)}
                      disabled={!apiKeys[provider.id].trim()}
                      variant={savedKeys[provider.id] ? "outline" : "default"}
                      className="min-w-[100px]"
                    >
                      {savedKeys[provider.id] ? (
                        <>
                          <Check className="h-3 w-3 mr-1" />
                          Saved
                        </>
                      ) : (
                        'Save'
                      )}
                    </Button>
                    
                    <Button
                      variant="outline"
                      size="sm"
                      asChild
                    >
                      <a 
                        href={provider.website} 
                        target="_blank" 
                        rel="noopener noreferrer"
                        className="text-xs"
                      >
                        Get Key
                      </a>
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
};

export default ChatSettings;
