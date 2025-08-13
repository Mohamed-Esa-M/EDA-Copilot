// src/components/chat/chatWelcome.jsx
import React from 'react';
import { Button } from '../ui/button';
import { Bot, Plus } from 'lucide-react';

const ChatWelcome = ({ onNewChat }) => {
  return (
    <div className="flex-1 flex items-center justify-center p-8">
      <div className="text-center max-w-md">
        {/* <div className="w-24 h-24 bg-gradient-to-br from-blue-500 to-purple-600 rounded-full flex items-center justify-center mx-auto mb-6">
          <Bot className="w-12 h-12 text-white" />
        </div> */}
        
        {/* <h1 className="text-3xl font-bold mb-4">
          <span className="bg-gradient-to-r from-blue-600 via-purple-600 to-indigo-600 bg-clip-text text-transparent">
            Welcome to Copilot
          </span>
        </h1>
        
        <p className="text-muted-foreground mb-6 leading-relaxed">
          Start a conversation with AI to get help with coding, writing, analysis, or any task you need assistance with.
        </p> */}
        
        <Button onClick={onNewChat} size="lg" className="font-medium">
          <Plus className="w-4 h-4 mr-2" />
          Start New Conversation
        </Button>
        
        {/* <div className="mt-8 text-sm text-muted-foreground">
          <p>💡 <strong>Tip:</strong> You can switch between different AI models anytime</p>
        </div> */}
      </div>
    </div>
  );
};

export default ChatWelcome;
