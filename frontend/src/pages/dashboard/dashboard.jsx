// src/pages/dashboard/dashboard.jsx
import React, { useState, useEffect } from 'react';
import { useAuth } from '../../contexts/authContext';
import { useUserPreferences } from '../../contexts/userPreferencesContext';
import { Alert, AlertDescription } from '../../components/ui/alert';
import { ThemeToggle } from '../../components/ui/themeToggle'; // ✅ Added
import { Button } from '../../components/ui/button'; // ✅ Added
import { LogOut, User, Menu } from 'lucide-react'; // ✅ Added
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
  DropdownMenuSeparator
} from '../../components/ui/dropdown-menu'; // ✅ Added
import { chatService } from '../../services/chatService';
import ChatSidebar from '../../components/chat/chatSidebar';
import ChatMessages from '../../components/chat/chatMessages';
import ChatWelcome from '../../components/chat/chatWelcome';
import ChatSettings from '../../components/chat/chatSettings';

const Dashboard = () => {
  const { user, logout, logoutAll } = useAuth(); // ✅ Added logout functions
  const { sidebarCollapsed, setSidebarCollapsed } = useUserPreferences(); // ✅ Added setSidebarCollapsed
  
  // UI State
  const [activeView, setActiveView] = useState('chat'); // 'chat' or 'settings'
  const [selectedChatId, setSelectedChatId] = useState(null);
  
  // Chat State
  const [messages, setMessages] = useState([]);
  const [inputMessage, setInputMessage] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState('');
  
  // Model Configuration
  const [selectedModel, setSelectedModel] = useState('gpt-4o');
  const [apiKeys, setApiKeys] = useState({});

  // ✅ Added logout handlers
  const handleLogout = async () => {
    try {
      await logout();
    } catch (error) {
      console.error('Logout error:', error);
    }
  };

  const handleLogoutAll = async () => {
    try {
      await logoutAll();
    } catch (error) {
      console.error('Logout all error:', error);
    }
  };

  // Load saved API keys on mount
  useEffect(() => {
    const savedKeys = {
      openai: localStorage.getItem('apiKey_openai') || '',
      google: localStorage.getItem('apiKey_google') || '',
      anthropic: localStorage.getItem('apiKey_anthropic') || ''
    };
    setApiKeys(savedKeys);
  }, []);

  // Check if current model requires API key
  const getModelProvider = (modelId) => {
    const modelMap = {
      'gpt-4o': 'openai',
      'gpt-3.5-turbo': 'openai',
      'gemini-pro': 'google',
      'claude-3-opus': 'anthropic',
      'mistral': null, // Local model, no API key needed
    };
    return modelMap[modelId];
  };

  const hasRequiredApiKey = () => {
    const provider = getModelProvider(selectedModel);
    return !provider || apiKeys[provider];
  };

  // Mock session ID for demo
  const sessionId = user?.session_id || 'demo-session-123';

  const handleNewChat = () => {
    const newChatId = 'new-chat-' + Date.now();
    setSelectedChatId(newChatId);
    setMessages([
      {
        id: '1',
        role: 'assistant',
        content: `# Hello! I'm your AI assistant 🤖

I'm ready to help you with:

- **Programming** and software development
- **Writing** and content creation  
- **Data analysis** and research
- **Problem solving** and brainstorming
- **Learning** new topics and concepts

What would you like to work on today?`,
        timestamp: new Date().toISOString()
      }
    ]);
    setActiveView('chat');
    setError('');
  };

  const handleSelectChat = (chatId) => {
    setSelectedChatId(chatId);
    setActiveView('chat');
    
    // Mock loading different chat conversations based on chatId
    const mockConversations = {
      '1': [
        {
          id: '1',
          role: 'user',
          content: 'Can you help me with React component optimization techniques?',
          timestamp: new Date(Date.now() - 300000).toISOString()
        },
        {
          id: '2',
          role: 'assistant',
          content: `# React Component Optimization

Here are some key strategies to optimize your React components:

## 1. **Use React.memo**
\`\`\`jsx
const MyComponent = React.memo(({ prop1, prop2 }) => {
  return <div>{prop1} - {prop2}</div>;
});
\`\`\`

## 2. **Optimize with useMemo and useCallback**
\`\`\`jsx
const ExpensiveComponent = ({ items, filter }) => {
  const filteredItems = useMemo(() => 
    items.filter(item => item.includes(filter)), 
    [items, filter]
  );
  
  const handleClick = useCallback((id) => {
    // Handle click logic
  }, []);
  
  return (
    <div>
      {filteredItems.map(item => 
        <Item key={item.id} onClick={handleClick} />
      )}
    </div>
  );
};
\`\`\`

## 3. **Code Splitting**
Use React.lazy() for component-level code splitting:
\`\`\`jsx
const LazyComponent = React.lazy(() => import('./LazyComponent'));
\`\`\`

Would you like me to explain any of these techniques in more detail?`,
          timestamp: new Date(Date.now() - 240000).toISOString()
        }
      ],
      '2': [
        {
          id: '1',
          role: 'user',
          content: 'Show me how to work with pandas dataframes for data analysis',
          timestamp: new Date(Date.now() - 500000).toISOString()
        },
        {
          id: '2',
          role: 'assistant',
          content: `# Python Data Analysis with Pandas

Here's a comprehensive guide to working with pandas DataFrames:

## 1. **Creating DataFrames**
\`\`\`python
import pandas as pd
import numpy as np

# From dictionary
df = pd.DataFrame({
    'Name': ['Alice', 'Bob', 'Charlie'],
    'Age': [25, 30, 35],
    'City': ['New York', 'London', 'Tokyo']
})

# From CSV
df = pd.read_csv('data.csv')
\`\`\`

## 2. **Data Exploration**
\`\`\`python
# Basic info
df.info()
df.describe()
df.head()

# Shape and columns
print(df.shape)
print(df.columns.tolist())
\`\`\`

## 3. **Data Filtering**
\`\`\`python
# Filter by condition
young_people = df[df['Age'] < 30]

# Multiple conditions
filtered = df[(df['Age'] > 25) & (df['City'] == 'New York')]

# Using query method
result = df.query('Age > 25 and City == "New York"')
\`\`\`

## 4. **Groupby Operations**
\`\`\`python
# Group and aggregate
city_stats = df.groupby('City').agg({
    'Age': ['mean', 'count'],
    'Name': 'count'
})
\`\`\`

What specific data analysis task would you like help with?`,
          timestamp: new Date(Date.now() - 400000).toISOString()
        }
      ]
    };

    setMessages(mockConversations[chatId] || [
      {
        id: '1',
        role: 'assistant',
        content: 'This is a sample conversation. Ask me anything!',
        timestamp: new Date().toISOString()
      }
    ]);
  };

  const handleSendMessage = async () => {
    if (!inputMessage.trim() || isLoading) return;

    const newMessage = {
      id: Date.now().toString(),
      role: 'user',
      content: inputMessage,
      timestamp: new Date().toISOString()
    };

    setMessages(prev => [...prev, newMessage]);
    setInputMessage('');
    setIsLoading(true);
    setError('');

    // Simulate API delay and generate response
    setTimeout(() => {
      const responses = [
        `Thank you for your question: **"${newMessage.content}"**

This is a demo response from the ${selectedModel} model. In a real implementation, this would:

1. **Send your message** to the backend API
2. **Process it** through the selected AI model
3. **Return the response** in markdown format

## Current Configuration:
- **Model**: ${selectedModel}
- **Provider**: ${getModelProvider(selectedModel) || 'Local (Ollama)'}
- **API Key Status**: ${hasRequiredApiKey() ? '✅ Configured' : '❌ Required'}

How else can I assist you today?`,

        `I understand you're asking about: **"${newMessage.content}"**

## Here's how I can help:

### 🔍 **Analysis**
I can break down complex topics and provide detailed explanations.

### 💻 **Code Examples**
\`\`\`javascript
// Example code snippet
const handleUserInput = async (input) => {
  const response = await processWithAI(input, selectedModel);
  return response;
};
\`\`\`

### 📊 **Structured Information**
| Feature | Status | Description |
|---------|--------|-------------|
| Chat Interface | ✅ Active | Real-time messaging |
| Model Selection | ✅ Active | Multiple AI models |
| API Integration | 🔄 Demo | Backend ready |

Is there anything specific you'd like me to elaborate on?`,

        `Great question about: **"${newMessage.content}"**

Let me provide a comprehensive response:

## 🎯 **Quick Answer**
Your question touches on an important topic that requires careful consideration.

## 📖 **Detailed Explanation**
\`\`\`python
# Example implementation
def process_query(query, model_type):
    """
    Process user query with selected AI model
    """
    response = model_type.generate(
        prompt=query,
        max_tokens=500,
        temperature=0.7
    )
    return response
\`\`\`

## 🔧 **Practical Steps**
1. **First**: Understand the context
2. **Second**: Apply the right approach
3. **Third**: Validate the results

## 💡 **Additional Resources**
- Consider exploring related documentation
- Practice with similar examples
- Feel free to ask follow-up questions

What would you like to explore next?`
      ];

      const randomResponse = responses[Math.floor(Math.random() * responses.length)];

      const assistantMessage = {
        id: (Date.now() + 1).toString(),
        role: 'assistant',
        content: randomResponse,
        timestamp: new Date().toISOString()
      };

      setMessages(prev => [...prev, assistantMessage]);
      setIsLoading(false);
    }, 1000 + Math.random() * 1500); // Random delay between 1-2.5 seconds
  };

  const handleKeyPress = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSendMessage();
    }
  };

  const handleOpenSettings = () => {
    setActiveView('settings');
  };

  const handleBackToChat = () => {
    setActiveView('chat');
    // Reload API keys in case they were updated
    const updatedKeys = {
      openai: localStorage.getItem('apiKey_openai') || '',
      google: localStorage.getItem('apiKey_google') || '',
      anthropic: localStorage.getItem('apiKey_anthropic') || ''
    };
    setApiKeys(updatedKeys);
  };

  const handleModelChange = (modelId) => {
    setSelectedModel(modelId);
    setError(''); // Clear any previous errors
  };

  return (
    <div className="h-screen flex flex-col"> {/* ✅ Changed to flex-col for header */}
      {/* ✅ Added Header Controls */}
      <header className="flex-shrink-0 h-16 border-b bg-background/95 backdrop-blur supports-[backdrop-filter]:bg-background/60">
        <div className="h-full flex items-center justify-between px-4">
          {/* Left side - Collapse button */}
          <div className="flex items-center">
            <Button
              variant="ghost"
              size="icon"
              onClick={() => setSidebarCollapsed(!sidebarCollapsed)}
              className="h-10 w-10 rounded-lg"
              title="Toggle sidebar"
            >
              <Menu className="h-5 w-5" />
            </Button>
          </div>

          {/* Right side - Profile and Theme */}
          <div className="flex items-center gap-3">
            {/* Profile Dropdown */}
            {/* Right side - Profile and Theme */}
<div className="flex items-center gap-3">
  {/* Single Profile Dropdown with All Options */}
  <DropdownMenu>
    <DropdownMenuTrigger asChild>
      <Button 
        variant="ghost" 
        size="sm" 
        className="h-10 px-3 rounded-lg flex items-center gap-2"
        title="Profile & Settings"
      >
        <User className="h-4 w-4" />
        <span className="hidden sm:inline-block">
          {user?.username || 'User'}
        </span>
      </Button>
    </DropdownMenuTrigger>
    <DropdownMenuContent align="end" className="w-56">
      <DropdownMenuItem onClick={handleOpenSettings}>
        <User className="h-4 w-4 mr-2" />
        Profile 
      </DropdownMenuItem>
      <DropdownMenuSeparator />
      <DropdownMenuItem onClick={handleLogout}>
        <LogOut className="h-4 w-4 mr-2" />
        Logout
      </DropdownMenuItem>
      
    </DropdownMenuContent>
  </DropdownMenu>

  {/* Theme Toggle */}
  <ThemeToggle />
</div>


            {/* Theme Toggle */}
            {/* <ThemeToggle /> */}
          </div>
        </div>
      </header>

      {/* ✅ Main Content - Updated to flex layout with header space */}
      <div className="flex-1 flex overflow-hidden">
        {/* Sidebar */}
        <ChatSidebar
          collapsed={sidebarCollapsed}
          onNewChat={handleNewChat}
          onSelectChat={handleSelectChat}
          onOpenSettings={handleOpenSettings}
          selectedChatId={selectedChatId}
          activeView={activeView}
        />

        {/* Main Content Area */}
        <main className="flex-1 flex flex-col min-w-0">
          {activeView === 'settings' ? (
            <ChatSettings onBack={handleBackToChat} />
          ) : (
            <>
              {/* Error Alert */}
              {error && (
                <Alert variant="destructive" className="m-4 mb-0">
                  <AlertDescription>{error}</AlertDescription>
                </Alert>
              )}

              {/* Chat Content */}
              {!selectedChatId ? (
                <ChatWelcome onNewChat={handleNewChat} />
              ) : (
                // Updated to use integrated ChatMessages with ChatInput inside
                <ChatMessages 
                  messages={messages} 
                  isLoading={isLoading} 
                  user={user}
                  // Pass input props to integrated ChatInput
                  message={inputMessage || ''}
                  setMessage={setInputMessage}
                  onSend={handleSendMessage}
                  onKeyPress={handleKeyPress}
                  selectedModel={selectedModel}
                  onModelChange={handleModelChange}
                  onOpenSettings={handleOpenSettings}
                  hasApiKey={hasRequiredApiKey()}
                />
              )}
            </>
          )}
        </main>
      </div>
    </div>
  );
};

export default Dashboard;
