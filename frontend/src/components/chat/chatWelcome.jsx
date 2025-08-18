import React from 'react';
import { Button } from '../ui/button';
import { Plus } from 'lucide-react';

const ChatWelcome = ({ onNewChat }) => {
  return (
    <div className="flex-1 flex items-center justify-center p-8">
      <div className="text-center max-w-md">
        <h1 className="text-3xl font-bold mb-4">Welcome to Copilot</h1>
        <p className="text-muted-foreground mb-6 leading-relaxed">
          Start a conversation with AI to get help with coding, writing, analysis, or any task you need assistance with.
        </p>
        <Button onClick={onNewChat} size="lg" className="font-medium">
          <Plus className="w-4 h-4 mr-2" />
          Start New Conversation
        </Button>
       
      </div>
    </div>
  );
};

export default ChatWelcome;