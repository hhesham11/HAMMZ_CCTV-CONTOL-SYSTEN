// Frontend entry point (the client in the Client–Server architecture).
import React from 'react';
import {createRoot} from 'react-dom/client';
import App from './App';
import {AuthProvider} from './context/AuthContext';
import {applyTheme, initialTheme} from './theme';
import './styles.css';

applyTheme(initialTheme());  // before the first paint, so the page does not flash the wrong colours
createRoot(document.getElementById('root')).render(<AuthProvider><App/></AuthProvider>);
