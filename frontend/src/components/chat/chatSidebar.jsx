// src/components/chat/chatSidebar.jsx
import React, { useState } from 'react';
import { Button } from '../ui/button';
import { ScrollArea } from '../ui/scroll-area';
import { 
  MessageCircle, 
  Settings, 
  Plus,
  Clock
} from 'lucide-react';

const ChatSidebar = ({ 
  collapsed, 
  onNewChat, 
  onSelectChat, 
  onOpenSettings, 
  selectedChatId,
  activeView 
}) => {
  // Helper function to truncate titles
  const truncateTitle = (title, maxWords = 3) => {
    const words = title.split(' ');
    if (words.length <= maxWords) {
      return title;
    }
    return words.slice(0, maxWords).join(' ') + ' ...';
  };

  // Dummy chat history data
  const [chatHistory] = useState([
    {
      id: '1',
      title: 'React Component Optimization Techniques and Best Practices',
      timestamp: '2 hours ago',
      messageCount: 15
    },
    {
      id: '2',
      title: 'Python Data Analysis with Pandas and NumPy Tutorial',
      timestamp: '1 day ago',
      messageCount: 8
    },
    {
      id: '3',
      title: 'Next.js App Router and Server Components Guide',
      timestamp: '2 days ago',
      messageCount: 22
    },
    {
      id: '4',
      title: 'Database Schema Design and Optimization Strategies',
      timestamp: '3 days ago',
      messageCount: 12
    },
    {
      id: '5',
      title: 'Machine Learning Model Training and Deployment',
      timestamp: '5 days ago',
      messageCount: 31
    },
    {
      id: '6',
      title: 'API Design Patterns and RESTful Architecture',
      timestamp: '1 week ago',
      messageCount: 18
    },
    {
      id: '7',
      title: 'Docker Containerization and Microservices Setup',
      timestamp: '1 week ago',
      messageCount: 9
    },
    {
      id: '8',
      title: 'TypeScript Advanced Types and Generic Programming',
      timestamp: '2 weeks ago',
      messageCount: 25
    }
  ]);

  if (collapsed) {
    return (
      <div className="w-16 border-r bg-muted/20 p-3 space-y-3">
        <Button
          variant="ghost"
          size="icon"
          onClick={onNewChat}
          className="w-full h-10 rounded-xl hover:bg-muted/60 transition-all duration-200"
          title="New Chat"
        >
          <Plus className="h-4 w-4" />
        </Button>
        <Button
          variant="ghost"
          size="icon"
          onClick={() => onOpenSettings()}
          className="w-full h-10 rounded-xl hover:bg-muted/60 transition-all duration-200"
          title="Settings"
        >
          <Settings className="h-4 w-4" />
        </Button>
      </div>
    );
  }

  return (
    <div className="w-80 border-r bg-muted/20 flex flex-col">
      {/* New Chat Button */}
      <div className="p-6 pb-4 border-b border-border/50">
        <Button 
          onClick={onNewChat} 
          className="w-full h-11 rounded-xl font-medium shadow-sm hover:shadow-md transition-all duration-200"
        >
          <Plus className="h-4 w-4 mr-2" />
          New Chat
        </Button>
      </div>

      {/* Chat History */}
      <div className="flex-1 flex flex-col min-h-0">
        <div className="px-6 py-4 pb-3">
          <h3 className="font-semibold text-sm flex items-center text-foreground/80">
            <MessageCircle className="h-4 w-4 mr-2" />
            Chat History
          </h3>
        </div>
        
        <ScrollArea className="flex-1 px-3">
          {/* ✅ Reduced spacing from space-y-2 to space-y-1 */}
          <div className="space-y-1 pb-4">
            {chatHistory.map((chat) => (
              <div
                key={chat.id}
                className={`relative group mx-3 p-3 rounded-xl cursor-pointer transition-all duration-200 hover:bg-muted/60 hover:shadow-sm ${
                  selectedChatId === chat.id 
                    ? 'bg-muted/80 shadow-sm' 
                    : 'hover:translate-x-1'
                }`}
                onClick={() => onSelectChat(chat.id)}
              >
                {/* ✅ Truncated title display */}
                <div className="">
                  <h4 className="text-sm font-medium text-foreground">
                    {truncateTitle(chat.title)}
                  </h4>
                </div>
                
              
              </div>
            ))}
          </div>
        </ScrollArea>
      </div>

      {/* Settings Button */}
      <div className="p-6 pt-4 border-t border-border/50">
        <Button
          variant={activeView === 'settings' ? 'secondary' : 'ghost'}
          className="w-full justify-start h-11 rounded-xl font-medium transition-all duration-200 hover:bg-muted/60"
          onClick={() => onOpenSettings()}
        >
          <Settings className="h-4 w-4 mr-2" />
          Settings
        </Button>
      </div>
    </div>
  );
};

export default ChatSidebar;
