// src/pages/home.jsx
import React from 'react';
import { Link } from 'react-router-dom';
import { Button } from '../components/ui/button';
import { useAuth } from '../contexts/authContext';

const Home = () => {
  const { isAuthenticated } = useAuth();

  return (
    <div className="min-h-screen flex items-center justify-center">
      <div className="text-center space-y-4 px-4">
        <div className="space-y-6">
          <h1 className="text-8xl md:text-9xl lg:text-[12rem] font-bold tracking-tight">
            <span className="bg-gradient-to-r from-blue-600 via-purple-600 to-indigo-600 bg-clip-text text-transparent">
              Companion
            </span>
          </h1>
          <p className="text-xl md:text-2xl mt-8 text-muted-foreground max-w-2xl mx-auto">
            Your intelligent assistant for enhanced productivity
          </p>
        </div>


      </div>
    </div>
  );
};

export default Home;
