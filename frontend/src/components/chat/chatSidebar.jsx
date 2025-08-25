import React from 'react';
import { Button } from '../ui/button';
import { ScrollArea } from '../ui/scroll-area';
import { MessageCircle, Settings, Plus } from 'lucide-react';
import { useChat } from '../../contexts/chatContext';
import { useParams, useNavigate } from 'react-router-dom';

const ChatSidebar = ({ 
  collapsed, 
  onNewChat, 
  onSelectChat, 
  onOpenSettings, 
  selectedChatId,
  activeView 
}) => {
  const { chatHistory } = useChat();
  const { sessionId } = useParams();
  const navigate = useNavigate();

  const truncateTitle = (title, maxWords = 3) => {
    const words = title.split(' ');
    if (words.length <= maxWords) {
      return title;
    }
    return words.slice(0, maxWords).join(' ') + ' ...';
  };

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
      <div className="p-6 pb-4 border-b border-border/50">
        <Button 
          onClick={onNewChat} 
          className="w-full h-11 rounded-xl font-medium shadow-sm hover:shadow-md transition-all duration-200"
        >
          <Plus className="h-4 w-4 mr-2" />
          New Chat
        </Button>
      </div>
      <div className="flex-1 flex flex-col min-h-0">
        <div className="px-6 py-4 pb-3">
          <h3 className="font-semibold text-sm flex items-center text-foreground/80">
            <MessageCircle className="h-4 w-4 mr-2" />
            Chat History
          </h3>
        </div>
        <ScrollArea className="flex-1 px-3">
          <div className="space-y-1 pb-4">
         {Array.isArray(chatHistory) && chatHistory.length > 0 ? (
  chatHistory.map((chat) => (
    <div
      key={chat.chat_id}
      className={`relative group mx-3 p-3 rounded-xl cursor-pointer transition-all duration-200 hover:bg-muted/60 hover:shadow-sm ${
        selectedChatId === chat.chat_id ? 'bg-muted/80 shadow-sm' : 'hover:translate-x-1'
      }`}
      onClick={() => {
        onSelectChat(chat.chat_id);
        navigate(`/${sessionId}/${chat.chat_id}`);
      }}
    >
      <div>
        <h4 className="text-sm font-medium text-foreground">{truncateTitle(chat.title)}</h4>
      </div>
    </div>
  ))
) : (
  <div className="text-center text-sm text-muted-foreground">No chat history available</div>
)}
          </div>
        </ScrollArea>
      </div>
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